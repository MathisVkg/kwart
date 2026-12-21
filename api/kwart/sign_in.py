"""Setup of the only account, sign-in in two steps, lockout and sessions (spec 6)."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session as Db

from . import credentials as cred
from .models import AuditLog, RecoveryCode, Session, SignInGuard, User

SESSION = timedelta(hours=12)
STEP_TIME = timedelta(minutes=10)    # to type the code after the password
SETUP_TIME = timedelta(minutes=30)   # to add the account to an authenticator app

SLOW_AFTER, SLOW = 5, timedelta(seconds=30)
LOCK_AFTER, LOCK = 10, timedelta(minutes=15)


@dataclass
class Result:
    outcome: str = "ok"   # ok, wrong, wait, expired
    token: str = ""
    wait: int = 0         # seconds
    recovery_codes: list[str] = field(default_factory=list)


def audit(db: Db, event: str, ip: str | None) -> None:
    db.add(AuditLog(event=event, ip=ip))


def active_user(db: Db) -> User | None:
    return db.scalar(select(User).where(User.activated_at.is_not(None)))


def _open(db: Db, stage: str, now: datetime, lasts: timedelta) -> str:
    db.execute(delete(Session).where(Session.expires_at <= now))
    token, hashed = cred.new_token()
    db.add(Session(token_hash=hashed, user_id=1, stage=stage, created_at=now, expires_at=now + lasts))
    return token


def session_user(db: Db, token: str, stage: str, now: datetime) -> User | None:
    return db.scalar(select(User).join(Session, Session.user_id == User.id).where(
        Session.token_hash == cred.hash_token(token), Session.stage == stage, Session.expires_at > now))


def _close(db: Db, token: str) -> int:
    return db.execute(delete(Session).where(Session.token_hash == cred.hash_token(token))).rowcount


# Attempts. The guard row is locked until the answer is known, so parallel attempts can't slip past the count.

def _guard(db: Db, now: datetime) -> tuple[SignInGuard, int]:
    guard = db.scalars(select(SignInGuard).with_for_update()).one()
    if guard.blocked_until and guard.blocked_until > now:
        return guard, int((guard.blocked_until - now).total_seconds()) + 1
    if guard.last_failure_at and now - guard.last_failure_at >= LOCK:
        guard.failures = 0
    return guard, 0


def _failed(db: Db, guard: SignInGuard, ip: str | None, now: datetime) -> Result:
    guard.failures += 1
    guard.last_failure_at = now
    audit(db, "sign_in_failed", ip)
    if guard.failures >= LOCK_AFTER:
        guard.blocked_until = now + LOCK
        audit(db, "sign_in_locked", ip)
    elif guard.failures >= SLOW_AFTER:
        guard.blocked_until = now + SLOW
    else:
        return Result("wrong")
    return Result("wait", wait=int((guard.blocked_until - now).total_seconds()))


def unblock(guard: SignInGuard) -> None:
    guard.failures, guard.last_failure_at, guard.blocked_until = 0, None, None


# Setup

def start_setup(db: Db, email: str, password: str, now: datetime) -> Result:
    db.scalars(select(SignInGuard).with_for_update()).one()   # one setup at a time
    if active_user(db):
        return Result("expired")
    db.execute(delete(User))   # an earlier setup that was never finished
    db.add(User(id=1, email=email.strip().lower(), password_hash=cred.hash_password(password), totp_secret=cred.new_totp_secret()))
    db.flush()
    return Result(token=_open(db, "setup", now, SETUP_TIME))


def new_codes(db: Db) -> list[str]:
    codes = cred.new_recovery_codes()
    db.execute(delete(RecoveryCode))
    db.add_all(RecoveryCode(user_id=1, code_hash=cred.hash_recovery_code(code)) for code in codes)
    return codes


def finish_setup(db: Db, token: str, code: str, ip: str | None, now: datetime) -> Result:
    db.scalars(select(SignInGuard).with_for_update()).one()
    user = session_user(db, token, "setup", now)
    if user is None or user.activated_at:
        return Result("expired")
    step = cred.totp_step(user.totp_secret, code, now.timestamp(), user.totp_last_step)
    if step is None:
        return Result("wrong")
    user.totp_last_step, user.activated_at = step, now
    codes = new_codes(db)
    _close(db, token)
    audit(db, "setup", ip)
    return Result(token=_open(db, "full", now, SESSION), recovery_codes=codes)


# Sign-in

def check_password(db: Db, email: str, password: str, ip: str | None, now: datetime) -> Result:
    guard, wait = _guard(db, now)
    if wait:
        return Result("wait", wait=wait)
    user = active_user(db)
    known = user if user and user.email == email.strip().lower() else None
    if not cred.verify_password(known.password_hash if known else None, password):
        return _failed(db, guard, ip, now)
    return Result(token=_open(db, "code", now, STEP_TIME))   # failures stay counted until the code is right too


def check_code(db: Db, token: str, code: str, ip: str | None, now: datetime) -> Result:
    guard, wait = _guard(db, now)
    user = session_user(db, token, "code", now)
    if user is None:
        return Result("expired")
    if wait:
        return Result("wait", wait=wait)
    event = "sign_in"
    digits = "".join(code.split())
    if len(digits) == 6 and digits.isascii() and digits.isdecimal():
        step = cred.totp_step(user.totp_secret, digits, now.timestamp(), user.totp_last_step)
        if step is None:
            return _failed(db, guard, ip, now)
        user.totp_last_step = step
    else:
        unused = db.scalars(select(RecoveryCode).where(RecoveryCode.used_at.is_(None))).all()
        match = cred.looks_like_recovery_code(code) and next(
            (row for row in unused if cred.verify_recovery_code(row.code_hash, code)), None)
        if not match:
            return _failed(db, guard, ip, now)
        match.used_at = now
        event = "sign_in_recovery_code"
    unblock(guard)
    _close(db, token)
    audit(db, event, ip)
    return Result(token=_open(db, "full", now, SESSION))


def sign_out(db: Db, token: str, ip: str | None) -> None:
    if _close(db, token):
        audit(db, "sign_out", ip)


def set_theme(db: Db, theme: str) -> None:
    db.execute(update(User).values(theme=theme))


def replace_second_factor(db: Db, secret: str, step: int) -> list[str]:
    """After a lost phone: a new secret and new recovery codes. Every session ends, a lock is lifted."""
    guard = db.scalars(select(SignInGuard).with_for_update()).one()
    unblock(guard)
    db.execute(update(User).values(totp_secret=secret, totp_last_step=step))
    db.execute(delete(Session))
    audit(db, "second_factor_reset", None)
    return new_codes(db)
