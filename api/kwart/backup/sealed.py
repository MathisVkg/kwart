"""The format of a copy: compressed by pg_dump, encrypted with `backup_key`, readable only as a whole.

    8 bytes "KWARTBK1", 16 bytes to recognise the key, 32 random bytes, then parts of at most 1 MB.

Each part is its length (4 bytes) and its AES-256-GCM result. The key of a copy is derived from `backup_key` and
the random bytes, and the nonce counts the parts, so no nonce is ever used twice. The last part is marked in its
nonce: a copy that was cut off, extended, reordered or changed doesn't open. The first part holds the notes: when
it was made, and the number of rows of each table.
"""

import hashlib
import hmac
import json
import os
from collections.abc import Iterator
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from ..config import read_secret
from ..crypto import read_key
from . import BackupError

MAGIC, CHECK, SALT, PART, TAG = b"KWARTBK1", 16, 32, 1 << 20, 16


def backup_key() -> bytes:
    return read_key("backup_key", read_secret("backup_key"))


def _check(key: bytes) -> bytes:
    return hmac.digest(key, b"kwart: which backup_key", hashlib.sha256)[:CHECK]


def _cipher(key: bytes, salt: bytes) -> AESGCM:
    return AESGCM(HKDF(SHA256(), 32, salt, b"kwart backup 1").derive(key))


def _nonce(number: int, last: bool) -> bytes:
    return number.to_bytes(11, "big") + bytes([last])


class Sealer:
    """Encrypts what is written to it. Nothing is complete before `finish`."""

    def __init__(self, out: BinaryIO, key: bytes, notes: dict):
        salt = os.urandom(SALT)
        self._out, self._head, self._cipher = out, MAGIC + _check(key) + salt, _cipher(key, salt)
        self._number, self._waiting = 0, bytearray()
        out.write(self._head)
        self._part(json.dumps(notes).encode())

    def _part(self, data: bytes, last: bool = False) -> None:
        sealed = self._cipher.encrypt(_nonce(self._number, last), data, self._head)
        self._out.write(len(sealed).to_bytes(4, "big") + sealed)
        self._number += 1

    def write(self, data: bytes) -> None:
        self._waiting += data
        while len(self._waiting) > PART:
            self._part(bytes(self._waiting[:PART]))
            del self._waiting[:PART]

    def finish(self) -> None:
        self._part(bytes(self._waiting), last=True)
        self._waiting.clear()


def unseal(file: BinaryIO, key: bytes) -> tuple[dict, Iterator[bytes]]:
    """The notes, then the dump in parts. It is only whole once the parts ended without an error."""
    head = file.read(len(MAGIC) + CHECK + SALT)
    if len(head) != len(MAGIC) + CHECK + SALT or not head.startswith(MAGIC):
        raise BackupError("damaged")
    if not hmac.compare_digest(head[len(MAGIC):-SALT], _check(key)):
        raise BackupError("other_key")
    cipher = _cipher(key, head[-SALT:])

    def parts() -> Iterator[bytes]:
        number, last = 0, False
        while not last:
            size = int.from_bytes(file.read(4), "big")
            sealed = file.read(size) if TAG <= size <= PART + TAG else b""
            if not sealed or len(sealed) != size:
                raise BackupError("damaged")
            last = not file.peek(1)   # nothing follows, so it must be the part that was marked as the last
            try:
                yield cipher.decrypt(_nonce(number, last), sealed, head)
            except InvalidTag:
                raise BackupError("damaged") from None
            number += 1

    opened = parts()
    return json.loads(next(opened)), opened


def read_through(file: BinaryIO, key: bytes) -> dict:
    """Checks every byte of a copy without keeping anything but its notes."""
    notes, parts = unseal(file, key)
    for _ in parts:
        pass
    return notes
