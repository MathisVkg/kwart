"""Creates the secrets of Kwart. Needs nothing but Python, so it also runs outside the containers.

    python keys.py generate [folder]

Losing these files means losing the encrypted data for good. Keep a copy in a password manager.
"""

import base64
import os
import secrets
import sys
from pathlib import Path


def _new() -> dict[str, str]:
    def key() -> str:
        return base64.b64encode(secrets.token_bytes(32)).decode()

    return {"field_key": f"1:{key()}", "hash_key": key(), "db_password": secrets.token_urlsafe(32)}


def generate(folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    values = _new()
    if existing := [name for name in values if (folder / name).exists()]:
        print(f"Nothing written: {', '.join(existing)} already in {folder}.", file=sys.stderr)
        print("Replacing keys makes the encrypted data unreadable. Move the old files away first if you are sure.", file=sys.stderr)
        return 1
    for name, value in values.items():
        with open(folder / name, "x", encoding="ascii", newline="\n") as file:
            file.write(value + "\n")
        # Readable by the containers, which run under different users. The folder keeps everyone else out.
        os.chmod(folder / name, 0o444)
    os.chmod(folder, 0o700)
    print(f"Written to {folder}: {', '.join(values)}")
    print("IMPORTANT: without field_key and hash_key, the encrypted data is lost for good.")
    print("Copy the three files to your password manager now.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[1] != "generate":
        sys.exit("Usage: python keys.py generate [folder]")
    sys.exit(generate(Path(sys.argv[2] if len(sys.argv) == 3 else os.environ.get("KWART_SECRETS", "/run/secrets"))))
