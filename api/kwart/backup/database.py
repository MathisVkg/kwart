"""Dumping the database into a copy, and restoring a copy into another database. The real one is only ever replaced by `swap`."""

import os
import subprocess
import time
from contextlib import contextmanager, suppress

import psycopg
from psycopg import sql

from ..config import database_url
from ..crypto import keys
from . import BackupError, sealed

PROGRAMS = "/usr/lib/postgresql/18/bin"
CHECKING, RESTORING, REPLACED = "kwart_check", "kwart_restore", "kwart_replaced"
_LOCK = 0x6B77617274   # one backup, check or restore at a time


def real() -> str:
    return database_url().database


def connect(name: str, **options):
    url = database_url()
    return psycopg.connect(host=url.host, port=url.port, user=url.username, password=url.password, dbname=name, connect_timeout=10, **options)


def _run(program: str, name: str, *arguments: str, **pipes) -> subprocess.Popen:
    """What it writes to stderr is dropped: with an error, PostgreSQL can repeat a row there."""
    url = database_url()
    env = {"PATH": os.environ.get("PATH", ""), "PGHOST": url.host, "PGPORT": str(url.port), "PGUSER": url.username, "PGPASSWORD": url.password,
           "PGDATABASE": name, "PGCONNECT_TIMEOUT": "10", "LC_ALL": "C.UTF-8"}
    return subprocess.Popen([f"{PROGRAMS}/{program}", "--no-password", *arguments], env=env, stderr=subprocess.DEVNULL, **pipes)


@contextmanager
def alone(wait: bool = True):
    """Keeps a backup, a check and a restore apart, also between two containers. Gives False when another one is busy and `wait` is off."""
    with connect("postgres", autocommit=True) as db:
        got = db.execute("SELECT pg_try_advisory_lock(%s)", (_LOCK,)).fetchone()[0]
        if not got and wait:
            db.execute("SELECT pg_advisory_lock(%s)", (_LOCK,))
            got = True
        yield got


def count_rows(db) -> dict[str, int]:
    tables = db.execute("SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                        "WHERE c.relkind = 'r' AND n.nspname = 'public' ORDER BY 1").fetchall()
    return {name: db.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(name))).fetchone()[0] for (name,) in tables}


def dump(out, key: bytes, made: str) -> None:
    """The whole database into `out`, encrypted on its way: nothing readable touches the disk. Rows are counted in the same moment of the database."""
    try:
        with connect(real()) as db:
            db.isolation_level, db.read_only = psycopg.IsolationLevel.REPEATABLE_READ, True
            snapshot = db.execute("SELECT pg_export_snapshot()").fetchone()[0]
            schema = db.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            sealer = sealed.Sealer(out, key, {"made": made, "schema": schema, "rows": count_rows(db), "keys": keys().checks()})
            process = _run("pg_dump", real(), "--format=custom", "--compress=6", "--no-owner", f"--snapshot={snapshot}", stdout=subprocess.PIPE)
            try:
                while part := process.stdout.read(sealed.PART):
                    sealer.write(part)
                if process.wait():
                    raise BackupError("database")
            finally:
                process.kill()
                process.wait()
                process.stdout.close()
            sealer.finish()
    except psycopg.Error:
        raise BackupError("database") from None


def _temporary(name: str) -> str:
    if name not in (CHECKING, RESTORING, REPLACED) or name == real():
        raise RuntimeError("not a temporary database")
    return name


def drop(name: str) -> None:
    with connect("postgres", autocommit=True) as db:
        db.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(_temporary(name))))


def restore_into(name: str, file, key: bytes) -> dict:
    """Restores an open copy into a new, temporary database, and compares the rows. Gives the notes of the copy."""
    notes, parts = sealed.unseal(file, key)
    drop(name)
    with connect("postgres", autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(_temporary(name))))
    process = _run("pg_restore", name, f"--dbname={name}", "--no-owner", "--exit-on-error", "--single-transaction", stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    try:
        listening = True
        for part in parts:   # to the end, also when pg_restore stopped: a damaged copy is the better explanation
            try:
                if listening:
                    process.stdin.write(part)
            except BrokenPipeError:
                listening = False
        with suppress(BrokenPipeError):
            process.stdin.close()
        if process.wait():
            raise BackupError("restoring")
    finally:
        process.kill()
        process.wait()
        with suppress(BrokenPipeError):
            process.stdin.close()
    with connect(name) as db:
        if count_rows(db) != notes["rows"]:
            raise BackupError("rows")
    return notes


def swap() -> None:
    """The restored database takes the place of the real one, in one transaction. The old one stays, as `kwart_replaced`."""
    drop(REPLACED)
    names = {"real": sql.Identifier(real()), "new": sql.Identifier(RESTORING), "old": sql.Identifier(REPLACED)}
    for left in range(40, -1, -1):   # Kwart connects again within seconds, so this can take more than one try
        try:
            with connect("postgres") as db:
                db.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN (%s, %s)", (real(), RESTORING))
                db.execute(sql.SQL("ALTER DATABASE {real} RENAME TO {old}").format(**names))
                db.execute(sql.SQL("ALTER DATABASE {new} RENAME TO {real}").format(**names))
            return
        except psycopg.errors.ObjectInUse:
            if not left:
                raise
            time.sleep(0.25)
