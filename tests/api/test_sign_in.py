"""Task 01, against a real PostgreSQL: tables, encryption at rest, sign-in, lockout. Needs an empty database."""

import sys
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from kwart import app as api, credentials as cred, sign_in  # noqa: E402
from kwart.crypto import invoice_number_hash, vat_hash  # noqa: E402
from kwart.db import engine, open_db  # noqa: E402
from kwart.models import AuditLog, Category, Contact, Draft, Entry, User  # noqa: E402
from tools import second_factor  # noqa: E402

EMAIL, PASSWORD = "someone@example.test", "four invented words here"
START = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
ALEMBIC = Config(ROOT / "api/alembic.ini")


def setUpModule():
    with engine().connect() as c:
        tables = c.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"))
        if tables and c.scalar(text("SELECT count(*) FROM users")):
            raise RuntimeError("This database has a user: use an empty test database")
    command.upgrade(ALEMBIC, "head")


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        with engine().begin() as c:
            c.execute(text("TRUNCATE audit_log, sessions, recovery_codes, users, extraction_stats, drafts, entry_lines, entries, "
                           "recurring_rules, contacts, vat_hints_seen"))
            c.execute(text("UPDATE sign_in_guard SET failures = 0, last_failure_at = NULL, blocked_until = NULL"))


class Tables(DatabaseTest):
    def test_models_match_the_migration_both_ways(self):
        command.check(ALEMBIC)
        command.downgrade(ALEMBIC, "base")
        with engine().connect() as c:
            self.assertEqual(c.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).all(), ["alembic_version"])
        command.upgrade(ALEMBIC, "head")

    def test_types(self):
        with engine().connect() as c:
            rows = c.execute(text("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema='public'")).all()
        for name, kind in rows:
            if name.endswith("_cents"):
                self.assertEqual(kind, "bigint", name)
            if name.endswith("_at") or name in ("at", "blocked_until"):
                self.assertEqual(kind, "timestamp with time zone", name)
            if name.endswith("_date"):
                self.assertEqual(kind, "date", name)
            self.assertNotIn(kind, ("real", "double precision", "numeric"), name)

    def test_seed(self):
        with open_db() as db:
            rates = {c.key: c.default_deductible_bp for c in db.scalars(select(Category))}
        self.assertEqual((rates["car_fuel"], rates["software"]), (5000, 10000))
        self.assertGreaterEqual(len(rates), 8)

    def make_entry(self, db, **changes):
        category = db.scalar(select(Category.id))
        contact = Contact(name="Droomfabriek NV", vat_number="BE0999888777", vat_number_hash=vat_hash("BE0999888777"), country="BE")
        db.add(contact)
        db.flush()
        entry = Entry(**{"direction": "out", "type": "invoice", "contact_id": contact.id, "category_id": category,
                         "invoice_number": "GEHEIM-42", "invoice_number_hash": invoice_number_hash("GEHEIM-42"),
                         "invoice_date": date(2026, 12, 1), "vat_treatment": "belgium", "note": "onder ons gezegd", "source": "manual", **changes})
        db.add(entry)
        db.flush()
        return entry

    def test_checks(self):
        for changes in ({"direction": "sideways"}, {"currency": "USD"}, {"type": "x"}, {"vat_treatment": "x"}, {"source": "x"}):
            with open_db() as db, self.assertRaises(IntegrityError, msg=changes):
                self.make_entry(db, **changes)
        for column, value in (("vat_rate_bp", 10001), ("vat_rate_bp", -1), ("deductible_bp", 10001)):
            with open_db() as db:
                entry = self.make_entry(db)
                row = {"vat_rate_bp": 2100, "deductible_bp": 10000, column: value}
                with self.assertRaises(IntegrityError):
                    db.execute(text("INSERT INTO entry_lines (entry_id, net_cents, vat_rate_bp, vat_cents, deductible_bp) "
                                    "VALUES (:e, -100, :vat_rate_bp, -21, :deductible_bp)"), {"e": entry.id, **row})

    def test_nothing_readable_in_the_raw_rows(self):
        with open_db() as db:
            entry = self.make_entry(db)
            db.add(Draft(extracted={"party_name": "Droomfabriek NV", "total": 12345}, flags={"total": "flagged"}, file_name="droomfabriek.pdf",
                         file_hash=b"x", source="pdf", state="ready", expires_at=START))
            sign_in.start_setup(db, EMAIL, PASSWORD, START)
            secret = db.scalar(select(User.totp_secret))
            db.commit()
            entry_id = entry.id
        with engine().connect() as c:
            raw = b""
            for table in ("contacts", "entries", "drafts", "users", "sessions"):
                for row in c.execute(text(f"SELECT * FROM {table}")):
                    raw += b"|".join(bytes(v) if isinstance(v, memoryview | bytes) else str(v).encode() for v in row)
        for word in ("Droomfabriek", "BE0999888777", "0999888777", "GEHEIM", "onder ons", "party_name", "12345", "flagged", secret, PASSWORD):
            self.assertNotIn(word.lower().encode(), raw.lower(), word)
        with open_db() as db:
            entry = db.get(Entry, entry_id)
            self.assertEqual((entry.invoice_number, entry.note), ("GEHEIM-42", "onder ons gezegd"))
            self.assertEqual(db.scalar(select(Contact).where(Contact.vat_number_hash == vat_hash("be 0999.888.777"))).name, "Droomfabriek NV")
            self.assertEqual(db.scalar(select(Draft)).extracted["total"], 12345)

    def test_a_database_error_shows_no_values(self):
        with open_db() as db, self.assertRaises(IntegrityError) as caught:
            db.execute(text("INSERT INTO users (id, email, password_hash, totp_secret) VALUES (2, :e, :p, 'x')"), {"e": EMAIL, "p": PASSWORD})
        self.assertNotIn(PASSWORD, str(caught.exception).split("DETAIL")[0])


class SignIn(DatabaseTest):
    def setUp(self):
        super().setUp()
        self.now = START
        self.enterContext(mock.patch.object(api, "now", lambda: self.now))
        self.client = self.enterContext(TestClient(api.app))

    def call(self, method, path, token="", ip="192.168.0.20", **body):
        headers = {"authorization": f"Bearer {token}", "x-client-ip": ip}
        return self.client.request(method, path, headers=headers, json=body or None)

    def code(self, steps=0):
        with open_db() as db:
            secret = db.scalar(select(User.totp_secret))
        return cred.totp_code(secret, int(self.now.timestamp()) // 30 + steps)

    def setup_account(self):
        token = self.call("POST", "/setup", email=EMAIL, password=PASSWORD).json()["token"]
        answer = self.call("POST", "/setup/authenticator", token, code=self.code()).json()
        self.now += timedelta(minutes=1)
        return answer["token"], answer["recovery_codes"]

    def password(self, email=EMAIL, password=PASSWORD):
        return self.call("POST", "/sign-in", email=email, password=password)

    def wrong_code(self):
        return f"{(int(self.code()) + 1) % 1_000_000:06}"

    def events(self):
        with open_db() as db:
            return [(row.event, str(row.ip) if row.ip else None) for row in db.scalars(select(AuditLog).order_by(AuditLog.id))]

    def test_setup_then_it_disappears(self):
        self.assertTrue(self.call("GET", "/setup").json()["needed"])
        self.assertEqual(self.call("POST", "/setup", email=EMAIL, password="elevenchars").status_code, 422)
        self.assertEqual(self.call("POST", "/setup", email="nobody", password=PASSWORD).status_code, 422)
        token = self.call("POST", "/setup", email=EMAIL, password=PASSWORD).json()["token"]
        self.assertEqual(self.password().status_code, 401)   # not an account yet
        self.assertEqual(self.call("GET", "/me", token).status_code, 401)
        shown = self.call("GET", "/setup/authenticator", token).json()
        self.assertEqual(len(shown["secret"]), 32)
        self.assertEqual(self.call("POST", "/setup/authenticator", token, code=self.wrong_code()).status_code, 401)
        self.assertTrue(self.call("GET", "/setup").json()["needed"])   # an unfinished setup can be started again
        done = self.call("POST", "/setup/authenticator", token, code=self.code()).json()
        self.assertEqual(len(done["recovery_codes"]), 10)
        self.assertEqual(self.call("GET", "/me", done["token"]).json(), {"email": EMAIL, "theme": "dark", "start_date": None, "backup_warnings": ["never"]})
        self.assertFalse(self.call("GET", "/setup").json()["needed"])
        for method, path, body in (("POST", "/setup", {"email": "x@y.z", "password": PASSWORD}), ("GET", "/setup/authenticator", {}),
                                   ("POST", "/setup/authenticator", {"code": "123456"})):
            self.assertEqual(self.call(method, path, token, **body).status_code, 404)

    def test_a_second_setup_replaces_an_unfinished_one(self):
        first = self.call("POST", "/setup", email="other@example.test", password=PASSWORD).json()["token"]
        self.call("POST", "/setup", email=EMAIL, password=PASSWORD)
        self.assertEqual(self.call("GET", "/setup/authenticator", first).status_code, 410)

    def test_sign_in_needs_both_steps(self):
        self.setup_account()
        step = self.password(f"  {EMAIL.upper()} ").json()["token"]
        self.assertEqual(self.call("GET", "/me", step).status_code, 401)
        token = self.call("POST", "/sign-in/code", step, code=self.code()).json()["token"]
        self.assertEqual(self.call("GET", "/me", token).status_code, 200)
        self.assertEqual(self.call("POST", "/sign-in/code", step, code=self.code(1)).status_code, 410)   # a step works once

    def test_a_used_code_is_refused(self):
        _, recovery = self.setup_account()
        code = self.code()
        self.assertEqual(self.call("POST", "/sign-in/code", self.password().json()["token"], code=code).status_code, 200)
        self.assertEqual(self.call("POST", "/sign-in/code", self.password().json()["token"], code=code).status_code, 401)
        for expected in (200, 401):
            answer = self.call("POST", "/sign-in/code", self.password().json()["token"], code=recovery[3].upper())
            self.assertEqual(answer.status_code, expected)
        self.assertEqual(self.call("POST", "/sign-in/code", self.password().json()["token"], code=recovery[4]).status_code, 200)

    def test_same_answer_for_a_wrong_email_and_a_wrong_password(self):
        self.setup_account()
        wrong_email, wrong_password = self.password(email="x@example.test"), self.password(password="not the right one")
        self.assertEqual((wrong_email.status_code, wrong_email.json()), (wrong_password.status_code, wrong_password.json()))

    def test_slowed_then_locked(self):
        self.setup_account()
        for _ in range(4):
            self.assertEqual(self.password(password="wrong").status_code, 401)
        answer = self.password(password="wrong")
        self.assertEqual((answer.status_code, answer.json()["detail"]["wait"]), (429, 30))
        self.assertEqual(self.password().status_code, 429)   # even the right password waits
        self.assertEqual(self.password(email="x@example.test").status_code, 429)
        for _ in range(4):
            self.now += timedelta(seconds=31)
            self.assertEqual(self.password(email="x@example.test", password="wrong").json()["detail"]["wait"], 30)
        self.now += timedelta(seconds=31)
        self.assertEqual(self.password(password="wrong").json()["detail"]["wait"], 900)
        self.now += timedelta(minutes=14, seconds=59)
        self.assertEqual(self.password().status_code, 429)
        self.now += timedelta(seconds=2)
        step = self.password()
        self.assertEqual(step.status_code, 200)
        self.assertEqual(self.call("POST", "/sign-in/code", step.json()["token"], code=self.code()).status_code, 200)
        self.assertIn(("sign_in_locked", "192.168.0.20"), self.events())

    def test_wrong_codes_count_too_and_a_right_password_does_not_reset(self):
        self.setup_account()
        for _ in range(4):
            step = self.password().json()["token"]
            self.assertEqual(self.call("POST", "/sign-in/code", step, code=self.wrong_code()).status_code, 401)
        step = self.password().json()["token"]
        self.assertEqual(self.call("POST", "/sign-in/code", step, code="abcde-fghjk").status_code, 429)
        self.assertEqual(self.call("POST", "/sign-in/code", step, code=self.code()).status_code, 429)
        self.now += timedelta(seconds=31)
        self.assertEqual(self.call("POST", "/sign-in/code", step, code=self.code()).status_code, 200)
        self.assertEqual(self.password(password="wrong").status_code, 401)   # the count started again

    def test_parallel_attempts_are_all_counted(self):
        from concurrent.futures import ThreadPoolExecutor
        self.setup_account()
        with ThreadPoolExecutor(8) as pool:
            answers = list(pool.map(lambda _: self.password(password="wrong").status_code, range(8)))
        self.assertEqual((answers.count(401), answers.count(429)), (4, 4))

    def test_sessions_end(self):
        token, _ = self.setup_account()
        self.now = START + timedelta(hours=11, minutes=59)
        self.assertEqual(self.call("GET", "/me", token).status_code, 200)
        self.now = START + timedelta(hours=12)
        self.assertEqual(self.call("GET", "/me", token).status_code, 401)
        step = self.password().json()["token"]
        token = self.call("POST", "/sign-in/code", step, code=self.code()).json()["token"]
        self.call("POST", "/sign-out", token)
        self.assertEqual(self.call("GET", "/me", token).status_code, 401)
        with engine().connect() as c:
            self.assertEqual(c.scalar(text("SELECT count(*) FROM sessions")), 0)
        step = self.password().json()["token"]
        self.now += timedelta(minutes=10)
        self.assertEqual(self.call("POST", "/sign-in/code", step, code=self.code()).status_code, 410)

    def test_theme(self):
        token, _ = self.setup_account()
        self.assertEqual(self.call("PUT", "/me/theme", token, theme="light").status_code, 204)
        self.assertEqual(self.call("GET", "/me", token).json()["theme"], "light")
        self.assertEqual(self.call("PUT", "/me/theme", token, theme="pink").status_code, 422)
        self.assertEqual(self.call("PUT", "/me/theme", theme="dark").status_code, 401)

    def test_audit_log(self):
        token, recovery = self.setup_account()
        self.password(password="wrong wrong wrong")
        self.call("POST", "/sign-out", token, ip="not an address")
        step = self.password().json()["token"]
        self.call("POST", "/sign-in/code", step, code=recovery[0], ip="::ffff:192.168.0.21")
        self.assertEqual(self.events(), [("setup", "192.168.0.20"), ("sign_in_failed", "192.168.0.20"), ("sign_out", None),
                                         ("sign_in_recovery_code", "192.168.0.21")])
        with engine().connect() as c:
            raw = str(c.execute(text("SELECT * FROM audit_log")).all())
        for secret in (EMAIL, PASSWORD, "wrong wrong", recovery[0]):
            self.assertNotIn(secret, raw)

    def test_a_refused_request_does_not_repeat_the_password(self):
        answer = self.client.post("/sign-in", json={"email": 5, "password": PASSWORD})
        self.assertEqual((answer.status_code, answer.json()), (422, {"detail": "invalid"}))

    def test_reset_after_a_lost_phone(self):
        session, recovery = self.setup_account()
        for _ in range(5):
            self.password(password="wrong")
        with open_db() as db:
            old = db.scalar(select(User.totp_secret))
        new = cred.new_totp_secret()
        with mock.patch.object(cred, "new_totp_secret", lambda: new), mock.patch("builtins.print"), \
                mock.patch("segno.QRCode.terminal"), mock.patch("builtins.input", side_effect=EOFError):
            self.assertEqual(second_factor.reset(), 1)
        with open_db() as db:
            self.assertEqual(db.scalar(select(User.totp_secret)), old)
        real = int(datetime.now(UTC).timestamp()) // 30
        with mock.patch.object(cred, "new_totp_secret", lambda: new), mock.patch("builtins.print"), \
                mock.patch("segno.QRCode.terminal"), mock.patch("builtins.input", side_effect=["000", cred.totp_code(new, real)]):
            self.assertEqual(second_factor.reset(), 0)
        self.assertEqual(self.call("GET", "/me", session).status_code, 401)
        self.now = datetime.now(UTC) + timedelta(minutes=2)
        step = self.password()
        self.assertEqual(step.status_code, 200)   # the wait is lifted
        self.assertEqual(self.call("POST", "/sign-in/code", step.json()["token"], code=recovery[0]).status_code, 401)
        self.assertEqual(self.call("POST", "/sign-in/code", step.json()["token"], code=self.code()).status_code, 200)


if __name__ == "__main__":
    unittest.main()
