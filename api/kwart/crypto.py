"""Encryption of single fields, and keyed hashes to compare them without decrypting.

A stored field is: version (1 byte), nonce (12 bytes), then the AES-256-GCM result.
The version names the key, so a new key can be added while old rows stay readable.
"""

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import unicodedata
from functools import cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import LargeBinary
from sqlalchemy.types import TypeDecorator

from .config import ConfigError, read_secret

NONCE = 12


class DecryptError(Exception):
    """The key is not the one the data was written with, or the data was changed."""


def read_key(name: str, text: str) -> bytes:
    try:
        key = base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise ConfigError(f"The secret '{name}' is not a valid key (32 bytes in base64 expected).")
    return key


class Keys:
    """`field_key` holds one line per key, 'version:key'. The highest version writes, all of them read."""

    def __init__(self, field_text: str, hash_text: str):
        self._raw: dict[int, bytes] = {}
        for line in field_text.split():
            version, _, text = line.partition(":")
            if not version.isdecimal() or not 1 <= int(version) <= 255 or int(version) in self._raw:
                raise ConfigError("The secret 'field_key' is not valid ('version:key' lines expected, version 1 to 255).")
            self._raw[int(version)] = read_key("field_key", text)
        if not self._raw:
            raise ConfigError("The secret 'field_key' is empty.")
        self._ciphers = {version: AESGCM(key) for version, key in self._raw.items()}
        self._current = max(self._ciphers)
        self._hash_key = read_key("hash_key", hash_text)

    def encrypt(self, text: str, place: str) -> bytes:
        """`place` is the table and column. A value copied to another column can't be decrypted there."""
        nonce = os.urandom(NONCE)
        head = bytes([self._current])
        return head + nonce + self._ciphers[self._current].encrypt(nonce, text.encode(), head + place.encode())

    def decrypt(self, data: bytes, place: str) -> str:
        cipher = self._ciphers.get(data[0]) if data else None
        if cipher is None:
            raise DecryptError(f"No key for {place}")
        try:
            return cipher.decrypt(data[1:1 + NONCE], data[1 + NONCE:], data[:1] + place.encode()).decode()
        except (InvalidTag, ValueError):
            raise DecryptError(f"Wrong key or changed data in {place}") from None

    def checks(self) -> dict:
        """A small value per key, to recognise it later. It says nothing about the key itself."""
        def check(key: bytes) -> str:
            return hmac.digest(key, b"kwart: which key", hashlib.sha256)[:16].hex()
        return {"field_key": {str(version): check(key) for version, key in self._raw.items()}, "hash_key": check(self._hash_key)}

    def digest(self, kind: str, data: bytes) -> bytes:
        """HMAC-SHA256. `kind` keeps equal values of different kinds from having the same hash."""
        return hmac.digest(self._hash_key, kind.encode() + b"\0" + data, hashlib.sha256)


@cache
def keys() -> Keys:
    return Keys(read_secret("field_key"), read_secret("hash_key"))


def vat_hash(number: str) -> bytes:
    """The same hash however the number is written: 'BE 0999.888.777' and 'be0999888777'."""
    return keys().digest("vat", re.sub(r"[^A-Z0-9]", "", number.upper()).encode())


def invoice_number_hash(number: str) -> bytes:
    """Spec 3.3: the same hash for 'MR-12', 'mr 12' and 'MR/12.'. Only letters and digits count, unless there are none."""
    text = unicodedata.normalize("NFKC", number).casefold()
    return keys().digest("invoice", (re.sub(r"[\W_]", "", text) or re.sub(r"\s", "", text)).encode())


def name_hash(plain_name: str) -> bytes:
    return keys().digest("name", plain_name.encode())


def file_hash(content: bytes) -> bytes:
    return keys().digest("file", content)


class Encrypted(TypeDecorator):
    """A text column, encrypted before it leaves the app."""

    impl = LargeBinary
    cache_ok = True

    def __init__(self, place: str):
        super().__init__()
        self.place = place

    def process_bind_param(self, value, dialect):
        return None if value is None else keys().encrypt(value, self.place)

    def process_result_value(self, value, dialect):
        return None if value is None else keys().decrypt(bytes(value), self.place)


class EncryptedJson(Encrypted):
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return super().process_bind_param(None if value is None else json.dumps(value), dialect)

    def process_result_value(self, value, dialect):
        text = super().process_result_value(value, dialect)
        return None if text is None else json.loads(text)
