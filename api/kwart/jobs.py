"""Background work inside the API: reads one document at a time, and erases what is past its 24 hours."""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, update

from . import files
from .crypto import vat_hash
from .db import open_db
from .models import Company, Draft, Entry

SECONDS = 60            # for one document
CHECK_SECONDS = 15      # for accepting it
DRAW_SECONDS = 12       # for one sharp page
CLEAN_EVERY = 15 * 60
ORPHAN_AFTER = 10 * 60  # a file without a draft may be an upload that isn't finished

KEEP_DELETED = timedelta(days=30)   # deleted entries can be restored until then

_wake, _stop = threading.Event(), threading.Event()
_running: dict[str, subprocess.Popen] = {}
_running_lock = threading.Lock()
_checks = threading.Semaphore(2)
_draws = threading.Semaphore(1)


def today(now: datetime) -> str:
    return now.astimezone(ZoneInfo("Europe/Brussels")).date().isoformat()


def _kill(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)   # Tesseract too
    except ProcessLookupError:
        pass


def _child(command: str, ref: str, seconds: float, settings: dict | None = None, heard=lambda message: None) -> dict:
    """Runs job.py on a file. Always answers, with {"problem": …} when the process was stopped or died."""
    env = {k: os.environ[k] for k in ("PATH", "PYTHONPATH", "OMP_THREAD_LIMIT", "LANG", "HOME") if k in os.environ}
    process = subprocess.Popen(
        [sys.executable, "-m", "kwart.job", command, str(files.path(ref))], env={**env, "OPENBLAS_NUM_THREADS": "1"},
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True,
    )
    with _running_lock:
        _running[ref] = process
    late = threading.Event()
    timer = threading.Timer(seconds, lambda: (late.set(), _kill(process)))
    timer.start()
    last: dict = {}
    try:
        try:
            process.stdin.write(json.dumps(settings or {}))
            process.stdin.close()
        except BrokenPipeError:
            pass
        for line in process.stdout:
            last = json.loads(line)
            heard(last)
    except ValueError:   # half a line, from a process that was stopped
        last = {}
    finally:
        timer.cancel()
        _kill(process)
        process.wait()
        process.stdout.close()
        with _running_lock:
            _running.pop(ref, None)
    if late.is_set():
        return {"problem": "slow"}
    return last if {"kind", "problem", "result"} & last.keys() else {"problem": "heavy"}


def check(ref: str) -> dict:
    with _checks:
        return _child("check", ref, CHECK_SECONDS)


def draw_large(ref: str, page: int, source: str) -> bool:
    """Makes the sharp image of one page, one at a time. Without memory or time for it, there is none."""
    target = files.path(ref, page, large=True)
    with _draws:
        if not target.exists() and files.exists(ref):
            _child("draw", ref, DRAW_SECONDS, {"page": page, "source": source})
    return target.exists()


def stop(ref: str | None) -> None:
    """Stops what is being done with a document that is being erased."""
    with _running_lock:
        process = _running.get(ref or "")
    if process:
        _kill(process)
        process.wait()


def wake() -> None:
    _wake.set()


def run_next(now: datetime) -> bool:
    """Reads the document that has waited longest. False when none is waiting."""
    with open_db() as db:
        draft = db.scalar(select(Draft).where(Draft.state == "waiting", Draft.expires_at > now)
                          .order_by(Draft.id).limit(1).with_for_update())
        if draft is None:
            return False
        company = db.get(Company, 1)
        settings = {"today": today(now), "vat": company.vat_number, "name": company.name, "source": draft.source}
        number, ref = draft.id, draft.file_ref
        draft.state = "reading"
        db.commit()

    def heard(message: dict) -> None:
        change = {k: message[k] for k in ("state", "pages") if k in message}
        if change:
            with open_db() as db:
                db.execute(update(Draft).where(Draft.id == number).values(**change))
                db.commit()

    try:
        answer = _child("read", ref, SECONDS, settings, heard) if files.exists(ref) else {"problem": "gone"}
    except Exception as error:   # the document must not stay "being read" for ever
        print(f"WARNING: reading a document failed ({type(error).__name__}).", flush=True)
        answer = {"problem": "heavy"}
    from .entries import hash_name   # it needs this module too

    with open_db() as db:
        draft = db.get(Draft, number, with_for_update=True)
        if draft is None:   # discarded in the meantime
            files.erase(ref)
            return True
        result = answer.get("result")
        if result:
            fields = result["fields"]
            draft.extracted = {"kind": result["kind"], "sides": result["sides"], "summary": result["summary"], "places": result["places"],
                               "insurance": result["insurance"], "paid": result["paid"],
                               "hints": result["hints"],
                               # Only to look for known contacts. The hash of a contact's name is made the same way.
                               "numbers": [vat_hash(n).hex() for n in result["numbers"]], "names": sorted({hash_name(n).hex() for n in result["names"]}),
                               "fields": {n: {"value": f["value"], "raw": f["raw"]} for n, f in fields.items()}}
            draft.flags = {n: {"status": f["status"], "reasons": f["reasons"]} for n, f in fields.items()}
            draft.state = "ready"
        else:
            draft.state, draft.problem = "failed", answer["problem"]
        db.commit()
    return True


def clean(now: datetime) -> int:
    """Erases expired drafts with their files, files that no draft knows, and entries deleted 30 days ago. Gives the number of drafts erased."""
    with open_db() as db:
        refs = db.scalars(delete(Draft).where(Draft.expires_at <= now).returning(Draft.file_ref)).all()
        db.execute(delete(Entry).where(Entry.deleted_at <= now - KEEP_DELETED))   # with its lines and statistics
        db.commit()
        known = set(db.scalars(select(Draft.file_ref)))
    for ref in refs:
        stop(ref)
        files.erase(ref)
    for ref, written in files.on_disk().items():
        if ref not in known and now.timestamp() - written > ORPHAN_AFTER:
            files.erase(ref)
    return len(refs)


def recover() -> None:
    """After a restart the folder is empty: what was still waiting can't be read any more."""
    with open_db() as db:
        settle_drafts(db)
        db.commit()


def settle_drafts(db) -> None:
    """Also for a restored database: its documents are gone too."""
    # "duplicate" is from an older version, which didn't read the same file twice.
    for draft in db.scalars(select(Draft).where(Draft.state.in_(("duplicate", "waiting", "reading", "recognising")))):
        here = files.exists(draft.file_ref)
        draft.state, draft.problem = ("waiting", None) if here else ("failed", "gone")


def _loop(step, pause) -> None:
    while not _stop.is_set():
        try:
            if step():
                continue
        except Exception as error:   # never the message: it could hold a value
            print(f"WARNING: background work failed ({type(error).__name__}), it will try again.", flush=True)
            _stop.wait(5)
        pause()


def _read_step() -> bool:
    _wake.clear()
    return run_next(datetime.now(UTC))


def _clean_step() -> bool:
    clean(datetime.now(UTC))
    return False


def start() -> None:
    recover()
    threading.Thread(target=_loop, args=(_read_step, lambda: _wake.wait(30)), daemon=True).start()
    threading.Thread(target=_loop, args=(_clean_step, lambda: _stop.wait(CLEAN_EVERY)), daemon=True).start()


def shut_down() -> None:
    _stop.set()
    _wake.set()
    with _running_lock:
        running = list(_running.values())
    for process in running:
        _kill(process)
    time.sleep(0.1)
