"""Creates the secrets of Kwart that are missing. Needs nothing but Python, so it also runs outside the containers.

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

    return {"field_key": f"1:{key()}", "hash_key": key(), "backup_key": key(), "db_password": secrets.token_urlsafe(32)}


def generate(folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    created, kept = [], []
    for name, value in _new().items():
        try:
            file = open(folder / name, "x", encoding="ascii", newline="\n")   # "x": never writes over a file
        except FileExistsError:
            kept.append(name)
            continue
        with file:
            file.write(value + "\n")
        # Readable by the containers, which run under different users. The folder keeps everyone else out.
        os.chmod(folder / name, 0o444)
        created.append(name)
    os.chmod(folder, 0o700)
    if kept:
        print(f"Already in {folder}, left as they are: {', '.join(kept)}")
    if not created:
        print("Nothing was missing.")
        return 0
    print(f"Created in {folder}: {', '.join(created)}")
    if kept and {"field_key", "hash_key", "db_password"} & set(created):
        print("WARNING: a new key can't read data that was written with a lost one. If Kwart already has data,")
        print("stop here, delete the files just created, and put the old ones back from your password manager.")
    print("IMPORTANT: copy the new files to your password manager now. Without field_key and hash_key, the encrypted")
    print("data is lost for good. Without backup_key, no backup can be opened.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[1] != "generate":
        sys.exit("Usage: python keys.py generate [folder]")
    sys.exit(generate(Path(sys.argv[2] if len(sys.argv) == 3 else os.environ.get("KWART_SECRETS", "/run/secrets"))))
