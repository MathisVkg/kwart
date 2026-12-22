"""The API. Only the web container can reach it, on the internal network."""

import ipaddress
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from typing import Annotated, Literal
from urllib.parse import unquote

import segno
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session as Db

from . import credentials as cred
from . import documents, entries, files, overview, sign_in, vat
from .backup import status as backups
from .crypto import keys
from .db import open_db
from .extraction.readers import MAX_BYTES
from .models import VAT_HINTS, User


@asynccontextmanager
async def _start(_: FastAPI):
    keys()   # refuses to start without valid keys
    yield


app = FastAPI(title="Kwart", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_start)


@app.exception_handler(RequestValidationError)
def _invalid(_: Request, __: RequestValidationError):
    """The default answer repeats what was sent, which can be a password."""
    return JSONResponse({"detail": "invalid"}, 422)


@app.exception_handler(entries.Problem)
def _problem(_: Request, problem: entries.Problem):
    return JSONResponse({"problem": problem.key, **problem.more}, problem.status)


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
def me(user: SignedIn, db: Database):
    return {"email": user.email, "theme": user.theme, "start_date": user.start_date, "backup_warnings": backups.warnings(db, now())}


@app.put("/me/theme", status_code=204)
def my_theme(body: Theme, db: Database, _: SignedIn):
    sign_in.set_theme(db, body.theme)
    db.commit()


class StartDate(BaseModel):
    start_date: date | None = Field(ge=entries.FIRST, le=entries.LAST)


@app.put("/me/start-date", status_code=204)
def my_start_date(body: StartDate, db: Database, _: SignedIn, ip: ClientIp):
    overview.set_start_date(db, body.start_date, ip)


# --- Documents (spec 3) ------------------------------------------------------

class CompanySettings(BaseModel):
    name: str = Field(max_length=200)
    vat_number: str = Field(max_length=40)


@app.get("/company")
def company(db: Database, _: SignedIn):
    return documents.company(db)


@app.put("/company", status_code=204)
def set_company(body: CompanySettings, db: Database, _: SignedIn, ip: ClientIp):
    documents.set_company(db, body.name, body.vat_number, ip)
    db.commit()


@app.get("/drafts")
def drafts(db: Database, _: SignedIn):
    return documents.waiting_list(db, now())


@app.post("/drafts", status_code=201)
async def upload(request: Request, db: Database, _: SignedIn, x_file_name: Annotated[str, Header(max_length=2000)] = ""):
    """The body is the file itself. It goes straight to the memory-only folder, and never past 20 MB."""
    if await run_in_threadpool(documents.company, db) is None:
        raise entries.Problem("company", 409)
    await run_in_threadpool(db.rollback)   # no open transaction while the file arrives
    ref, size = files.new_ref(), 0
    try:
        with files.path(ref).open("xb") as file:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise entries.Problem("size", 413)
                file.write(chunk)
        if not size:
            raise entries.Problem("type")
    except OSError:
        files.erase(ref)
        raise entries.Problem("full", 409) from None
    except BaseException:
        files.erase(ref)
        raise
    return {"id": await run_in_threadpool(documents.receive, db, ref, unquote(x_file_name), now())}


@app.get("/drafts/{number}")
def draft(number: int, db: Database, _: SignedIn):
    return documents.review(db, number, now())


@app.get("/drafts/{number}/pages/{page}")
def draft_page(number: int, page: int, db: Database, _: SignedIn, large: bool = False):
    image = documents.page_image(db, number, page, now(), large)
    if not image:
        raise HTTPException(404)
    return Response(image, media_type="image/jpeg")


@app.post("/drafts/{number}/save", status_code=201)
def save_draft(number: int, body: entries.NewEntry, db: Database, _: SignedIn, ip: ClientIp):
    return {"id": documents.save(db, number, body, ip, now())}


@app.delete("/drafts/{number}", status_code=204)
def discard_draft(number: int, db: Database, _: SignedIn, ip: ClientIp):
    documents.discard(db, number, ip, now())


class Drafts(BaseModel):
    ids: list[int] = Field(max_length=100)


@app.post("/drafts/discard", status_code=204)
def discard_drafts(body: Drafts, db: Database, _: SignedIn, ip: ClientIp):
    documents.discard_all(db, body.ids, ip, now())


# --- Entries (spec 4 and 5) ----------------------------------------------------

class Paid(BaseModel):
    paid_date: date | None = Field(ge=entries.FIRST, le=entries.LAST)


class Restoring(BaseModel):
    duplicate_ok: bool = False


@app.post("/entries/find")
def find_entries(body: entries.Wanted, db: Database, _: SignedIn):
    return entries.find(db, body, now())


@app.get("/entries/deleted")
def deleted_entries(db: Database, _: SignedIn):
    return entries.deleted(db, now())


@app.get("/entries/choices")
def choices(db: Database, _: SignedIn):
    """What the form offers."""
    return {"contacts": entries.contacts(db), "categories": entries.categories(db)}


@app.post("/entries", status_code=201)
def new_entry(body: entries.NewEntry, db: Database, _: SignedIn, ip: ClientIp):
    return {"id": entries.create(db, body, ip, now())}


@app.get("/entries/{number}")
def entry(number: int, db: Database, _: SignedIn):
    return entries.show(db, number, now())


@app.put("/entries/{number}", status_code=204)
def change_entry(number: int, body: entries.NewEntry, db: Database, _: SignedIn, ip: ClientIp):
    entries.change(db, number, body, ip, now())


@app.put("/entries/{number}/paid", status_code=204)
def mark_paid(number: int, body: Paid, db: Database, _: SignedIn, ip: ClientIp):
    entries.set_paid(db, number, body.paid_date, ip, now())


@app.delete("/entries/{number}", status_code=204)
def delete_entry(number: int, db: Database, _: SignedIn, ip: ClientIp):
    entries.remove(db, number, ip, now())


@app.post("/entries/{number}/restore", status_code=204)
def restore_entry(number: int, body: Restoring, db: Database, _: SignedIn, ip: ClientIp):
    entries.restore(db, number, body.duplicate_ok, ip, now())


# --- Overview (spec 5.2) --------------------------------------------------------

QuarterKey = Annotated[str, Field(pattern="^20[0-9]{2}-Q[1-4]$")]


class DoneQuarter(BaseModel):
    quarter: QuarterKey


@app.get("/overview")
def the_overview(db: Database, _: SignedIn, quarter: QuarterKey | None = None):
    return overview.overview(db, quarter, now())


@app.post("/overview/vat-return", status_code=204)
def vat_return_done(body: DoneQuarter, db: Database, _: SignedIn, ip: ClientIp):
    overview.vat_return_done(db, body.quarter, ip, now())


class LooksRight(BaseModel):
    entry: int = Field(strict=True, ge=1)
    hint: Literal[VAT_HINTS]


@app.get("/vat")
def vat_page(db: Database, _: SignedIn, quarter: QuarterKey | None = None):
    return vat.vat_page(db, quarter, now())


@app.post("/vat/looks-right", status_code=204)
def looks_right(body: LooksRight, db: Database, _: SignedIn, ip: ClientIp):
    vat.looks_right(db, body.entry, body.hint, ip, now())


@app.get("/quality")
def quality(db: Database, _: SignedIn):
    return documents.quality(db)


# --- Settings: categories and backups ------------------------------------------

class CategorySettings(BaseModel):
    deductible: int = Field(strict=True, ge=0, le=10000)


@app.get("/categories")
def categories(db: Database, _: SignedIn):
    return entries.categories(db)


@app.put("/categories/{key}", status_code=204)
def set_category(key: str, body: CategorySettings, db: Database, _: SignedIn, ip: ClientIp):
    entries.set_category(db, key, body.deductible, ip)


@app.get("/backups")
def backup_overview(db: Database, _: SignedIn):
    return backups.overview(db, now())


@app.post("/backups", status_code=202)
def back_up_now(db: Database, _: SignedIn, ip: ClientIp):
    backups.ask(db, ip, now())
