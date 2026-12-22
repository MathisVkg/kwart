"""Task 03B, against a real PostgreSQL: backups, the NAS, the weekly check and restoring. Every name is invented."""

import base64
import contextlib
import errno
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "api"), str(Path(__file__).parent)]

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import func, select, text  # noqa: E402

import test_sign_in as base  # noqa: E402
from kwart import app as api, config, credentials as cred, crypto  # noqa: E402
from kwart.backup import WORDS, BackupError, database, folders, sealed, service, status  # noqa: E402
from kwart.db import engine, open_db  # noqa: E402
from kwart.models import AuditLog, BackupRun, Category, Contact, Draft, Entry, EntryLine, Session  # noqa: E402
from tools import restore  # noqa: E402

setUpModule = base.setUpModule
KEY, OTHER = bytes(range(32)), bytes(32)
NAMES = ("Droomfabriek", "Motorent", "GEHEIM-42", "someone@example.test")
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def day(text_, hour=3, minute=15):
    return datetime.fromisoformat(text_).replace(hour=hour, minute=minute, tzinfo=folders.BELGIUM)


class Schedule(unittest.TestCase):
    def nights(self, start, days, made=lambda now: True, step=timedelta(minutes=5)):
        """Every backup of a simulated period, in Belgian time."""
        now, plan, found = start, service.Plan(start, start), []
        while now < start + timedelta(days=days):
            if reason := plan.due(now):
                good = made(now)
                plan.made(now, good)
                found.append((now.astimezone(folders.BELGIUM).strftime("%m-%d %H:%M"), reason, good))
            now += step
        return found

    def test_once_a_night_when_the_clocks_change(self):
        for start, days in ((datetime(2026, 3, 27, 12, tzinfo=UTC), 4), (datetime(2026, 10, 23, 12, tzinfo=UTC), 4)):
            found = self.nights(start, days)
            self.assertEqual([f[0][6:] for f in found], ["03:15"] * days)
            self.assertEqual(len({f[0] for f in found}), days)
        march, october = service.next_night(datetime(2026, 3, 28, 12, tzinfo=UTC)), service.next_night(datetime(2026, 10, 24, 12, tzinfo=UTC))
        self.assertEqual((march, october), (datetime(2026, 3, 29, 1, 15, tzinfo=UTC), datetime(2026, 10, 25, 2, 15, tzinfo=UTC)))

    def test_a_whole_year_has_365(self):
        self.assertEqual(len(self.nights(datetime(2026, 1, 1, 12, tzinfo=UTC), 365, step=timedelta(minutes=15))), 365)

    def test_at_start_only_after_a_day_without_one(self):
        for hours, reason in ((23, None), (25, "start")):
            self.assertEqual(service.Plan(NOW, NOW - timedelta(hours=hours)).due(NOW), reason)
        self.assertEqual(service.Plan(NOW, None).due(NOW), "start")
        # Off for a week: one backup, not seven.
        plan = service.Plan(NOW, NOW)
        later = NOW + timedelta(days=7)
        self.assertEqual(plan.due(later), "night")
        plan.made(later, True)
        self.assertIsNone(plan.due(later))

    def test_a_failed_one_is_tried_every_hour(self):
        answers = iter([False, False, True, True])
        found = self.nights(NOW, 2, made=lambda now: next(answers))
        self.assertEqual(found, [("12-23 03:15", "night", False), ("12-23 04:15", "retry", False), ("12-23 05:15", "retry", True), ("12-24 03:15", "night", True)])


class CleaningUp(unittest.TestCase):
    def simulate(self, days, skipped=(), twice=()):
        """The names on the NAS after each day, cleaned up after every copy, as the service does."""
        names, first = set(), date(2026, 1, 1)
        for number in range(days):
            today = first + timedelta(days=number)
            for hour in () if number in skipped else (3, 15) if number in twice else (3,):
                names.add(folders.new_name(datetime(today.year, today.month, today.day, hour, 15, tzinfo=folders.BELGIUM)))
                gone = folders.too_old_on_nas(names, today)
                self.assertFalse(any(folders.made_at(n).date() == today for n in gone))
                names -= gone
        return sorted(folders.made_at(n).date().isoformat() for n in names)

    def test_fourteen_months(self):
        kept = self.simulate(425)   # until 1 March 2027
        self.assertEqual(kept[-30:], [(date(2027, 1, 31) + timedelta(days=i)).isoformat() for i in range(30)])
        self.assertEqual(kept[:-30], ["2026-04-30", "2026-05-31", "2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30", "2026-10-31", "2026-11-30", "2026-12-31"])
        self.assertEqual(len({d[:7] for d in kept}), 12 - 1 + (1 if "2027-03-01" in kept else 0))

    def test_days_without_a_backup_and_days_with_two(self):
        off = {*range(40, 75), 119, 150, *range(300, 310), 424 - 3}   # five weeks off, month ends missing
        kept = self.simulate(425, off, twice={10, 100, 420})
        self.assertEqual(len(set(kept)), len(kept))   # one per day once the day is over
        daily = [d for d in kept if d >= kept[-30]]
        self.assertEqual(len(daily), 30)
        self.assertNotIn("2027-02-26", kept)
        months = {d[:7] for d in kept}
        self.assertEqual(len(months), 12)
        self.assertIn("2026-04-29", kept)   # the 30th was missed, so the day before stands for April

    def test_only_its_own_files(self):
        others = {folders.MARKER, "holiday.jpg", "kwart-notes.txt", "kwart-2020-13-45-999999+0100.backup", "kwart-2020-01-01-031500+0100.backup.old"}
        self.assertEqual(folders.too_old_on_nas(others, date(2026, 12, 22)), set())

    def test_here_seven_and_three(self):
        names = [folders.new_name(NOW - timedelta(days=i)) for i in range(10)] + [folders.new_name(NOW - timedelta(days=i), True) for i in range(5)]
        self.assertEqual(folders.too_old_here(names), {*names[7:10], *names[13:]})
        self.assertEqual(folders.made_at("kwart-2026-10-25-023000+0200.backup"), datetime(2026, 10, 25, 0, 30, tzinfo=UTC))


class Sealed(unittest.TestCase):
    DATA = os.urandom(sealed.PART * 2 + 12345)

    def copy(self, data=DATA, key=KEY):
        out = io.BytesIO()
        sealer = sealed.Sealer(out, key, {"made": "now"})
        for start in range(0, len(data), 70_000):
            sealer.write(data[start:start + 70_000])
        sealer.finish()
        return out.getvalue()

    def opened(self, content, key=KEY):
        notes, parts = sealed.unseal(io.BufferedReader(io.BytesIO(content)), key)
        return notes, b"".join(parts)

    def refused(self, content, problem, key=KEY):
        with self.assertRaises(BackupError) as caught:
            self.opened(content, key)
        self.assertEqual(caught.exception.key, problem)

    def test_round_trip(self):
        for data in (b"", b"x", self.DATA, bytes(sealed.PART), bytes(sealed.PART * 2)):
            self.assertEqual(self.opened(self.copy(data)), ({"made": "now"}, data))
        self.assertNotEqual(self.copy(b"x"), self.copy(b"x"))

    def test_cut_off_anywhere(self):
        whole = self.copy()
        for size in (0, 7, 55, 56, 60, 100, 56 + 4 + 31, sealed.PART, len(whole) // 2, len(whole) - 1):
            self.refused(whole[:size], "damaged")
        # Exactly between two parts, which is where only the mark of the last part tells.
        at, ends = 56, []
        while at < len(whole):
            at += 4 + int.from_bytes(whole[at:at + 4], "big")
            ends.append(at)
        self.assertEqual(ends[-1], len(whole))
        for end in ends[:-1]:
            self.refused(whole[:end], "damaged")
        self.refused(whole + b"\0", "damaged")
        self.refused(whole + whole[56:], "damaged")

    def test_changed_or_wrong_key(self):
        whole = self.copy(b"some data")
        for position in range(24, len(whole)):
            changed = bytearray(whole)
            changed[position] ^= 1
            self.refused(bytes(changed), "damaged")
        self.refused(whole, "other_key", OTHER)


class BackupTest(base.DatabaseTest):
    """A database with an account and entries, a local folder, and a folder that plays the NAS."""

    def setUp(self):
        super().setUp()
        with engine().begin() as c:
            c.execute(text("TRUNCATE backup_runs, company"))
        top = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, top)
        self.here, self.nas = top / "backups", top / "nas" / "backups"
        self.here.mkdir()
        self.nas.mkdir(parents=True)
        self.mark()
        for name, value in (("LOCAL", self.here), ("NAS", self.nas)):
            self.patch(folders, name, value)
        self.now = NOW
        self.output = io.StringIO()
        quiet = contextlib.redirect_stdout(self.output)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.fill()
        self.service = service.Service(KEY, lambda: self.now)

    def patch(self, *arguments, **more):
        patcher = mock.patch.object(*arguments, **more)
        patcher.start()
        self.addCleanup(patcher.stop)

    def mark(self):
        (self.nas / folders.MARKER).write_text("")

    def fill(self):
        with open_db() as db:
            db.add(crypto_user := base.User(id=1, email=base.EMAIL, password_hash=cred.hash_password(base.PASSWORD), totp_secret=cred.new_totp_secret(), activated_at=NOW))
            self.secret = crypto_user.totp_secret
            category = db.scalar(select(Category.id).order_by(Category.id))
            db.add_all(people := [Contact(name=n, vat_number=None) for n in ("Droomfabriek NV", "Motorent Éclair")])
            db.flush()
            for number in range(20):
                db.add(entry := Entry(direction="out", type="invoice", contact_id=people[number % 2].id, category_id=category, invoice_number=f"GEHEIM-{number}",
                                      invoice_date=date(2026, 12, 1), vat_treatment="belgium", source="manual", note="Lease"))
                db.flush()
                db.add(EntryLine(entry_id=entry.id, net_cents=41241 + 7 * number, vat_rate_bp=2100, vat_cents=8661 + number, deductible_bp=5000))
            db.commit()

    def totals(self, name=None):
        with database.connect(name or database.real()) as db:
            return db.execute("SELECT count(DISTINCT e.id), sum(net_cents), sum(vat_cents) FROM entries e JOIN entry_lines l ON l.entry_id = e.id").fetchone()

    def runs(self, kind="backup"):
        with open_db() as db:
            return db.scalars(select(BackupRun).where(BackupRun.kind == kind).order_by(BackupRun.id)).all()

    def warnings(self):
        with open_db() as db:
            return status.warnings(db, self.now)

    def names(self, folder):
        return sorted(p.name for p in folder.iterdir() if p.name != folders.MARKER)

    def later(self, **time):
        self.now += timedelta(**time)
        self.service.step()

    def databases(self):
        with database.connect("postgres") as db:
            return {n for n, in db.execute("SELECT datname FROM pg_database WHERE datname LIKE 'kwart%'")}


class BackingUp(BackupTest):
    def test_first_night_and_check(self):
        self.assertEqual(self.warnings(), ["never"])
        self.service.step()
        run, = self.runs()
        self.assertEqual((run.reason, run.state, run.nas, run.problem), ("start", "done", "done", None))
        self.assertEqual(self.names(self.here), [run.file_name])
        self.assertEqual((self.here / run.file_name).read_bytes(), (self.nas / run.file_name).read_bytes())
        self.assertEqual((self.nas / run.file_name).stat().st_size, run.size_bytes)
        self.assertEqual((self.here / run.file_name).stat().st_mode & 0o777, 0o600)
        self.assertEqual([(c.state, c.problem) for c in self.runs("check")], [("done", None)])
        self.assertEqual((self.warnings(), self.databases()), ([], {"kwart"}))
        self.service.step()
        self.assertEqual(len(self.runs()), 1)
        self.now = day("2026-12-23").astimezone(UTC)
        self.service.step()
        self.assertEqual([r.reason for r in self.runs()], ["start", "night"])
        self.assertEqual(len(self.runs("check")), 1)   # weekly
        for _ in range(7):
            self.later(days=1)
        self.assertEqual((len(self.runs()), len(self.runs("check"))), (9, 2))
        self.assertEqual((len(self.names(self.here)), len(self.names(self.nas))), (7, 9))

    def test_nothing_readable_in_a_copy_a_log_or_the_table(self):
        self.service.step()
        secrets = [p.read_text().strip().split(":")[-1] for p in config.SECRETS.iterdir()] + [base64.b64encode(KEY).decode()]
        secrets = [s for s in secrets if len(s) > 10]
        self.assertGreaterEqual(len(secrets), 3)
        with engine().connect() as c:
            table = str(c.execute(text("SELECT * FROM backup_runs")).all())
        content = (self.here / self.names(self.here)[0]).read_bytes()
        for word in [*NAMES, *secrets, "PGDMP", "contacts"]:
            self.assertNotIn(word.encode(), content)
            if word != "contacts":
                self.assertNotIn(word, self.output.getvalue() + table)
        for raw in (KEY, crypto.keys()._hash_key, *crypto.keys()._raw.values()):
            self.assertNotIn(raw, content)
            _, parts = sealed.unseal(io.BufferedReader(io.BytesIO(content)), KEY)
            dumped = b"".join(parts)
            self.assertNotIn(raw, dumped)
            self.assertNotIn(base64.b64encode(raw), dumped)
        self.assertIn(b"PGDMP", dumped)

    def test_two_in_one_second(self):
        first, second = (service.make_copy(KEY, NOW)[0] for _ in range(2))
        self.assertNotEqual(first, second)
        self.assertEqual(self.names(self.here), sorted([first, second]))

    def test_asked_for(self):
        self.service.step()
        with open_db() as db:
            for _ in range(3):   # clicking again changes nothing
                status.ask(db, "192.168.0.20", self.now)
            self.assertTrue(status.overview(db, self.now)["busy"])
            self.assertFalse(status.overview(db, self.now)["silent"])
            self.assertTrue(status.overview(db, self.now + timedelta(minutes=2))["silent"])
        self.later(seconds=3)
        self.assertEqual([(r.reason, r.nas) for r in self.runs()], [("start", "done"), ("asked", "done")])
        with open_db() as db:
            self.assertFalse(status.overview(db, self.now)["busy"])

    def test_busy_until_the_nas_answered(self):
        seen = []

        def look(name):
            with open_db() as db:
                seen.append(status.overview(db, self.now)["busy"])
            raise BackupError("nas_lost")
        with mock.patch.object(folders, "to_nas", side_effect=look):
            self.service.step()
        with open_db() as db:
            seen.append(status.overview(db, self.now)["busy"])   # waiting for another hour isn't busy
        self.assertEqual(seen, [True, False])

    def test_nothing_before_there_is_an_account(self):
        with engine().begin() as c:
            c.execute(text("TRUNCATE users CASCADE"))
        self.service.step()
        self.assertEqual(self.runs(), [])

    def test_local_disk(self):
        for error, problem in ((errno.ENOSPC, "disk_full"), (errno.EACCES, "disk")):
            with mock.patch.object(folders.os, "fsync", side_effect=OSError(error, "")):
                self.assertFalse(self.service.recover() or self.service.backup("asked"))
            self.assertEqual((self.runs()[-1].state, self.runs()[-1].problem, self.runs()[-1].nas), ("failed", problem, None))
            self.assertEqual((self.names(self.here), self.names(self.nas)), ([], []))
        self.assertEqual(self.warnings(), ["never"])

    def test_a_dump_that_stops_is_no_backup(self):
        with mock.patch.object(database, "PROGRAMS", str(self.here)):
            program = self.here / "pg_dump"
            program.write_text("#!/bin/sh\necho PGDMP; exit 1\n")
            program.chmod(0o755)
            self.service.step()
            program.unlink()
        self.assertEqual((self.runs()[0].state, self.runs()[0].problem), ("failed", "database"))
        self.assertEqual(self.names(self.here), [])

    def test_a_restart_in_the_middle(self):
        self.service._start("backup", "night")
        name = folders.new_name(NOW)
        (self.here / f".{name}.partial").write_bytes(b"half")
        (self.here / "mine.partial").write_bytes(b"not ours")
        self.service.step()
        self.assertEqual([(r.state, r.problem) for r in self.runs()], [("failed", "interrupted"), ("done", None)])
        self.assertIn("mine.partial", self.names(self.here))
        self.assertNotIn(f".{name}.partial", self.names(self.here))


class Nas(BackupTest):
    def waiting(self, problem):
        run = self.runs()[-1]
        self.assertEqual((run.state, run.nas, run.problem), ("done", "waiting", problem))
        self.assertEqual(self.names(self.here)[-1:], [run.file_name])
        self.assertEqual(self.warnings(), ["never"])
        self.assertEqual(self.runs("check"), [])

    def arrives(self):
        """An hour later, by itself."""
        self.later(minutes=30)
        self.assertEqual(self.runs()[-1].nas, "waiting")
        self.later(minutes=31)
        run = self.runs()[-1]
        self.assertEqual((run.nas, run.problem, self.warnings()), ("done", None, []))
        self.assertEqual(self.names(self.nas), [run.file_name])
        self.assertEqual(self.runs("check")[-1].state, "done")

    def test_off_at_start_then_back(self):
        (self.nas / folders.MARKER).unlink()   # only the empty folder under the mount
        self.service.step()
        self.waiting("nas_missing")
        self.assertEqual(self.names(self.nas), [])
        self.mark()
        self.arrives()

    def test_folder_not_there_at_all(self):
        shutil.rmtree(self.nas)
        self.service.step()
        self.waiting("nas_missing")

    def test_connection_lost_during_the_copy(self):
        real = os.fsync
        with mock.patch.object(folders.os, "fsync", side_effect=lambda fd: (_ for _ in ()).throw(OSError(errno.EHOSTDOWN, "")) if "nas" in os.readlink(f"/proc/self/fd/{fd}") else real(fd)):
            self.service.step()
        self.waiting("nas_lost")
        self.assertEqual(self.names(self.nas), [])
        self.arrives()

    def test_unmounted_during_the_copy(self):
        """The empty local folder takes the place of the NAS while the copy is being written: nothing may land there."""
        moved, real = self.nas.parent / "really", os.fsync

        def unmount(fd):
            if "nas" in os.readlink(f"/proc/self/fd/{fd}") and not moved.exists():
                self.nas.rename(moved)
                self.nas.mkdir()
                (moved / folders.MARKER).unlink()
            real(fd)
        with mock.patch.object(folders.os, "fsync", side_effect=unmount):
            self.service.step()
        self.waiting("nas_lost")
        self.assertEqual(self.names(self.nas), [])

    def test_changed_on_the_way(self):
        real = os.fsync

        def spoil(fd):
            real(fd)
            path = os.readlink(f"/proc/self/fd/{fd}")
            if "nas" in path and path.endswith(".partial"):
                with open(path, "r+b") as file:
                    file.seek(500)
                    file.write(b"spoiled")
        with mock.patch.object(folders.os, "fsync", side_effect=spoil):
            self.service.step()
        self.waiting("nas_differs")
        self.assertEqual(self.names(self.nas), [])
        self.arrives()

    @unittest.skipUnless(Path("/small").is_dir(), "needs a tiny disk at /small")
    def test_full(self):
        small = Path("/small/backups")
        small.mkdir(exist_ok=True)
        self.addCleanup(shutil.rmtree, small)
        self.nas = small
        self.mark()
        filler = small / "someone-elses-file"
        with contextlib.suppress(OSError), open(filler, "wb", buffering=0) as file:
            while True:
                file.write(bytes(4096))
        with mock.patch.object(folders, "NAS", small):
            self.service.step()
            self.waiting("nas_full")
            self.assertEqual(self.names(small), [filler.name])   # nothing was removed to make room
            filler.unlink()
            self.arrives()

    def test_old_copies_stay_when_todays_fails(self):
        old = [folders.new_name(NOW - timedelta(days=i)) for i in range(20, 80)]
        for name in old:
            (self.nas / name).write_bytes(b"old")
        real = os.rename

        def rename(*names, **where):
            if where:   # only on the NAS
                raise OSError(errno.EIO, "")
            real(*names)
        with mock.patch.object(folders.os, "rename", side_effect=rename):
            self.service.step()
        self.waiting("nas_lost")
        self.assertEqual(len(self.names(self.nas)), 60)
        self.later(minutes=61)
        self.assertEqual(self.runs()[-1].nas, "done")
        self.assertEqual(len(self.names(self.nas)), 31)   # 30 days, and the end of October

    def test_a_late_copy_of_another_day_removes_nothing(self):
        for i in range(20, 80):
            (self.nas / folders.new_name(NOW - timedelta(days=i))).write_bytes(b"old")
        name = folders.new_name(NOW - timedelta(days=2))
        (self.here / name).write_bytes(b"late")
        folders.to_nas(name)
        folders.clean_nas(name, NOW.date())
        self.assertEqual(len(self.names(self.nas)), 61)

    def test_three_days_off(self):
        self.service.step()
        (self.nas / folders.MARKER).unlink()
        self.now = day("2026-12-23").astimezone(UTC)
        self.service.step()
        self.assertEqual(self.warnings(), [])
        for _ in range(2):
            self.later(days=1)
        self.assertEqual(self.warnings(), ["old"])
        self.assertEqual([r.nas for r in self.runs()], ["done", "waiting", "waiting", "waiting"])
        self.mark()
        self.later(minutes=61)
        self.assertEqual(([r.nas for r in self.runs()], self.warnings(), len(self.names(self.nas))), (["done"] * 4, [], 4))


class WeeklyCheck(BackupTest):
    def spoiled(self, content, problem):
        self.service.step()
        before = self.totals()
        name = self.names(self.nas)[0]
        good = (self.nas / name).read_bytes()
        (self.nas / name).write_bytes(content(good))
        self.now += timedelta(days=7)
        with mock.patch.object(self.service, "backup", return_value=True):
            self.service.step()
        self.assertEqual([(c.state, c.problem) for c in self.runs("check")], [("done", None), ("failed", problem)])
        self.assertIn("check", self.warnings())
        self.assertEqual((self.totals(), self.databases()), (before, {"kwart"}))

    def test_damaged(self):
        self.spoiled(lambda good: good[:3000] + b"\0" + good[3001:], "damaged")

    def test_cut_off(self):
        self.spoiled(lambda good: good[:-20], "damaged")

    def test_other_key(self):
        def other(good):
            out = io.BytesIO()
            database.dump(out, OTHER, "now")
            return out.getvalue()
        self.spoiled(other, "other_key")

    def test_not_a_dump(self):
        def rubbish(good):
            out = io.BytesIO()
            sealer = sealed.Sealer(out, KEY, {"rows": {}})
            sealer.write(b"PGDMP rubbish")
            sealer.finish()
            return out.getvalue()
        self.spoiled(rubbish, "restoring")

    def test_missing_rows(self):
        with mock.patch.object(database, "count_rows", side_effect=[{"entries": 1}, {"entries": 2}, {"entries": 1}, {"entries": 2}]):
            self.service.step()
        self.assertEqual([(c.state, c.problem) for c in self.runs("check")], [("failed", "rows")])
        self.assertEqual(self.databases(), {"kwart"})
        # It passes again with the next backup, and the warning goes.
        self.now = day("2026-12-23").astimezone(UTC)
        self.service.step()
        self.assertEqual(([c.state for c in self.runs("check")], self.warnings()), (["failed", "done"], []))

    def test_a_nas_that_is_off_is_not_a_failed_check(self):
        self.service.step()
        (self.nas / folders.MARKER).unlink()
        self.later(days=7)
        self.assertEqual([c.state for c in self.runs("check")], ["done"])
        self.mark()
        self.later(minutes=61)
        self.assertEqual([c.state for c in self.runs("check")], ["done", "done"])

    def test_the_real_database_can_not_be_the_target(self):
        for name in ("kwart", "postgres", "template1", ""):
            for work in (lambda: database.drop(name), lambda: database.restore_into(name, io.BufferedReader(io.BytesIO(self.a_copy())), KEY)):
                with self.assertRaises(RuntimeError):
                    work()
        with mock.patch.dict(os.environ, KWART_DB_NAME="kwart_check"), self.assertRaises(RuntimeError):
            database.drop("kwart_check")

    def a_copy(self):
        out = io.BytesIO()
        database.dump(out, KEY, "now")
        return out.getvalue()


class Restoring(BackupTest):
    def setUp(self):
        super().setUp()
        self.patch(sealed, "backup_key", lambda: KEY)
        self.patch(restore, "clock", lambda: NOW - timedelta(minutes=1))   # so the copy of this test stays number 1
        self.service.step()
        self.before = self.totals()

    def answer(self, *answers):
        with mock.patch("builtins.input", side_effect=[*answers, EOFError]):
            code = restore.restore()
        return code, self.output.getvalue()

    def lose(self):
        with engine().begin() as c:
            c.execute(text("DELETE FROM entries WHERE id = (SELECT max(id) FROM entries)"))
        self.assertNotEqual(self.totals(), self.before)

    def unchanged(self, problem, *answers):
        self.lose()
        now, runs = self.totals(), len(self.runs())
        code, said = self.answer(*(answers or ("1", "2026-12-22")))
        self.assertEqual(code, 1, said)
        self.assertIn(WORDS[problem], said)
        self.assertIn("The current data was not changed.", said)
        self.assertEqual((self.totals(), self.databases()), (now, {"kwart"}))
        return len(self.runs()) - runs

    def test_the_entry_is_back(self):
        with open_db() as db:
            db.add(Session(token_hash=b"old", user_id=1, stage="full", expires_at=NOW + timedelta(days=9999)))
            db.commit()
        self.lose()
        lost = self.totals()
        code, said = self.answer("1", "2026-12-22")
        self.assertEqual(code, 0, said)
        self.assertIn("20 entries", said)
        self.assertEqual((self.totals(), self.databases()), (self.before, {"kwart"}))
        with open_db() as db:
            self.assertEqual(set(db.scalars(select(Contact.name))), {"Droomfabriek NV", "Motorent Éclair"})
            self.assertEqual(db.scalar(select(func.count()).select_from(Session)), 0)
            self.assertEqual([r.reason for r in db.scalars(select(BackupRun).where(BackupRun.kind == "backup").order_by(BackupRun.id))], ["start", "restore"])
            self.assertEqual(db.scalars(select(AuditLog.event)).all()[-1], "backup_restored")
        self.assertEqual(self.warnings(), [])
        # The one from just before the restore stays on this machine, and can be restored too.
        saved = next(n for n in self.names(self.here) if folders.is_replaced(n))
        self.later(minutes=61)
        self.assertNotIn(saved, self.names(self.nas))
        names, _ = restore.copies()
        today = f"{folders.made_at(saved):%Y-%m-%d}"
        self.assertEqual(self.answer(str(list(names).index(saved) + 1), today)[0], 0)
        self.assertEqual(self.totals(), lost)

    def test_sign_in_afterwards(self):
        self.lose()
        self.assertEqual(self.answer("1", "2026-12-22")[0], 0)
        self.patch(api, "now", lambda: NOW)
        with TestClient(api.app) as client:
            token = client.post("/sign-in", json={"email": base.EMAIL, "password": base.PASSWORD}).json()["token"]
            code = cred.totp_code(self.secret, int(NOW.timestamp()) // 30)
            token = client.post("/sign-in/code", json={"code": code}, headers={"authorization": f"Bearer {token}"}).json()["token"]
            client.headers["authorization"] = f"Bearer {token}"
            self.assertEqual(client.get("/me").json()["backup_warnings"], [])
            listed = client.post("/entries/find", json={"search": "droomfabriek"}).json()
        self.assertEqual((len(listed["entries"]), listed["entries"][0]["name"]), (10, "Droomfabriek NV"))
        self.assertEqual(listed["out"], sum(41241 + 7 * n + 8661 + n for n in range(0, 20, 2)))

    def test_from_the_nas_on_an_empty_server(self):
        """A new machine: an empty database with the same keys, and only the NAS has a copy."""
        for name in self.names(self.here):
            (self.here / name).unlink()
        with engine().begin() as c:
            c.execute(text("TRUNCATE users, entries, contacts, backup_runs, audit_log CASCADE"))
        code, said = self.answer("1", "2026-12-22")
        self.assertEqual(code, 0, said)
        self.assertEqual(self.totals(), self.before)
        run, = self.runs()   # during its own dump, this copy was still being made
        self.assertEqual((run.reason, run.state, run.nas, run.file_name, run.size_bytes), ("start", "done", "done", self.names(self.nas)[0], (self.nas / self.names(self.nas)[0]).stat().st_size))
        self.assertEqual(self.warnings(), [])

    def test_a_document_that_was_waiting(self):
        with open_db() as db:
            db.add(Draft(extracted={}, flags={}, file_ref="0" * 32, file_name="x.pdf", file_hash=b"x", source="pdf", state="reading", expires_at=NOW + timedelta(days=9999)))
            db.commit()
        self.service.backup("asked")
        self.assertEqual(self.answer("1", "2026-12-22")[0], 0)
        with open_db() as db:
            self.assertEqual([(d.state, d.problem) for d in db.scalars(select(Draft))], [("failed", "gone")])

    def test_nothing_without_the_right_date(self):
        for answers in ((), ("",), ("99",), ("0",), ("x",), ("1",), ("1", "yes"), ("1", "2026-12-23")):
            self.lose()
            now = self.totals()
            self.assertEqual(self.answer(*answers)[0], 1)
            self.assertEqual((self.totals(), len(self.runs())), (now, 1))

    def test_wrong_backup_key(self):
        with mock.patch.object(sealed, "backup_key", lambda: OTHER):
            self.assertEqual(self.unchanged("other_key"), 0)

    def test_missing_keys(self):
        for name in ("backup_key", "field_key", "hash_key"):
            keep = {n: (config.SECRETS / n).read_text() for n in ("backup_key", "field_key", "hash_key") if (config.SECRETS / n).exists()}
            with tempfile.TemporaryDirectory() as folder:
                for other, value in keep.items():
                    if other != name:
                        (Path(folder) / other).write_text(value)
                (Path(folder) / "db_password").write_text((config.SECRETS / "db_password").read_text())
                for module in ("tools.restore", "kwart.backup.service"):
                    result = subprocess.run([sys.executable, "-m", module], capture_output=True, text=True, cwd=ROOT / "api", timeout=60,
                                            env={**os.environ, "KWART_SECRETS": folder, "PYTHONPATH": str(ROOT / "api")})
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f"The secret '{name}' is missing", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.totals(), self.before)

    def test_wrong_field_key_or_hash_key(self):
        def key(fill):
            return base64.b64encode(bytes([fill]) * 32).decode()
        right = base64.b64encode(crypto.keys()._raw[1]).decode()
        for keys, problem in ((crypto.Keys(f"1:{key(5)}", key(6)), "field_key"), (crypto.Keys(f"2:{right}", key(6)), "field_key"), (crypto.Keys(f"1:{right}", key(6)), "hash_key")):
            with mock.patch.object(restore, "keys", lambda: keys):
                self.assertEqual(self.unchanged(problem), 0)

    def test_an_added_field_key_is_fine(self):
        more = crypto.Keys("1:" + base64.b64encode(crypto.keys()._raw[1]).decode() + "\n2:" + base64.b64encode(bytes(32)).decode(), base64.b64encode(crypto.keys()._hash_key).decode())
        with mock.patch.object(restore, "keys", lambda: more):
            self.assertEqual(self.answer("1", "2026-12-22")[0], 0)

    def test_damaged_and_cut_off(self):
        path = self.here / self.names(self.here)[0]
        good = path.read_bytes()
        for bad in (good[:40], good[:-1], good[:len(good) // 2], good[:5000] + b"\1\2" + good[5002:]):
            path.write_bytes(bad)
            self.unchanged("damaged")
        # The good one on the NAS is offered when the local one is gone.
        path.unlink()
        names = list(restore.copies()[0])
        self.assertEqual(self.answer(str(names.index(path.name) + 1), "2026-12-22")[0], 0)
        self.assertEqual(self.totals(), self.before)

    def test_newer_version(self):
        with mock.patch.object(restore, "ScriptDirectory") as scripts:
            scripts.from_config.return_value.walk_revisions.return_value = []
            self.unchanged("newer")

    def test_without_saving_the_current_one_nothing_happens(self):
        with mock.patch.object(folders.os, "fsync", side_effect=OSError(errno.ENOSPC, "")):
            self.unchanged("disk_full")

    def test_a_failure_at_the_last_step(self):
        with mock.patch.object(database, "swap", side_effect=database.psycopg.OperationalError):
            self.unchanged("database")
        with mock.patch.object(restore, "_prepare", side_effect=BackupError("field_key")):
            self.unchanged("field_key")

    def test_the_service_keeps_away_meanwhile(self):
        with database.alone():
            self.later(days=1)
            self.assertEqual(len(self.runs()), 1)
            self.assertIsNone(service.Service(KEY).step())
        self.later(seconds=3)
        self.assertEqual(len(self.runs()), 2)


class Settings(BackupTest):
    def setUp(self):
        super().setUp()
        api.app.dependency_overrides[api.signed_in] = lambda: None
        self.addCleanup(api.app.dependency_overrides.clear)
        self.client = TestClient(api.app)

    def test_backups(self):
        shown = self.client.get("/backups").json()
        self.assertEqual({k: shown[k] for k in ("here", "nas", "check", "busy", "silent", "runs")}, {"here": None, "nas": None, "check": None, "busy": False, "silent": False, "runs": []})
        self.assertEqual(self.client.post("/backups").status_code, 202)
        self.assertTrue(self.client.get("/backups").json()["busy"])
        self.service.step()
        shown = self.client.get("/backups").json()
        self.assertEqual((shown["busy"], shown["check"]["state"], [(r["kind"], r["reason"], r["nas"]) for r in shown["runs"]]),
                         (False, "done", [("check", "week", None), ("backup", "asked", "done")]))
        self.assertNotIn("file_name", shown["runs"][1])

    def test_signed_in_only(self):
        api.app.dependency_overrides.clear()
        for method, path in (("GET", "/backups"), ("POST", "/backups"), ("GET", "/categories"), ("PUT", "/categories/software")):
            self.assertEqual(self.client.request(method, path, json={"deductible": 1}).status_code, 401, path)

    def test_category_changes_only_later_suggestions(self):
        before = self.totals()
        was = {c["key"]: c["deductible"] for c in self.client.get("/categories").json()}
        self.addCleanup(self.client.put, "/categories/car_fuel", json={"deductible": was["car_fuel"]})
        for wrong in (-1, 10001, 50.5, "50", None):
            self.assertEqual(self.client.put("/categories/car_fuel", json={"deductible": wrong}).status_code, 422, wrong)
        self.assertEqual(self.client.put("/categories/nothing", json={"deductible": 0}).status_code, 404)
        for _ in range(2):
            self.assertEqual(self.client.put("/categories/car_fuel", json={"deductible": 3500}).status_code, 204)
        self.assertEqual({c["key"]: c["deductible"] for c in self.client.get("/entries/choices").json()["categories"]}, was | {"car_fuel": 3500})
        with open_db() as db:
            self.assertEqual(set(db.scalars(select(EntryLine.deductible_bp))), {5000})
            self.assertEqual([(a.record_table, a.fields) for a in db.scalars(select(AuditLog))], [("categories", ["default_deductible_bp"])])
        self.assertEqual(self.totals(), before)


if __name__ == "__main__":
    unittest.main()
