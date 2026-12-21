"""The API. Only the web container can reach it, on the internal network."""

import ipaddress
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Literal

import segno
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session as Db

from . import credentials as cred
from . import sign_in
from .crypto import keys
from .db import open_db
from .models import User


@asynccontextmanager
async def _start(_: FastAPI):
    keys()   # refuses to start without valid keys
    yield


app = FastAPI(title="Kwart", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_start)


@app.exception_handler(RequestValidationError)
def _invalid(_: Request, __: RequestValidationError):
    """The default answer repeats what was sent, which can be a password."""
    return JSONResponse({"detail": "invalid"}, 422)


def database():
    with open_db() as db:
        yield db


def client_ip(x_client_ip: Annotated[str, Header()] = "") -> str | None:
    try:
        address = ipaddress.ip_address(x_client_ip)
    except ValueError:
        return None
    mapped = getattr(address, "ipv4_mapped", None)
    return str(mapped or address)


def bearer(authorization: Annotated[str, Header()] = "") -> str:
    scheme, _, token = authorization.partition(" ")
    return token if scheme == "Bearer" else ""


Database = Annotated[Db, Depends(database)]
ClientIp = Annotated[str | None, Depends(client_ip)]
Token = Annotated[str, Depends(bearer)]


def now() -> datetime:
    return datetime.now(UTC)


def signed_in(db: Database, token: Token) -> User:
    user = sign_in.session_user(db, token, "full", now())
    if user is None:
        raise HTTPException(401, "signed out")
    return user


SignedIn = Annotated[User, Depends(signed_in)]


def _no_account_yet(db: Database) -> None:
    if sign_in.active_user(db):
        raise HTTPException(404)


class Account(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=1000)


class NewAccount(Account):
    email: str = Field(max_length=254, pattern=r"^\s*[^@\s]+@[^@\s]+\s*$")


class Code(BaseModel):
    code: str = Field(max_length=40)


class Theme(BaseModel):
    theme: Literal["dark", "light"]


def _answer(db: Db, result: sign_in.Result) -> dict:
    db.commit()   # failures are counted too, so also when the answer is "no"
    if result.outcome != "ok":
        status = {"wrong": 401, "wait": 429, "expired": 410}[result.outcome]
        raise HTTPException(status, {"outcome": result.outcome, "wait": result.wait})
    return {"token": result.token, "recovery_codes": result.recovery_codes}


@app.get("/health")
def health(db: Database):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/setup")
def setup_needed(db: Database):
    return {"needed": sign_in.active_user(db) is None}


@app.post("/setup", dependencies=[Depends(_no_account_yet)])
def setup_account(body: NewAccount, db: Database):
    if not cred.password_length_ok(body.password):
        raise HTTPException(422, "invalid")
    return _answer(db, sign_in.start_setup(db, body.email, body.password, now()))


@app.get("/setup/authenticator", dependencies=[Depends(_no_account_yet)])
def setup_authenticator(db: Database, token: Token):
    user = sign_in.session_user(db, token, "setup", now())
    if user is None:
        raise HTTPException(410)
    code = segno.make(cred.totp_uri(user.totp_secret, user.email), error="m", micro=False)
    return {"secret": user.totp_secret, "qr": ["".join("1" if cell else "0" for cell in row) for row in code.matrix]}


@app.post("/setup/authenticator", dependencies=[Depends(_no_account_yet)])
def setup_confirm(body: Code, db: Database, token: Token, ip: ClientIp):
    code = "".join(body.code.split())
    return _answer(db, sign_in.finish_setup(db, token, code, ip, now()))


@app.post("/sign-in")
def sign_in_password(body: Account, db: Database, ip: ClientIp):
    return _answer(db, sign_in.check_password(db, body.email, body.password, ip, now()))


@app.post("/sign-in/code")
def sign_in_code(body: Code, db: Database, token: Token, ip: ClientIp):
    return _answer(db, sign_in.check_code(db, token, body.code, ip, now()))


@app.post("/sign-out", status_code=204)
def sign_out(db: Database, token: Token, ip: ClientIp):
    sign_in.sign_out(db, token, ip)
    db.commit()


@app.get("/me")
def me(user: SignedIn):
    return {"email": user.email, "theme": user.theme}


@app.put("/me/theme", status_code=204)
def my_theme(body: Theme, db: Database, _: SignedIn):
    sign_in.set_theme(db, body.theme)
    db.commit()
