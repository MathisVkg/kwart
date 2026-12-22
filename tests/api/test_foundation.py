"""Task 01: keys, encryption, credentials. No database needed. Every value is invented."""

import base64
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from kwart import config, credentials as cred, crypto  # noqa: E402
from kwart.config import ConfigError  # noqa: E402


def key(fill: int) -> str:
    return base64.b64encode(bytes([fill]) * 32).decode()


KEYS = crypto.Keys(f"1:{key(1)}", key(9))


class Encryption(unittest.TestCase):
    def test_round_trip(self):
        for text in ("", "Droomfabriek NV", "é€🙂" * 500):
            self.assertEqual(KEYS.decrypt(KEYS.encrypt(text, "contacts.name"), "contacts.name"), text)

    def test_same_text_never_looks_the_same(self):
        first, second = (KEYS.encrypt("Droomfabriek NV", "contacts.name") for _ in range(2))
        self.assertNotEqual(first, second)
        self.assertNotIn(b"Droomfabriek", first)
        self.assertEqual(first[0], 1)

    def test_wrong_key_changed_data_or_other_column_fails(self):
        data = KEYS.encrypt("Droomfabriek NV", "contacts.name")
        with self.assertRaises(crypto.DecryptError):
            crypto.Keys(f"1:{key(2)}", key(9)).decrypt(data, "contacts.name")
        with self.assertRaises(crypto.DecryptError):
            KEYS.decrypt(data, "entries.note")
        for position in range(len(data)):
            changed = bytearray(data)
            changed[position] ^= 1
            with self.assertRaises(crypto.DecryptError):
                KEYS.decrypt(bytes(changed), "contacts.name")
        for short in (b"", data[:1], data[:12], data[:20]):
            with self.assertRaises(crypto.DecryptError):
                KEYS.decrypt(short, "contacts.name")

    def test_a_new_key_writes_and_the_old_one_still_reads(self):
        old = KEYS.encrypt("before", "entries.note")
        both = crypto.Keys(f"1:{key(1)}\n2:{key(2)}", key(9))
        self.assertEqual(both.decrypt(old, "entries.note"), "before")
        new = both.encrypt("after", "entries.note")
        self.assertEqual(new[0], 2)
        self.assertEqual(both.decrypt(new, "entries.note"), "after")
        with self.assertRaises(crypto.DecryptError):
            KEYS.decrypt(new, "entries.note")


class Hashes(unittest.TestCase):
    def test_same_input_same_hash(self):
        with mock.patch.object(crypto, "keys", lambda: KEYS):
            self.assertEqual(crypto.vat_hash("BE 0999.888.777"), crypto.vat_hash("be0999888777"))
            self.assertNotEqual(crypto.vat_hash("BE0999888777"), crypto.vat_hash("BE0999888778"))
            self.assertEqual(crypto.invoice_number_hash("F-2026 12"), crypto.invoice_number_hash("f-202612"))
            for same in ("MR-12/04", "mr 12 04", "MR.12.04", "M R 12-04", "Mr–12_04"):
                self.assertEqual(crypto.invoice_number_hash(same), crypto.invoice_number_hash("MR1204"), same)
            for other in ("MR1205", "MR124", "R1204", "1204", "É1204"):
                self.assertNotEqual(crypto.invoice_number_hash(other), crypto.invoice_number_hash("MR1204"), other)
            self.assertNotEqual(crypto.invoice_number_hash("-"), crypto.invoice_number_hash("/"))
            self.assertEqual(crypto.file_hash(b"abc"), crypto.file_hash(b"abc"))
            self.assertEqual(len(crypto.file_hash(b"abc")), 32)

    def test_depends_on_the_key_and_the_kind(self):
        self.assertNotEqual(KEYS.digest("vat", b"x"), KEYS.digest("invoice", b"x"))
        self.assertNotEqual(KEYS.digest("vat", b"x"), crypto.Keys(f"1:{key(1)}", key(8)).digest("vat", b"x"))


class Secrets(unittest.TestCase):
    def run_keys(self, folder):
        return subprocess.run([sys.executable, ROOT / "api/tools/keys.py", "generate", folder], capture_output=True, text=True)

    def test_generate_once(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder) / "secrets"
            first = self.run_keys(folder)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertIn("password manager", first.stdout)
            values = {p.name: p.read_text() for p in folder.iterdir()}
            self.assertEqual(set(values), {"field_key", "hash_key", "backup_key", "db_password"})
            for value in values.values():
                self.assertNotIn(value.strip(), first.stdout + first.stderr)
            crypto.Keys(values["field_key"], values["hash_key"])
            (folder / "hash_key").chmod(0o644)
            (folder / "hash_key").unlink()
            again = self.run_keys(folder)   # one is gone: only that one is created, with a warning
            self.assertEqual(again.returncode, 0)
            self.assertIn("Created in", again.stdout)
            self.assertIn("WARNING", again.stdout)
            now = {p.name: p.read_text() for p in folder.iterdir()}
            self.assertNotEqual(now.pop("hash_key"), values["hash_key"])
            self.assertEqual(now, {k: v for k, v in values.items() if k != "hash_key"})

    def test_an_older_installation_gets_only_its_backup_key(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("field_key", "hash_key", "db_password"):
                (Path(folder) / name).write_text(name)
            first, second = self.run_keys(folder), self.run_keys(folder)
            self.assertIn("Created in", first.stdout)
            self.assertNotIn("WARNING", first.stdout)
            self.assertIn("Nothing was missing", second.stdout)
            self.assertEqual((Path(folder) / "field_key").read_text(), "field_key")
            self.assertEqual(len(base64.b64decode((Path(folder) / "backup_key").read_text())), 32)

    def test_missing_or_damaged_key_is_named(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(config, "SECRETS", Path(folder)):
            with self.assertRaisesRegex(ConfigError, "'field_key' is missing"):
                config.read_secret("field_key")
            (Path(folder) / "field_key").write_text("\n")
            with self.assertRaisesRegex(ConfigError, "'field_key' is empty"):
                config.read_secret("field_key")
        for field_text, hash_text, name in (("rubbish", key(1), "field_key"), ("1:abc", key(1), "field_key"),
                                            (f"0:{key(1)}", key(1), "field_key"), (f"1:{key(1)} 1:{key(2)}", key(1), "field_key"),
                                            (f"1:{key(1)}", "abc", "hash_key")):
            with self.assertRaisesRegex(ConfigError, f"'{name}'"):
                crypto.Keys(field_text, hash_text)

    def test_the_api_refuses_to_start(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "field_key").write_text(f"1:{key(1)}")
            result = subprocess.run([sys.executable, "-m", "kwart.start"], capture_output=True, text=True, cwd=ROOT / "api",
                                    env={**os.environ, "KWART_SECRETS": folder, "PYTHONPATH": str(ROOT / "api")})
            self.assertEqual(result.returncode, 1)
            self.assertIn("Kwart can't start. The secret 'hash_key' is missing", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn(key(1), result.stderr)


class Passwords(unittest.TestCase):
    def test_argon2id(self):
        hashed = cred.hash_password("correct horse battery")
        self.assertTrue(hashed.startswith("$argon2id$"))
        self.assertTrue(cred.verify_password(hashed, "correct horse battery"))
        self.assertFalse(cred.verify_password(hashed, "correct horse batterY"))
        self.assertFalse(cred.verify_password(None, "correct horse battery"))
        self.assertFalse(cred.verify_password("damaged", "x"))

    def test_same_letters_from_another_keyboard(self):
        self.assertTrue(cred.verify_password(cred.hash_password("cafe\u0301 au lait!!"), "caf\u00e9 au lait!!"))

    def test_length(self):
        for password, fine in (("a" * 11, False), ("a" * 12, True), ("é" * 12, True), ("a" * 200, True), ("a" * 201, False)):
            self.assertEqual(cred.password_length_ok(password), fine)


class Codes(unittest.TestCase):
    SECRET = base64.b32encode(b"12345678901234567890").decode()   # the published test key of RFC 6238

    def test_published_values(self):
        for moment, code in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")):
            self.assertEqual(cred.totp_code(self.SECRET, moment // 30), code)

    def test_one_step_of_tolerance(self):
        now = 1_800_000_000
        step = now // 30
        for offset, fine in ((-2, False), (-1, True), (0, True), (1, True), (2, False)):
            found = cred.totp_step(self.SECRET, cred.totp_code(self.SECRET, step + offset), now, 0)
            self.assertEqual(found, step + offset if fine else None)

    def test_used_code_is_refused(self):
        now = 1_800_000_000
        step = now // 30
        code = cred.totp_code(self.SECRET, step)
        self.assertIsNone(cred.totp_step(self.SECRET, code, now, step))
        self.assertIsNone(cred.totp_step(self.SECRET, cred.totp_code(self.SECRET, step - 1), now, step))
        for rubbish in ("", "12345", "abcdef"):
            self.assertIsNone(cred.totp_step(self.SECRET, rubbish, now, 0))

    def test_recovery_codes(self):
        codes = cred.new_recovery_codes()
        self.assertEqual((len(codes), len(set(codes))), (10, 10))
        hashed = cred.hash_recovery_code(codes[0])
        self.assertTrue(hashed.startswith("$argon2id$"))
        self.assertTrue(cred.verify_recovery_code(hashed, codes[0].upper().replace("-", " ")))
        self.assertFalse(cred.verify_recovery_code(hashed, codes[1]))
        self.assertFalse(cred.looks_like_recovery_code("123"))


if __name__ == "__main__":
    unittest.main()
