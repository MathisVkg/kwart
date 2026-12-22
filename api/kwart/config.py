"""Settings from the environment, and secrets from files (Docker secrets)."""

import os
from pathlib import Path

from sqlalchemy import URL

SECRETS = Path(os.environ.get("KWART_SECRETS", "/run/secrets"))


class ConfigError(Exception):
    """Something is missing or wrong at start. The message is safe to show: it never holds a secret."""


def read_secret(name: str) -> str:
    path = SECRETS / name
    try:
        text = path.read_text("ascii").strip()
    except FileNotFoundError:
        raise ConfigError(f"The secret '{name}' is missing ({path}). Create the keys with: python api/tools/keys.py generate") from None
    except OSError:
        raise ConfigError(f"The secret '{name}' exists but can't be read ({path}). Check the permissions of the file.") from None
    except UnicodeDecodeError:
        raise ConfigError(f"The secret '{name}' is not a text file ({path}).") from None
    if not text:
        raise ConfigError(f"The secret '{name}' is empty ({path}).")
    return text


def database_url(name: str | None = None) -> URL:
    env = os.environ.get
    return URL.create(
        "postgresql+psycopg", env("KWART_DB_USER", "kwart"), read_secret("db_password"),
        env("KWART_DB_HOST", "db"), int(env("KWART_DB_PORT", "5432")), name or env("KWART_DB_NAME", "kwart"),
    )
