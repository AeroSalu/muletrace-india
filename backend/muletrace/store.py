"""Case storage. Uses DATABASE_URL (PostgreSQL, for example Neon) when set, otherwise a local SQLite file."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, MetaData, String, Table, Text, create_engine, delete, insert, select, update

meta = MetaData()
cases = Table("cases", meta, Column("id", String(40), primary_key=True), Column("workspace", String(64), index=True, nullable=False),
              Column("title", String(200), nullable=False), Column("status", String(30), nullable=False), Column("notes", Text, nullable=False),
              Column("snapshot", Text, nullable=False), Column("created_at", DateTime, nullable=False), Column("updated_at", DateTime, nullable=False))
feedback = Table("feedback", meta, Column("id", String(40), primary_key=True), Column("workspace", String(64), index=True, nullable=False),
                 Column("dataset", String(64), nullable=False), Column("account_id", String(120), nullable=False), Column("verdict", String(20), nullable=False),
                 Column("signals", Text, nullable=False), Column("created_at", DateTime, nullable=False))
STATUSES = ("Open", "Under review", "Escalated to bank", "Closed: looks ordinary")
DECIDED = STATUSES[2:]  # only a supervisor may set these, or change a case that has one
VERDICTS = ("suspicious", "ordinary")


def _url() -> str:
    u = os.environ.get("DATABASE_URL", "").strip() or "sqlite:///./muletrace.db"
    for old in ("postgres://", "postgresql://"):
        if u.startswith(old):
            return "postgresql+psycopg://" + u[len(old):]
    return u


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


class Store:
    def __init__(self, url: str | None = None):
        self.engine = create_engine(url or _url(), pool_pre_ping=True)
        meta.create_all(self.engine)

    @property
    def kind(self) -> str:
        return "PostgreSQL" if self.engine.dialect.name == "postgresql" else "SQLite"

    @staticmethod
    def _case(r, full=True) -> dict:
        d = dict(id=r.id, title=r.title, status=r.status, notes=r.notes, created_at=r.created_at.isoformat() + "Z", updated_at=r.updated_at.isoformat() + "Z")
        snap = json.loads(r.snapshot)
        return d | (dict(snapshot=snap) if full else dict(accounts=len(snap["accounts"]), recoverable=(snap.get("trace") or {}).get("recoverable")))

    def add_case(self, workspace, title, snapshot, notes="") -> dict:
        now, cid = _now(), "CASE-" + uuid.uuid4().hex[:8].upper()
        with self.engine.begin() as c:
            c.execute(insert(cases).values(id=cid, workspace=workspace, title=title[:200], status="Open", notes=notes, snapshot=json.dumps(snapshot),
                                           created_at=now, updated_at=now))
        return self.get_case(workspace, cid)

    def list_cases(self, workspace) -> list[dict]:
        with self.engine.connect() as c:
            return [self._case(r, False) for r in c.execute(select(cases).where(cases.c.workspace == workspace).order_by(cases.c.created_at.desc()).limit(200))]

    def get_case(self, workspace, cid) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(cases).where(cases.c.id == cid, cases.c.workspace == workspace)).first()
        return self._case(r) if r else None

    def edit_case(self, workspace, cid, status=None, notes=None) -> dict | None:
        new = {k: v for k, v in dict(status=status, notes=notes).items() if v is not None}
        with self.engine.begin() as c:
            c.execute(update(cases).where(cases.c.id == cid, cases.c.workspace == workspace).values(**new, updated_at=_now()))
        return self.get_case(workspace, cid)

    def set_feedback(self, workspace, dataset, account_id, verdict, signals) -> None:
        with self.engine.begin() as c:
            c.execute(delete(feedback).where(feedback.c.workspace == workspace, feedback.c.dataset == dataset, feedback.c.account_id == account_id))
            if verdict:
                c.execute(insert(feedback).values(id=uuid.uuid4().hex, workspace=workspace, dataset=dataset, account_id=account_id, verdict=verdict,
                                                  signals=json.dumps(signals), created_at=_now()))

    def list_feedback(self, workspace, dataset) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(feedback).where(feedback.c.workspace == workspace, feedback.c.dataset == dataset)).all()
        return [dict(account_id=r.account_id, verdict=r.verdict, signals=json.loads(r.signals)) for r in rows]
