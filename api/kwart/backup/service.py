"""The backup service: python -m kwart.backup.service

Every night at 03:15, Belgian time, and at start when the last good backup is over a day old. A copy that didn't
reach the NAS is tried again every hour. Once a week, the newest copy on the NAS is restored to check it.
"""

import signal
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError

from ..config import ConfigError, database_url
from ..crypto import keys
from ..db import open_db
from ..models import BackupRun as Run
from ..sign_in import active_user
from . import WORDS, BackupError, database, folders, sealed

BELGIUM = ZoneInfo("Europe/Brussels")
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
CHECK_EVERY = timedelta(days=6, hours=12)   # so a check that ends a little later each week stays in the same night
NIGHT = (3, 15)
TICK = 3   # seconds between two looks at the table
ALIVE = Path("/tmp/alive")


def next_night(now: datetime) -> datetime:
    """The next 03:15 in Belgium. The clock changes between 02:00 and 03:00, so 03:15 exists exactly once every night."""
    today = now.astimezone(BELGIUM).date()
    for day in (today, today + timedelta(days=1)):
        night = datetime(day.year, day.month, day.day, *NIGHT, tzinfo=BELGIUM).astimezone(UTC)
        if night > now:
            return night
    raise AssertionError


class Plan:
    """When the next backup is due. It knows nothing about how one is made."""

    def __init__(self, now: datetime, last_good: datetime | None):
        self.night = next_night(now)
        self.again: datetime | None = None
        self.at_start = last_good is None or now - last_good > DAY

    def due(self, now: datetime) -> str | None:
        if now >= self.night:
            return "night"   # one, however many nights the machine was off
        if self.at_start:
            return "start"
        return "retry" if self.again and now >= self.again else None

    def made(self, now: datetime, good: bool) -> None:
        self.at_start = False
        self.again = None if good else now + HOUR
        if now >= self.night:
            self.night = next_night(now)


def say(text: str) -> None:
    print(text, flush=True)


def _guarded(work) -> str | None:
    """The key of what went wrong, or None. Nothing else about it is logged: an error can hold a value."""
    try:
        work()
        return None
    except BackupError as error:
        return error.key
    except Exception as error:
        say(f"WARNING: unexpected {type(error).__name__}.")
        return "unexpected"


# --- One backup, one copy, one check -------------------------------------------

def make_copy(key: bytes, now: datetime, replaced: bool = False) -> tuple[str, int]:
    """A new copy on this machine, read back from the disk to be sure. Gives its name and size."""
    named = now
    while (folders.LOCAL / (name := folders.new_name(named, replaced))).exists():   # never over another copy
        named += timedelta(seconds=1)
    with folders.writing_here(name) as file:
        database.dump(file, key, now.isoformat())
    with folders.reading(name, from_nas=False) as file:
        sealed.read_through(file, key)
        size = file.tell()
    folders.clean_here()
    return name, size


class Service:
    def __init__(self, key: bytes, clock=lambda: datetime.now(UTC)):
        self.key, self.clock = key, clock
        self.plan: Plan | None = None
        self.next_copies = clock()

    def _change(self, number: int, **values) -> None:
        with open_db() as db:
            db.execute(update(Run).where(Run.id == number).values(**values))
            db.commit()

    def _start(self, kind: str, reason: str) -> int:
        with open_db() as db:
            db.add(run := Run(kind=kind, reason=reason, state="running", started_at=self.clock()))
            db.commit()
            return run.id

    def recover(self) -> None:
        """After a restart: what was running isn't any more."""
        folders.forget_partials()
        for name in (database.CHECKING, database.RESTORING):
            database.drop(name)
        with open_db() as db:
            db.execute(update(Run).where(Run.state == "running").values(state="failed", problem="interrupted", finished_at=self.clock()))
            db.commit()
            last = db.scalar(select(func.max(Run.started_at)).where(Run.kind == "backup", Run.state == "done"))
        self.plan = Plan(self.clock(), last)

    def backup(self, reason: str, number: int | None = None) -> bool:
        now = self.clock()
        if number is None:
            number = self._start("backup", reason)
        else:
            self._change(number, state="running", started_at=now)
        made: list = []
        problem = _guarded(lambda: made.extend(make_copy(self.key, now)))
        if not made:
            say(f"Backup failed. {WORDS[problem]} Trying again in an hour.")
            self._change(number, state="failed", problem=problem, finished_at=self.clock())
            return False
        name, size = made
        self._change(number, state="done", file_name=name, size_bytes=size, nas="waiting", finished_at=self.clock())
        say(f"Backup made: {name}, {size} bytes.")
        self.copy(number, name)
        return True

    def copy(self, number: int, name: str) -> bool:
        problem = _guarded(lambda: folders.to_nas(name))
        if problem:
            self._change(number, problem=problem, nas="missed" if problem == "missed" else "waiting")
            say(f"Not copied to the NAS: {name}. {WORDS[problem]}")
            return False
        self._change(number, nas="done", problem=None)
        say(f"Copied to the NAS and compared: {name}.")
        today = self.clock().astimezone(BELGIUM).date()
        if problem := _guarded(lambda: folders.clean_nas(name, today)):
            say(f"Old copies on the NAS weren't cleaned up. {WORDS[problem]}")
        return True

    def copy_waiting(self) -> None:
        """The newest first: that is the one that counts. The first failure ends the round."""
        with open_db() as db:
            waiting = [(run.id, run.file_name) for run in db.scalars(select(Run).where(Run.nas == "waiting").order_by(Run.id.desc()))]
        for number, name in waiting:
            if not self.copy(number, name) and (folders.LOCAL / name).exists():
                return

    def check_due(self, after_backup: bool) -> bool:
        """Every week. After a failed one: with every next backup, or else a day later."""
        latest = lambda *which: select(func.max(Run.started_at)).where(*which)  # noqa: E731
        with open_db() as db:
            passed = db.scalar(latest(Run.kind == "check", Run.state == "done"))
            failed = db.scalar(latest(Run.kind == "check", Run.state == "failed", Run.problem != "interrupted"))
            copied = db.scalar(latest(Run.kind == "backup", Run.nas == "done"))
        now = self.clock()
        if copied is None or passed and now - passed < CHECK_EVERY and not (failed and failed > passed):
            return False
        return after_backup or failed is None or now - failed >= DAY

    def check(self) -> None:
        """Restores the newest copy of the NAS into a database of its own. A NAS that is off proves nothing about the copy, so that isn't a failed check."""
        number = self._start("check", "week")
        problem = _guarded(self._check)
        if _guarded(lambda: database.drop(database.CHECKING)):
            say("WARNING: the temporary database of the check is still there. It goes at the next start.")
        if problem in ("nas_missing", "nas_lost"):
            with open_db() as db:
                db.delete(db.get(Run, number))
                db.commit()
            say(f"Check postponed. {WORDS[problem]}")
            return
        self._change(number, state="failed" if problem else "done", problem=problem, finished_at=self.clock())
        say(f"Check failed. {WORDS[problem]}" if problem else "Check passed: the newest copy on the NAS was restored, with every row.")

    def _check(self) -> None:
        with folders.nas() as folder:
            names = folders.on_nas(folder)
        if not names:
            raise BackupError("nas_empty")
        with folders.reading(names[0], from_nas=True) as file:
            database.restore_into(database.CHECKING, file, self.key)

    # --- The loop

    def step(self) -> None:
        """One look at what is due."""
        if self.plan is None:
            with database.alone(wait=False) as free:
                if not free:   # a restore is busy
                    return
                self.recover()
        with open_db() as db:
            asked = db.scalar(select(func.min(Run.id)).where(Run.state == "asked"))
            account = active_user(db) is not None
        # Before there is an account there is nothing to lose. On a new machine, an empty copy would only be in the way.
        reason = self.plan.due(self.clock()) if account else None
        copies = self.clock() >= self.next_copies
        if not (asked or reason or copies):
            return
        with database.alone(wait=False) as free:
            if not free:
                return
            if copies:
                self.next_copies = self.clock() + HOUR
                self.copy_waiting()
            if asked or reason:
                good = self.backup("asked" if asked else reason, asked)
                self.plan.made(self.clock(), good)
                self.next_copies = self.clock() + HOUR
            if self.check_due(bool(asked or reason)):
                self.check()

    def run(self) -> None:
        waiting = False
        while True:
            try:
                self.step()
                ALIVE.touch()
                waiting = False
            except (SQLAlchemyError, database.psycopg.Error, BackupError):
                if not waiting:   # the database starts, restarts, or was just replaced
                    say("Waiting for the database.")
                waiting = True
            except Exception as error:   # never the message: it could hold a value
                say(f"WARNING: the backup service failed ({type(error).__name__}), it will try again.")
            time.sleep(TICK)


def _stop(*_) -> None:
    sys.exit(0)


def main() -> None:
    if sys.argv[1:] == ["health"]:
        sys.exit(0 if ALIVE.exists() and time.time() - ALIVE.stat().st_mtime < 900 else 1)
    signal.signal(signal.SIGTERM, _stop)
    try:
        key = sealed.backup_key()
        keys()
        database_url()
    except ConfigError as error:
        sys.exit(f"The backup service can't start. {error}")
    say("The backup service is ready: every night at 03:15, Belgian time.")
    Service(key).run()


if __name__ == "__main__":
    main()
