"""Starts the API: checks the keys, brings the database up to date, then serves."""

import os
import sys
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config

from . import files, jobs
from .config import ConfigError, database_url
from .crypto import keys
from .db import open_db
from .sign_in import active_user

ALEMBIC = Path(__file__).resolve().parents[1] / "alembic.ini"

KEYS_WARNING = """\
----------------------------------------------------------------------
  Losing the keys means losing the encrypted data, for good.
  Keep a copy of field_key, hash_key and db_password in a password manager.
----------------------------------------------------------------------"""


def main() -> None:
    try:
        keys()
        database_url()
    except ConfigError as error:
        sys.exit(f"Kwart can't start. {error}")
    if os.environ.get("KWART_LLM", "off") != "off":
        sys.exit("Kwart can't start. KWART_LLM must be 'off': this version reads documents with rules only.")
    if not os.access(files.FOLDER, os.W_OK):
        sys.exit(f"Kwart can't start. The memory-only folder {files.FOLDER} is missing or can't be written. Use the current compose file.")
    command.upgrade(Config(ALEMBIC), "head")
    with open_db() as db:
        if active_user(db) is None:
            print(KEYS_WARNING, flush=True)
            print("No account yet: open Kwart in the browser to create it.", flush=True)
    jobs.start()
    uvicorn.run("kwart.app:app", host="0.0.0.0", port=8000, access_log=False, server_header=False)
    jobs.shut_down()


if __name__ == "__main__":
    main()
