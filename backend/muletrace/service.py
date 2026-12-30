"""One loaded dataset with its scores, rings and traces, shaped for the screens."""
from __future__ import annotations

import dataclasses
import threading
from collections import Counter, OrderedDict
from datetime import datetime, timezone

from . import generator, ingest
from .detect import Config, rupees, score_all
from .evaluate import account_metrics
from .ingest import CASH, DataError
from .rings import find_rings
from .trace import trace

LIMITS = dict(pass_ratio=(0.5, 0.99), fast_minutes=(1, 120), split_full=(4, 30), alert_score=(30, 80), w_pass=(0, 50), w_shape=(0, 40), w_loop=(0, 40),
              w_device=(0, 40), w_history=(0, 30), w_network=(0, 50))
CHECKPOINTS = (5 / 60, 0.25, 0.5, 1, 2, 4, 8, 24, 72)  # hours after the payment, for the money-over-time chart
WEIGHT_OF = dict(pass_through="w_pass", shape="w_shape", loop="w_loop", shared_device="w_device", history="w_history", network="w_network")


def iso(sec: float) -> str:
    return datetime.fromtimestamp(sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


class Analysis:
    def __init__(self, key: str, ds: ingest.Dataset, cfg: Config = Config()):
        self.key, self.ds, self.cfg = key, ds, cfg
        self.team: str | None = None  # the team that uploaded it, or None for the demo
        self.ix, self.scores = score_all(ds, cfg)
        self.rings = find_rings(self.ix, self.scores, cfg.alert_score)
        self.ring_of = {a: r["ring_id"] for r in self.rings for a in r["members"]}
        self.meta = {r.account_id: r for r in ds.accounts.itertuples(index=False)}

    # ---- views
    def summary(self) -> dict:
        bands = Counter(r["band"] for r in self.scores.values())
        return dict(id=self.key, name=self.ds.name, quality=self.ds.quality, bands={b: bands.get(b, 0) for b in ("Low", "Review", "Elevated", "High")},
                    alerts=sum(r["alert"] for r in self.scores.values()), settings=self.cfg.public(), defaults=Config().public(), limits=LIMITS,
                    rings=[self.ring_row(r) for r in self.rings], reports=self.reports())

    def reports(self) -> list[dict]:
        out = []
        for r in self.ds.reports.itertuples(index=False):
            i = self.ix.by_id[r.txn_id]
            out.append(dict(txn_id=r.txn_id, amount=self.ix.amt[i], victim=self.ix.src[i], first_account=self.ix.dst[i], paid_at=iso(self.ix.ts[i]),
                            reported_at=r.reported_at.strftime("%Y-%m-%dT%H:%M:%S"), ring_id=self.ring_of.get(self.ix.dst[i])))
        return sorted(out, key=lambda x: -x["amount"])

    def ring_row(self, r) -> dict:
        return {k: r[k] for k in ("ring_id", "size", "priority", "inflow", "cash_out", "business_out", "transfers", "start_txn", "reported", "links")} | dict(
            start=iso(r["start"]), end=iso(r["end"]))

    def alerts(self) -> list[dict]:
        rows = [dict(account_id=a, score=r["score"], band=r["band"], alert=r["alert"], ring_id=self.ring_of.get(a),
                     reasons=[s["label"] for s in r["signals"]][:3], checks=[n["label"] for n in r["context"]], top_reason=r["signals"][0]["text"])
                for a, r in self.scores.items() if r["score"] >= 30 and r["signals"]]
        return sorted(rows, key=lambda x: (-x["score"], x["account_id"]))

    def cleared(self) -> list[dict]:
        """Accounts that showed warning signs but were not alerted because their activity also looks ordinary."""
        rows = [dict(account_id=a, score=r["score"], band=r["band"], alert=False, ring_id=None, reasons=[s["label"] for s in r["signals"]][:3],
                     checks=[n["label"] for n in r["context"]], top_reason=r["signals"][0]["text"], why_clear=" ".join(n["text"] for n in r["context"]),
                     raised=round(sum(s["points"] for s in r["signals"])))
                for a, r in self.scores.items() if not r["alert"] and r["signals"] and r["context"]]
        return sorted((r for r in rows if r["raised"] >= 20), key=lambda r: (-r["raised"], r["account_id"]))[:60]

    def measured(self) -> dict | None:
        """Compare alerts with the labels in the loaded file. Labels are used here only, never for scoring."""
        if self.ds.labels is None:
            return None
        lab = self.ds.labels
        mules, honest = set(lab.account_id[lab.is_mule == 1]), set(lab.account_id[lab.is_mule == 0])
        flagged = {a for a, r in self.scores.items() if r["alert"]} & (mules | honest)
        return account_metrics(flagged, mules) | dict(mules=len(mules), honest=len(honest),
                                                      false_alert_rate=len(flagged & honest) / len(honest) if honest else 0.0)

    def ring(self, ring_id: str) -> dict | None:
        r = next((r for r in self.rings if r["ring_id"] == ring_id), None)
        if not r:
            return None
        txns = [self.txn(t) for t in r["txns"][:300]]
        ids = list(dict.fromkeys(r["members"] + [x for t in txns for x in (t["src"], t["dst"])]))
        return self.ring_row(r) | dict(members=r["members"], nodes=[self.node(a, set(r["members"])) for a in ids], transactions=txns)

    def node(self, a: str, members: set = frozenset()) -> dict:
        s = self.scores.get(a)
        return dict(id=a, score=s["score"] if s else None, band=s["band"] if s else None, member=a in members, cash=a == CASH)

    def txn(self, tid: str) -> dict:
        i = self.ix.by_id[tid]
        return dict(txn_id=tid, src=self.ix.src[i], dst=self.ix.dst[i], amount=self.ix.amt[i], ts=iso(self.ix.ts[i]), channel=self.ix.channel[i])

    def account(self, a: str) -> dict | None:
        r = self.scores.get(a)
        if not r:
            return None
        m, ix = self.meta[a], self.ix
        rows = sorted(set(ix.ins[a] + ix.outs[a]))
        focus = {t for s in r["signals"] for t in s["evidence"].get("txns", [])}
        near = [i for i in rows if ix.id[i] in focus]
        lo, hi = (min(near), max(near)) if near else (0, len(ix.ts))
        shown = [i for i in rows if lo - 1 <= i <= hi or ix.ts[lo if lo < len(ix.ts) else -1] <= ix.ts[i] <= ix.ts[min(hi, len(ix.ts) - 1)] + 86400][:60]
        opened = None if m.opened_on != m.opened_on or m.opened_on is None else m.opened_on.strftime("%Y-%m-%d")
        return dict(account_id=a, score=r["score"], band=r["band"], alert=r["alert"], limit=r["limit"], ring_id=self.ring_of.get(a),
                    bank=m.bank if isinstance(m.bank, str) else None, opened_on=opened, devices=r["devices"], received=sum(ix.amt[i] for i in ix.ins[a]),
                    sent=sum(ix.amt[i] for i in ix.outs[a]), payments=len(rows), signals=[self._sig(s) for s in r["signals"]], context=r["context"],
                    transactions=[self.txn(ix.id[i]) | dict(evidence=ix.id[i] in focus) for i in shown])

    @staticmethod
    def _sig(s) -> dict:
        return dict(key=s["key"], label=s["label"], text=s["text"], points=s["points"], txns=s["evidence"].get("txns", []), accounts=s["evidence"].get("accounts", []))

    def trace(self, tid: str, hours: float = 72) -> dict:
        loss = self.ix.amt[self.ix.by_id[tid]]
        t = trace(self.ix, tid, self.scores, hours, min_amount=max(100, 0.01 * loss))  # leave crumbs under 1% off the screen
        t["start"], t["hours"] = iso(t["start"]), float(f"{hours:.1f}")
        for s in t["steps"]:
            s["ts"] = iso(s["ts"])
        for r in t["accounts"]:
            r["arrived"] = iso(r["arrived"]) if r["arrived"] else None
            r["ring_id"] = self.ring_of.get(r["account_id"])
        ids = list(dict.fromkeys(x for s in t["steps"] for x in (s["src"], s["dst"])))
        t["nodes"] = [self.node(a) | dict(hop=0 if a == t["victim"] else t["hop_of"].get(a)) for a in ids]
        del t["hop_of"]
        return t

    def timeline(self, tid: str) -> dict:
        """Where the reported money is at each checkpoint: still in the first account, and in the top three on the review list at that moment."""
        loss = self.ix.amt[self.ix.by_id[tid]]
        points = []
        for h in CHECKPOINTS:
            t = trace(self.ix, tid, self.scores, h, min_amount=max(100, 0.01 * loss))
            points.append(dict(hours=h, first=t["layer1"], top3=t["top3"], recoverable=t["recoverable"], cash=t["cash"]))
        return dict(txn_id=tid, amount=loss, points=points)

    # ---- cases
    def snapshot(self, ring_id: str | None, txn_id: str | None, hours: float = 72) -> dict:
        ring = self.ring(ring_id) if ring_id else None
        tr = self.trace(txn_id, hours) if txn_id else None
        if not ring and not tr:
            raise DataError("Choose a ring or a reported payment first.")
        accs = list(ring["members"]) if ring else []
        accs += [r["account_id"] for r in (tr["accounts"] if tr else []) if r["account_id"] not in accs and r["action"] == "review_hold"]
        tx = {t["txn_id"]: t for t in (ring["transactions"] if ring else [])}
        for s in (tr["steps"] if tr else []):
            tx.setdefault(s["txn_id"], {k: s[k] for k in ("txn_id", "src", "dst", "amount", "ts", "channel")})
        people = [self.scores[a] for a in accs]
        info = [dict(account_id=r["account_id"], score=r["score"], band=r["band"], signals=[self._sig(s) for s in r["signals"]], context=r["context"]) for r in people]
        return dict(dataset=self.ds.name, ring={k: ring[k] for k in ("ring_id", "size", "priority", "inflow", "links")} if ring else None,
                    trace={k: tr[k] for k in ("txn_id", "victim", "amount", "start", "hours", "accounts", "cash", "recoverable", "top3")} if tr else None,
                    accounts=info, transactions=sorted(tx.values(), key=lambda t: t["ts"]), summary=self.narrative(ring, tr), settings=self.cfg.public())

    def narrative(self, ring, tr) -> str:
        """Plain sentences built only from computed facts."""
        out = []
        if ring:
            out.append(f"{ring['size']} linked accounts show potential mule-network behaviour (review priority {ring['priority']} of 100). "
                       f"About {rupees(ring['inflow'])} entered the group between {ring['start'].replace('T', ' ')} and {ring['end'].replace('T', ' ')}.")
            if ring["links"]:
                out.append("What links them: " + " ".join(x["text"] for x in ring["links"]))
            if ring["cash_out"]:
                out.append(f"{rupees(ring['cash_out'])} was withdrawn as cash.")
            if ring["business_out"]:
                out.append(f"{rupees(ring['business_out'])} was paid to established businesses, which are not treated as members.")
        if tr:
            out.append(f"Payment {tr['txn_id']} of {rupees(tr['amount'])} from {tr['victim']} was followed for {tr['hours']:g} hours. An estimated "
                       f"{rupees(tr['recoverable'])} is still in accounts that merit review, and {rupees(tr['cash'])} has left as cash.")
            top = [r for r in tr["accounts"] if r["action"] == "review_hold"][:3]
            if top:
                out.append("Review first: " + ", ".join(f"{r['account_id']} ({rupees(r['mid'])})" for r in top) + ".")
        out.append("These are indicators for human review, not proof of wrongdoing.")
        return " ".join(out)


def change_settings(cfg: Config, new: dict) -> Config:
    clean = {}
    for k, v in new.items():
        if k not in LIMITS:
            raise DataError(f"Unknown setting: {k}")
        lo, hi = LIMITS[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise DataError(f"{k} must be between {lo} and {hi}.")
        clean[k] = float(v) if k in ("pass_ratio", "fast_minutes") else int(v)
    cfg = dataclasses.replace(cfg, **clean)
    return dataclasses.replace(cfg, medium_minutes=max(60, cfg.fast_minutes), slow_minutes=max(720, cfg.fast_minutes))


def suggest(cfg: Config, rows: list[dict]) -> list[dict]:
    """Turn analyst feedback into proposed weight changes. Nothing changes until the analyst applies them."""
    seen: dict[str, Counter] = {}
    for r in rows:
        for k in r["signals"]:
            seen.setdefault(k, Counter())[r["verdict"]] += 1
    out = []
    for k, c in seen.items():
        n, field = sum(c.values()), WEIGHT_OF[k]
        now = getattr(cfg, field)
        if n >= 3 and c["ordinary"] / n >= 0.6:
            new = max(LIMITS[field][0], round(now * 0.75))
        elif n >= 3 and c["suspicious"] / n >= 0.9:
            new = min(LIMITS[field][1], round(now * 1.1))
        else:
            continue
        if new != now:
            out.append(dict(setting=field, signal=k, current=now, proposed=new, ordinary=c["ordinary"], suspicious=c["suspicious"]))
    return out


class Library:
    """Loaded datasets, newest kept in memory. The demo is rebuilt from its seed whenever it is needed.

    Both the number of datasets and their total payments are limited, so a small server does not run out of memory.
    """

    def __init__(self, keep: int = 12, max_payments: int = 300_000):
        self.items: OrderedDict[str, Analysis] = OrderedDict()
        self.keep, self.max_payments, self.lock = keep, max_payments, threading.RLock()

    def _full(self) -> bool:
        return len(self.items) > self.keep or sum(len(a.ix.id) for k, a in self.items.items() if k != "demo") > self.max_payments

    def put(self, a: Analysis) -> Analysis:
        with self.lock:
            self.items[a.key] = a
            self.items.move_to_end(a.key)
            while self._full():
                oldest = next((k for k in self.items if k not in ("demo", a.key)), None)
                if oldest is None:
                    break
                self.items.pop(oldest)
        return a

    def get(self, key: str) -> Analysis | None:
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return self.items[key]
            if key == "demo":
                return self.put(Analysis("demo", ingest.build("Demo data (synthetic)", **generator.generate())))
        return None
