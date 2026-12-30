"""HTTP API, and the web pages when the frontend has been built."""
from __future__ import annotations

import json
import os
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import exports, guard, ingest
from .accounts import CAN, AccountError, Accounts
from .service import Analysis, Library, change_settings, suggest
from .store import DECIDED, STATUSES, VERDICTS, Store

MAX_BYTES = 25 * 1024 * 1024
COOKIE = "muletrace_session"
ROOT = Path(__file__).resolve().parents[2]
library = Library()
scoring = threading.Lock()  # one file is scored at a time, which keeps memory use predictable


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = Store()
    app.state.accounts = Accounts(app.state.store.engine)
    library.get("demo")
    yield


app = FastAPI(title="MuleTrace India", version="1.0.0", lifespan=lifespan, description="Finds linked accounts that may be moving fraud money. "
              "Results are potential risk for review, never proof of wrongdoing.")


@app.exception_handler(ingest.DataError)
async def data_error(_: Request, e: ingest.DataError):
    return JSONResponse({"detail": str(e)}, status_code=422)


@app.exception_handler(AccountError)
async def account_error(_: Request, e: AccountError):
    return JSONResponse({"detail": str(e)}, status_code=e.status)


def store(request: Request) -> Store:
    return request.app.state.store


def accounts(request: Request) -> Accounts:
    return request.app.state.accounts


S = Annotated[Store, Depends(store)]
P = Annotated[Accounts, Depends(accounts)]


def signed_in(request: Request, people: P) -> dict:
    who = people.who(request.cookies.get(COOKIE))
    if not who:
        raise HTTPException(401, "Please sign in.")
    return who


def member(who: Annotated[dict, Depends(signed_in)]) -> dict:
    if who["must_change"]:
        raise HTTPException(403, "Choose a new password first.")
    return who


def may(action: str):
    """A dependency that lets a request through only when the person's role allows this action."""
    roles = CAN[action]

    def check(who: Annotated[dict, Depends(member)]) -> dict:
        if who["role"] not in roles:
            raise HTTPException(403, f"Your role ({who['role']}) cannot do this. Ask {'a supervisor' if roles == ('supervisor',) else 'an analyst or a supervisor'}.")
        return who
    return Annotated[dict, Depends(check)]


Known = Annotated[dict, Depends(signed_in)]
Me = Annotated[dict, Depends(member)]
Writer, Exporter, Marker, Uploader = may("case.write"), may("case.export"), may("feedback"), may("data.upload")
RuleMaker, Manager, Auditor = may("rules.change"), may("team.manage"), may("activity.read")


def analysis(aid: str, me: Me) -> Analysis:
    """The demo data is open to everyone signed in. An uploaded file is visible only to the team that uploaded it."""
    a = library.get(aid)
    if not a or (aid != "demo" and a.team != me["team_id"]):
        raise HTTPException(404, "This analysis is no longer loaded. Please upload the file again.")
    return a


def keep(a: Analysis, me: dict) -> Analysis:
    a.team = me["team_id"]
    return library.put(a)


A = Annotated[Analysis, Depends(analysis)]


@app.get("/api/health")
def health(db: S):
    return dict(ok=True, storage=db.kind)


# ---- signing in ----
class SignIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)


class SignUp(SignIn):
    team: str = Field(max_length=200)
    name: str = Field(max_length=200)


class DemoRole(BaseModel):
    role: str = Field("supervisor", max_length=20)


class NewPassword(BaseModel):
    old: str = Field(max_length=128)
    new: str = Field(max_length=200)


def address(request: Request) -> str:
    h = request.headers
    return (h.get("cf-connecting-ip") or h.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else ""))[:64]


def room_for_new_team(request: Request, people: Accounts) -> None:
    people.limit.hit(f"new:{address(request)}", 20)
    people.limit.hit("new:everyone", 300)


def begin(request: Request, response: Response, people: Accounts, token: str, text: str | None) -> dict:
    """Every sign-in gets a new session, and the browser's previous one ends."""
    people.sign_out(request.cookies.get(COOKIE))
    who = people.who(token)
    # Scripts cannot read this cookie, and browsers do not send it with requests that other websites start.
    response.set_cookie(COOKIE, token, max_age=7 * 86400 if who["demo"] else 12 * 3600, httponly=True, samesite="strict", secure=guard.is_https(request), path="/")
    if text:
        people.log(who, text)
    return who


@app.get("/api/auth/me")
def me(who: Known):
    return who


@app.post("/api/auth/sign-in")
def sign_in(body: SignIn, request: Request, response: Response, people: P):
    return begin(request, response, people, people.sign_in(body.username, body.password, address(request)), "Signed in")


@app.post("/api/auth/sign-up", status_code=201)
def sign_up(body: SignUp, request: Request, response: Response, people: P):
    if os.environ.get("ALLOW_SIGNUP", "true").strip().lower() in ("false", "0", "no"):
        raise HTTPException(403, "New teams are switched off on this server.")
    room_for_new_team(request, people)
    return begin(request, response, people, people.sign_up(body.team, body.name, body.username, body.password), "Created the team")


@app.post("/api/auth/demo")
def demo(body: DemoRole, request: Request, response: Response, people: P):
    now = people.who(request.cookies.get(COOKIE))
    if not (now and now["demo"]):
        room_for_new_team(request, people)
    return begin(request, response, people, people.demo(body.role, now), None)


@app.post("/api/auth/sign-out")
def sign_out(request: Request, response: Response, people: P):
    token = request.cookies.get(COOKIE)
    who = people.who(token)
    people.sign_out(token)
    response.delete_cookie(COOKIE, path="/")
    if who and not who["demo"]:
        people.log(who, "Signed out")
    return dict(ok=True)


@app.post("/api/auth/password")
def password(body: NewPassword, request: Request, who: Known, people: P):
    people.change_password(who, request.cookies[COOKIE], body.old, body.new)
    people.log(who, "Changed their password")
    return people.who(request.cookies[COOKIE])


# ---- the team ----
class NewPerson(SignIn):
    name: str = Field(max_length=200)
    role: str = Field(max_length=20)


class EditPerson(BaseModel):
    role: str | None = Field(None, max_length=20)
    active: bool | None = None
    password: str | None = Field(None, max_length=200)


@app.get("/api/team")
def team(who: Manager, people: P):
    return people.people(who["team_id"])


@app.post("/api/team", status_code=201)
def add_person(body: NewPerson, who: Manager, people: P):
    people.add_person(who, body.name, body.username, body.role, body.password)
    return people.people(who["team_id"])


@app.patch("/api/team/{uid}")
def edit_person(uid: str, body: EditPerson, who: Manager, people: P):
    people.edit_person(who, uid, body.role, body.active, body.password)
    return people.people(who["team_id"])


@app.get("/api/activity")
def activity(who: Auditor, people: P):
    return people.activity(who["team_id"])


# ---- analyses ----
@app.post("/api/analyses")
def upload(files: Annotated[list[UploadFile], File()], who: Uploader, people: P):
    raw, size = {}, 0
    for f in files[:6]:
        body = f.file.read(MAX_BYTES + 1)
        size += len(body)
        if size > MAX_BYTES:
            raise HTTPException(413, "The files are larger than 25 MB in total.")
        raw[f.filename or "file.csv"] = body
    name = ", ".join(raw)[:80]
    with scoring:
        out = keep(Analysis(secrets.token_urlsafe(12), ingest.from_uploads(name, raw)), who).summary()
    people.log(who, f"Loaded {out['quality']['rows_used']:,} payments from {name}")
    return out


@app.get("/api/analyses/{aid}")
def summary(a: A):
    return a.summary()


@app.get("/api/analyses/{aid}/alerts")
def alerts(a: A):
    return a.alerts()


@app.get("/api/analyses/{aid}/cleared")
def cleared(a: A):
    return a.cleared()


@app.get("/api/analyses/{aid}/measured")
def measured(a: A):
    return dict(result=a.measured())


@app.get("/api/analyses/{aid}/rings/{ring_id}")
def ring(a: A, ring_id: str):
    r = a.ring(ring_id)
    if not r:
        raise HTTPException(404, "Ring not found.")
    return r


@app.get("/api/analyses/{aid}/accounts/{account_id}")
def account(a: A, account_id: str):
    r = a.account(account_id)
    if not r:
        raise HTTPException(404, "Account not found.")
    return r


@app.get("/api/analyses/{aid}/trace/{txn_id}")
def money_trace(a: A, txn_id: str, hours: Annotated[float, Query(ge=0.05, le=720)] = 72):
    try:
        return a.trace(txn_id, hours)
    except KeyError:
        raise HTTPException(404, "Payment not found.") from None


@app.get("/api/analyses/{aid}/trace/{txn_id}/timeline")
def money_timeline(a: A, txn_id: str):
    try:
        return a.timeline(txn_id)
    except KeyError:
        raise HTTPException(404, "Payment not found.") from None


@app.post("/api/analyses/{aid}/settings")
def settings(a: A, new: dict[str, float], who: RuleMaker, people: P):
    """Rescore the same data with different rules. The original analysis is left as it was."""
    with scoring:
        out = keep(Analysis(secrets.token_urlsafe(12), a.ds, change_settings(a.cfg, new)), who).summary()
    was = a.summary()["settings"]
    changed = [f"{k} {was[k]:g} to {v:g}" for k, v in out["settings"].items() if k in was and v != was[k]]
    people.log(who, f"Changed rules: {', '.join(changed)}" if changed else "Rescored with the same rules")
    return out


class Feedback(BaseModel):
    account_id: str = Field(max_length=120)
    verdict: str | None = None


@app.get("/api/analyses/{aid}/feedback")
def get_feedback(a: A, who: Me, db: S):
    rows = db.list_feedback(who["team_id"], a.ds.name)
    return dict(verdicts={r["account_id"]: r["verdict"] for r in rows}, suggestions=suggest(a.cfg, rows))


@app.post("/api/analyses/{aid}/feedback")
def post_feedback(a: A, who: Marker, db: S, people: P, body: Feedback):
    if body.account_id not in a.scores:
        raise HTTPException(404, "Account not found.")
    if body.verdict is not None and body.verdict not in VERDICTS:
        raise HTTPException(422, "Verdict must be suspicious or ordinary.")
    db.set_feedback(who["team_id"], a.ds.name, body.account_id, body.verdict, [s["key"] for s in a.scores[body.account_id]["signals"]])
    label = dict(suspicious="needs action", ordinary="looks ordinary").get(body.verdict)
    people.log(who, f"Marked {body.account_id}: {label}" if label else f"Cleared the mark on {body.account_id}")
    return get_feedback(a, who, db)


class NewCase(BaseModel):
    analysis_id: str
    ring_id: str | None = None
    txn_id: str | None = None
    hours: float = Field(72, ge=0.05, le=720)
    title: str = Field("", max_length=200)


class EditCase(BaseModel):
    status: str | None = None
    notes: str | None = Field(None, max_length=20_000)


@app.post("/api/cases", status_code=201)
def new_case(body: NewCase, who: Writer, db: S, people: P):
    a = analysis(body.analysis_id, who)
    if body.txn_id and body.txn_id not in a.ix.by_id:
        raise HTTPException(404, "Payment not found.")
    snap = a.snapshot(body.ring_id, body.txn_id, body.hours)
    c = db.add_case(who["team_id"], body.title.strip() or (f"{body.ring_id}: {snap['ring']['size']} linked accounts" if snap["ring"] else f"Payment {body.txn_id}"), snap)
    people.log(who, "Created the case", c["id"])
    return with_history(c, who, people)


@app.get("/api/cases")
def cases(who: Me, db: S):
    return db.list_cases(who["team_id"])


def with_history(c: dict, who: dict, people: Accounts) -> dict:
    return c | dict(history=people.activity(who["team_id"], c["id"]))


def one_case(cid: str, who: Me, db: S) -> dict:
    c = db.get_case(who["team_id"], cid)
    if not c:
        raise HTTPException(404, "Case not found.")
    return c


C = Annotated[dict, Depends(one_case)]


@app.get("/api/cases/{cid}")
def get_case(c: C, who: Me, people: P):
    return with_history(c, who, people)


@app.patch("/api/cases/{cid}")
def edit_case(c: C, body: EditCase, who: Writer, db: S, people: P):
    """Analysts prepare a case. Escalating it, closing it, or changing a decided case needs a supervisor."""
    if body.status is not None and body.status not in STATUSES:
        raise HTTPException(422, "Unknown status.")
    if (c["status"] in DECIDED or body.status in DECIDED) and "case.decide" not in who["can"]:
        raise HTTPException(403, "Only a supervisor can escalate or close a case, or change one that is already decided.")
    new = db.edit_case(who["team_id"], c["id"], body.status, body.notes)
    if body.status is not None and body.status != c["status"]:
        people.log(who, f"Changed the status from {c['status']} to {body.status}", c["id"])
    if body.notes is not None and body.notes != c["notes"]:
        people.log(who, "Edited the notes", c["id"])
    return with_history(new, who, people)


@app.get("/api/cases/{cid}/export/{kind}")
def export(c: C, kind: str, who: Exporter, people: P):
    table = dict(pdf=(exports.pdf, "application/pdf", "pdf"), csv=(exports.payments_csv, "text/csv; charset=utf-8", "csv"),
                 graph=(exports.graphml, "application/xml", "graphml"))
    if kind not in table:
        raise HTTPException(404, "Unknown export type.")
    make, mime, ext = table[kind]
    people.log(who, f"Exported the {dict(pdf='PDF report', csv='payments as CSV', graph='graph file')[kind]}", c["id"])
    return Response(make(c), media_type=mime, headers={"Content-Disposition": f'attachment; filename="{c["id"]}.{ext}"'})


@app.get("/api/evaluation")
def evaluation(_: Me):
    p = ROOT / "docs" / "evaluation.json"
    if not p.exists():
        raise HTTPException(404, "Run python -m muletrace.evaluate first.")
    return json.loads(p.read_text(encoding="utf-8"))


web = Path(os.environ.get("FRONTEND_DIR", ROOT / "frontend" / "out"))
guard.protect(app, web)
if web.is_dir():
    app.mount("/", StaticFiles(directory=web, html=True), name="web")
