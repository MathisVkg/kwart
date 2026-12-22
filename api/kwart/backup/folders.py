"""The two folders with copies: on this machine, and on the NAS. Names, copying and cleaning up."""

import errno
import hashlib
import os
import re
from collections.abc import Iterable
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import BackupError

BELGIUM = ZoneInfo("Europe/Brussels")
LOCAL = Path(os.environ.get("KWART_BACKUPS", "/backups"))
# The NAS is mounted INSIDE the folder that the container gets, so a mount that comes or goes later is seen here too.
NAS = Path(os.environ.get("KWART_NAS", "/nas/backups"))
MARKER = "kwart-nas-marker.txt"   # only on the NAS: without it, this is the empty folder under the mount

KEEP_LOCAL, KEEP_REPLACED, KEEP_DAYS, KEEP_MONTHS = 7, 3, 30, 12
REPLACED = "-replaced"   # the database as it was just before a restore: stays on this machine
_NAME = re.compile(r"kwart-(\d{4}-\d\d-\d\d-\d{6}[+-]\d{4})(-replaced)?\.backup")
_BLOCK = 1 << 20


def new_name(now: datetime, replaced: bool = False) -> str:
    """`kwart-2026-12-23-031500+0100.backup`, in Belgian time. The offset tells the two hours of October apart."""
    return f"kwart-{now.astimezone(BELGIUM):%Y-%m-%d-%H%M%S%z}{REPLACED if replaced else ''}.backup"


def made_at(name: str) -> datetime | None:
    """When a copy was made. None for any other file, which is then never touched."""
    match = _NAME.fullmatch(name)
    try:
        return match and datetime.strptime(match[1], "%Y-%m-%d-%H%M%S%z")
    except ValueError:
        return None


def is_replaced(name: str) -> bool:
    return f"{REPLACED}." in name


def _partial(name: str) -> str:
    return f".{name}.partial"


def _fsync_folder(folder: int) -> None:
    try:
        os.fsync(folder)
    except OSError:   # not every network folder can do that
        pass


# --- What to remove ----------------------------------------------------------

def too_old_here(names: Iterable[str]) -> set[str]:
    copies = sorted((n for n in names if made_at(n)), key=made_at, reverse=True)
    ordinary, replaced = [n for n in copies if not is_replaced(n)], [n for n in copies if is_replaced(n)]
    return {*ordinary[KEEP_LOCAL:], *replaced[KEEP_REPLACED:]}


def too_old_on_nas(names: Iterable[str], today: date) -> set[str]:
    """Keeps everything of today, the last copy of 30 days, and the last copy of 12 months. Days without a copy don't count."""
    copies = sorted((n for n in names if made_at(n)), key=made_at)
    days = {made_at(n).date(): n for n in copies}   # the last one of a day wins
    months = {(day.year, day.month): name for day, name in days.items()}
    keep = {days[day] for day in sorted(days)[-KEEP_DAYS:]} | {months[month] for month in sorted(months)[-KEEP_MONTHS:]}
    return {n for n in copies if n not in keep and made_at(n).date() != today}


# --- This machine ------------------------------------------------------------

def _disk_problem(error: OSError) -> BackupError:
    return BackupError("disk_full" if error.errno in (errno.ENOSPC, errno.EDQUOT) else "disk")


@contextmanager
def writing_here(name: str):
    """A new copy in the local folder. It gets its name only when the block ended well."""
    partial = LOCAL / _partial(name)
    try:
        with open(partial, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
            yield file
            file.flush()
            os.fsync(file.fileno())
        partial.rename(LOCAL / name)
    except OSError as error:
        raise _disk_problem(error) from None
    finally:
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass


def here() -> list[str]:
    try:
        return sorted((n for n in os.listdir(LOCAL) if made_at(n)), key=made_at, reverse=True)
    except OSError:
        return []


def clean_here() -> None:
    """Called after a good copy only."""
    for name in too_old_here(here()):
        (LOCAL / name).unlink(missing_ok=True)


def forget_partials() -> None:
    """What a restart cut off."""
    try:
        for name in os.listdir(LOCAL):
            if name.endswith(".partial") and made_at(name[1:-len(".partial")]):
                (LOCAL / name).unlink(missing_ok=True)
    except OSError:
        pass


# --- The NAS -----------------------------------------------------------------

def _nas_problem(error: OSError) -> BackupError:
    if error.errno in (errno.ENOSPC, errno.EDQUOT, errno.EFBIG):
        return BackupError("nas_full")
    return BackupError("nas_denied" if error.errno in (errno.EACCES, errno.EPERM, errno.EROFS) else "nas_lost")


def _marked(folder: int) -> bool:
    try:
        os.stat(MARKER, dir_fd=folder)
        return True
    except OSError:
        return False


@contextmanager
def nas():
    """The NAS folder itself, as an open folder. Everything goes through it: when the NAS is unmounted meanwhile,
    nothing can end up in the empty folder that is then at the same place."""
    try:
        folder = os.open(NAS, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        raise BackupError("nas_missing") from None
    try:
        if not _marked(folder):
            raise BackupError("nas_missing")
        try:
            yield folder
        except OSError as error:
            raise _nas_problem(error) from None
    finally:
        try:
            os.close(folder)
        except OSError:
            pass


def _open_in(folder: int):
    return lambda path, flags: os.open(path, flags, 0o600, dir_fd=folder)


def _digest(file) -> bytes:
    digest = hashlib.sha256()
    while block := file.read(_BLOCK):
        digest.update(block)
    return digest.digest()


def to_nas(name: str) -> None:
    """Under a temporary name, read back, compared, and only then under its own name."""
    try:
        source = open(LOCAL / name, "rb")
    except OSError:
        raise BackupError("missed") from None
    with source, nas() as folder:
        partial = _partial(name)
        try:
            digest = hashlib.sha256()
            with open(partial, "wb", opener=_open_in(folder)) as target:
                while block := source.read(_BLOCK):
                    digest.update(block)
                    target.write(block)
                target.flush()
                os.fsync(target.fileno())
            with open(partial, "rb", opener=_open_in(folder)) as written:
                os.posix_fadvise(written.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)   # from the NAS, not from memory
                if _digest(written) != digest.digest():
                    raise BackupError("nas_differs")
            os.rename(partial, name, src_dir_fd=folder, dst_dir_fd=folder)
            _fsync_folder(folder)
            if os.stat(name, dir_fd=folder).st_size != source.tell() or not _marked(folder):
                raise BackupError("nas_lost")
        except BaseException:
            try:
                os.unlink(partial, dir_fd=folder)
            except OSError:
                pass
            raise


def on_nas(folder: int) -> list[str]:
    return sorted((n for n in os.listdir(folder) if made_at(n)), key=made_at, reverse=True)


def clean_nas(copied: str, today: date) -> None:
    """Only after a copy of today arrived. Removes copies that are too old, and what broken copies left behind."""
    if made_at(copied).date() != today:
        return
    with nas() as folder:
        names = os.listdir(folder)
        if copied not in names:
            return
        broken = {n for n in names if n.endswith(".partial") and made_at(n[1:-len(".partial")])}
        for name in too_old_on_nas(names, today) | broken:
            os.unlink(name, dir_fd=folder)


@contextmanager
def reading(name: str, from_nas: bool):
    """An open copy, to restore it."""
    if from_nas:
        with nas() as folder, open(name, "rb", opener=_open_in(folder)) as file:
            yield file
    else:
        try:
            with open(LOCAL / name, "rb") as file:
                yield file
        except OSError as error:
            raise _disk_problem(error) from None
