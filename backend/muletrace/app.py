"""HTTP API, and the web pages when the frontend has been built."""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import exports, ingest
from .service import Analysis, Library, change_settings, suggest
from .store import STATUSES, VERDICTS, Store

MAX_BYTES = 25 * 1024 * 1024
ROOT = Path(__file__).resolve().parents[2]
library = Library()
scoring = threading.Lock()  # one file is scored at a time, which keeps memory use predictable


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = Store()
    library.get("demo")
    yield


app = FastAPI(title="MuleTrace India", version="1.0.0", lifespan=lifespan, description="Finds linked accounts that may be moving fraud money. "
              "Results are potential risk for review, never proof of wrongdoing.")


@app.exception_handler(ingest.DataError)
async def data_error(_: Request, e: ingest.DataError):
    return JSONResponse({"detail": str(e)}, status_code=422)


def analysis(aid: str) -> Analysis:
    a = library.get(aid)
    if not a:
        raise HTTPException(404, "This analysis is no longer loaded. Please upload the file again.")
    return a


def workspace(x_workspace: Annotated[str | None, Header()] = None, ws: str | None = None) -> str:
    w = x_workspace or ws or ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", w):
        raise HTTPException(400, "Missing workspace id.")
    return w


def store(request: Request) -> Store:
    return request.app.state.store


A = Annotated[Analysis, Depends(analysis)]
W = Annotated[str, Depends(workspace)]
S = Annotated[Store, Depends(store)]


@app.get("/api/health")
def health(db: S):
    return dict(ok=True, storage=db.kind)


@app.post("/api/analyses")
def upload(files: Annotated[list[UploadFile], File()]):
    raw, size = {}, 0
    for f in files[:6]:
        body = f.file.read(MAX_BYTES + 1)
        size += len(body)
        if size > MAX_BYTES:
            raise HTTPException(413, "The files are larger than 25 MB in total.")
        raw[f.filename or "file.csv"] = body
    name = ", ".join(raw)[:80]
    with scoring:
        return library.put(Analysis(secrets.token_urlsafe(12), ingest.from_uploads(name, raw))).summary()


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
def settings(a: A, new: dict[str, float]):
    """Rescore the same data with different rules. The original analysis is left as it was."""
    with scoring:
        return library.put(Analysis(secrets.token_urlsafe(12), a.ds, change_settings(a.cfg, new))).summary()


class Feedback(BaseModel):
    account_id: str = Field(max_length=120)
    verdict: str | None = None


@app.get("/api/analyses/{aid}/feedback")
def get_feedback(a: A, w: W, db: S):
    rows = db.list_feedback(w, a.ds.name)
    return dict(verdicts={r["account_id"]: r["verdict"] for r in rows}, suggestions=suggest(a.cfg, rows))


@app.post("/api/analyses/{aid}/feedback")
def post_feedback(a: A, w: W, db: S, body: Feedback):
    if body.account_id not in a.scores:
        raise HTTPException(404, "Account not found.")
    if body.verdict is not None and body.verdict not in VERDICTS:
        raise HTTPException(422, "Verdict must be suspicious or ordinary.")
    db.set_feedback(w, a.ds.name, body.account_id, body.verdict, [s["key"] for s in a.scores[body.account_id]["signals"]])
    return get_feedback(a, w, db)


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
def new_case(body: NewCase, w: W, db: S):
    a = analysis(body.analysis_id)
    if body.txn_id and body.txn_id not in a.ix.by_id:
        raise HTTPException(404, "Payment not found.")
    snap = a.snapshot(body.ring_id, body.txn_id, body.hours)
    return db.add_case(w, body.title.strip() or (f"{body.ring_id}: {snap['ring']['size']} linked accounts" if snap["ring"] else f"Payment {body.txn_id}"), snap)


@app.get("/api/cases")
def cases(w: W, db: S):
    return db.list_cases(w)


def one_case(cid: str, w: W, db: S) -> dict:
    c = db.get_case(w, cid)
    if not c:
        raise HTTPException(404, "Case not found.")
    return c


C = Annotated[dict, Depends(one_case)]


@app.get("/api/cases/{cid}")
def get_case(c: C):
    return c


@app.patch("/api/cases/{cid}")
def edit_case(c: C, body: EditCase, w: W, db: S):
    if body.status is not None and body.status not in STATUSES:
        raise HTTPException(422, "Unknown status.")
    return db.edit_case(w, c["id"], body.status, body.notes)


@app.get("/api/cases/{cid}/export/{kind}")
def export(c: C, kind: str):
    table = dict(pdf=(exports.pdf, "application/pdf", "pdf"), csv=(exports.payments_csv, "text/csv; charset=utf-8", "csv"),
                 graph=(exports.graphml, "application/xml", "graphml"))
    if kind not in table:
        raise HTTPException(404, "Unknown export type.")
    make, mime, ext = table[kind]
    return Response(make(c), media_type=mime, headers={"Content-Disposition": f'attachment; filename="{c["id"]}.{ext}"'})


@app.get("/api/evaluation")
def evaluation():
    p = ROOT / "docs" / "evaluation.json"
    if not p.exists():
        raise HTTPException(404, "Run python -m muletrace.evaluate first.")
    return json.loads(p.read_text(encoding="utf-8"))


web = Path(os.environ.get("FRONTEND_DIR", ROOT / "frontend" / "out"))
if web.is_dir():
    app.mount("/", StaticFiles(directory=web, html=True), name="web")
