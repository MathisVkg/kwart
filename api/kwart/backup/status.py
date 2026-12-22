"""What the app shows about the backups. The service does the work: the two only share the table `backup_runs`."""

from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session as Db

from ..models import AuditLog, BackupRun as Run

TOO_OLD = timedelta(hours=48)
ANSWERS_WITHIN = timedelta(minutes=1)
BUSY = ("asked", "running")
ON_ITS_WAY = and_(Run.nas == "waiting", Run.problem.is_(None))   # its first try to reach the NAS isn't over


def last_on_nas(db: Db) -> datetime | None:
    """When the database of the newest good copy on the NAS was dumped, not when it arrived there."""
    return db.scalar(select(func.max(Run.started_at)).where(Run.kind == "backup", Run.nas == "done"))


def _last_check(db: Db) -> Run | None:
    return db.scalar(select(Run).where(Run.kind == "check", Run.state.in_(("done", "failed"))).order_by(Run.id.desc()).limit(1))


def warnings(db: Db, now: datetime) -> list[str]:
    """For every page. Also when nothing was ever copied, or when the service doesn't run at all."""
    copied, check = last_on_nas(db), _last_check(db)
    found = [] if copied and now - copied <= TOO_OLD else ["old" if copied else "never"]
    return [*found, "check"] if check and check.state == "failed" else found


def _shown(run: Run) -> dict:
    return {"id": run.id, "kind": run.kind, "reason": run.reason, "state": run.state, "at": run.started_at,
            "size": run.size_bytes, "nas": run.nas, "problem": run.problem}


def overview(db: Db, now: datetime) -> dict:
    check = _last_check(db)
    waiting = db.scalar(select(func.min(Run.started_at)).where(Run.state == "asked"))
    return {
        "here": db.scalar(select(func.max(Run.started_at)).where(Run.kind == "backup", Run.state == "done")),
        "nas": last_on_nas(db),
        "check": check and {"at": check.started_at, "state": check.state},
        "busy": db.scalar(select(func.count(Run.id)).where(or_(Run.state.in_(BUSY), ON_ITS_WAY))) > 0,
        "silent": waiting is not None and now - waiting > ANSWERS_WITHIN,
        "runs": [_shown(run) for run in db.scalars(select(Run).order_by(Run.id.desc()).limit(20))],
    }


def ask(db: Db, ip: str | None, now: datetime) -> None:
    """"Back up now". One at a time: a second click changes nothing."""
    if not db.scalar(select(func.count(Run.id)).where(Run.kind == "backup", Run.state.in_(BUSY))):
        db.add(Run(kind="backup", reason="asked", state="asked", started_at=now))
        db.add(AuditLog(event="backup_asked", ip=ip))
    db.commit()
