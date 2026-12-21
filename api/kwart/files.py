"""The memory-only folder (tmpfs) that holds documents until they are saved, discarded or 24 hours old."""

import os
import re
import secrets
import time
from pathlib import Path

FOLDER = Path(os.environ.get("KWART_FILES", "/files"))
_REF = re.compile(r"[0-9a-f]{32}")


def new_ref() -> str:
    """A random name. The original one is only kept encrypted, in the draft."""
    return secrets.token_hex(16)


def path(ref: str, page: int | None = None, large: bool = False) -> Path:
    if not _REF.fullmatch(ref):
        raise ValueError("not a file reference")
    return FOLDER / (ref if page is None else f"{ref}.{int(page)}{'x' if large else ''}")


def exists(ref: str | None) -> bool:
    return bool(ref) and path(ref).is_file()


def erase(ref: str | None) -> bool:
    """The document and the images of its pages. Tries again, then leaves it to the clean-up."""
    if not ref:
        return True
    for attempt in range(3):
        try:
            for part in [path(ref), *FOLDER.glob(f"{ref}.*")]:
                part.unlink(missing_ok=True)
            return True
        except OSError:
            time.sleep(0.1 * (attempt + 1))
    print("WARNING: a document could not be erased. The clean-up will try again within 15 minutes.", flush=True)
    return False


def on_disk() -> dict[str, float]:
    """Every document in the folder, and when its newest part was written."""
    found: dict[str, float] = {}
    for part in FOLDER.iterdir():
        ref = part.name[:32]
        try:
            found[ref] = max(found.get(ref, 0), part.stat().st_mtime)
        except OSError:
            continue
    return found
