"""Puts a backup back. Run on the server, in the backup container:

    docker exec -it kwart-backup-1 restore

It lists the copies and asks which one. Nothing changes before its date is typed, and the current database is saved first.
The chosen copy is restored next to the real database, checked, and only then takes its place.
"""

import sys
from datetime import UTC, datetime

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, delete, func, inspect, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as Db

from kwart.backup import WORDS, BackupError, database, folders, sealed, service
from kwart.config import ConfigError, database_url
from kwart.crypto import DecryptError, keys
from kwart.db import open_db
from kwart.jobs import settle_drafts
from kwart.models import AuditLog, BackupRun, Company, Contact, Session, User
from kwart.start import ALEMBIC

COLUMNS = [c.name for c in BackupRun.__table__.columns if c.name != "id"]


def clock() -> datetime:
    return datetime.now(UTC)


def copies() -> tuple[dict[str, list[str]], bool]:
    """Every copy with where it is, the newest first, and whether the NAS is there."""
    found = {name: ["this machine"] for name in folders.here()}
    try:
        with folders.nas() as folder:
            for name in folders.on_nas(folder):
                found.setdefault(name, []).append("NAS")
        there = True
    except BackupError:
        there = False
    return dict(sorted(found.items(), key=lambda one: folders.made_at(one[0]), reverse=True)), there


def _same_keys(notes: dict) -> None:
    here, then = keys().checks(), notes["keys"]
    if any(here["field_key"].get(version) != check for version, check in then["field_key"].items()):
        raise BackupError("field_key")
    if here["hash_key"] != then["hash_key"]:
        raise BackupError("hash_key")


def look(name: str, from_nas: bool, key: bytes) -> dict:
    """Refuses a copy that can't work here, before anything else happens."""
    with folders.reading(name, from_nas) as file:
        notes, _ = sealed.unseal(file, key)
    _same_keys(notes)
    known = {script.revision for script in ScriptDirectory.from_config(Config(ALEMBIC)).walk_revisions()}
    if notes["schema"] not in known:
        raise BackupError("newer")
    return notes


def _history() -> list[dict]:
    """The runs so far. The restored database would only know those from before its copy was made."""
    with open_db() as db:
        if not inspect(db.connection()).has_table("backup_runs"):
            return []
        return [{name: getattr(run, name) for name in COLUMNS} for run in db.scalars(select(BackupRun).order_by(BackupRun.id))]


def _prepare(history: list[dict], name: str, size: int, on_nas: bool) -> None:
    """Everything the restored database needs before it becomes the real one."""
    url = database_url(database.RESTORING)
    config = Config(ALEMBIC)
    config.attributes["url"] = url
    command.upgrade(config, "head")
    engine = create_engine(url, hide_parameters=True)
    try:
        with Db(engine) as db:
            for table in (Company, Contact, User):   # one real value of each: this fails with a wrong key
                db.scalar(select(table).limit(1))
            db.execute(delete(Session))   # a session that was closed since must not come back to life
            settle_drafts(db)
            if len(history) > 1:   # one: only the row of the copy that was just made of an empty database
                db.execute(delete(BackupRun))
                db.add_all(BackupRun(**run) for run in history)
            else:   # in its own dump, this copy was still being made
                itself = select(func.max(BackupRun.id)).where(BackupRun.kind == "backup", BackupRun.state == "running").scalar_subquery()
                db.execute(update(BackupRun).where(BackupRun.id == itself).values(
                    state="done", file_name=name, size_bytes=size, nas="done" if on_nas else "waiting", finished_at=clock()))
            db.execute(update(BackupRun).where(BackupRun.state.in_(("asked", "running"))).values(
                state="failed", problem="interrupted", finished_at=clock()))
            db.add(AuditLog(event="backup_restored"))
            db.commit()
    except DecryptError:
        raise BackupError("field_key") from None
    finally:
        engine.dispose()


def _save_current(key: bytes) -> str:
    now = clock()
    name, size = service.make_copy(key, now, replaced=True)
    with open_db() as db:
        if inspect(db.connection()).has_table("backup_runs"):
            db.add(BackupRun(kind="backup", reason="restore", state="done", started_at=now, finished_at=clock(), file_name=name, size_bytes=size))
            db.commit()
    return name


def _ask(question: str) -> str:
    try:
        return input(question).strip()
    except (EOFError, KeyboardInterrupt):
        return ""


def _choose(found: dict[str, list[str]]) -> str | None:
    print("\nCopies, the newest first. The time is Belgian.\n")
    names = list(found)
    for number, name in enumerate(names, 1):
        replaced = "   (just before a restore)" if folders.is_replaced(name) else ""
        print(f"  {number:>3}  {folders.made_at(name):%Y-%m-%d  %H:%M:%S}   {' and '.join(found[name])}{replaced}")
    answer = _ask("\nNumber of the copy to restore (Enter to stop): ")
    return names[int(answer) - 1] if answer.isdecimal() and 1 <= int(answer) <= len(names) else None


def restore() -> int:
    key = sealed.backup_key()
    keys()
    found, there = copies()
    if not there:
        print(f"Only the copies on this machine are listed. {WORDS['nas_missing']}")
    if not found:
        print("There is no copy to restore.")
        return 1
    name = _choose(found)
    if name is None:
        print("Nothing was changed.")
        return 1
    from_nas = "this machine" not in found[name]
    day = f"{folders.made_at(name):%Y-%m-%d}"
    try:
        notes = look(name, from_nas, key)
        print(f"\nThis copy has {notes['rows'].get('entries', 0)} entries, deleted ones included.")
        print("Everything entered after it was made disappears from Kwart. The current database is saved first.")
        if _ask(f"Type the date of the copy ({day}) to confirm: ") != day:
            print("That isn't the date. Nothing was changed.")
            return 1
        with database.alone():   # waits for a backup that is busy
            print("Saving the current database...", flush=True)
            print(f"Saved: {_save_current(key)}")
            print("Restoring and checking the copy...", flush=True)
            with folders.reading(name, from_nas) as file:
                database.restore_into(database.RESTORING, file, key)
                size = file.tell()
            _prepare(_history(), name, size, "NAS" in found[name])
            database.swap()
    except (BackupError, SQLAlchemyError, database.psycopg.Error) as error:
        print(f"\nNOT RESTORED. {error if isinstance(error, BackupError) else WORDS['database']}\nThe current data was not changed.")
        try:
            database.drop(database.RESTORING)
        except database.psycopg.Error:
            pass   # the service removes it at its next start
        return 1
    try:
        database.drop(database.REPLACED)
    except database.psycopg.Error:
        print(f"The old database is still there, as {database.REPLACED}. The next restore removes it.")
    print("\nDone. Every row is back. Sign in again, with the password and the authenticator of that date.")
    return 0


def main() -> None:
    if sys.argv[1:]:
        sys.exit("Usage: restore")
    try:
        sys.exit(restore())
    except ConfigError as error:
        sys.exit(f"Can't restore. {error}\nThe current data was not changed.")


if __name__ == "__main__":
    main()
