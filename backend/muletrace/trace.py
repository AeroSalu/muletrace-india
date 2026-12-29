"""Follow one reported payment forward in time and estimate how much of it is still in each account.

Money is interchangeable, so once funds mix there is no single true answer. Three standard accounting rules are run side by side:
  pro rata   each payment out carries the same share of traced money as the balance
  first in   the oldest money leaves first
  last in    the newest money leaves first
The lowest and highest results form the range shown to the analyst; pro rata is the middle estimate.
"""
from __future__ import annotations

from collections import defaultdict

from .detect import HOUR, Index, established
from .ingest import CASH

EPS = 0.5


class _Lots:
    """Balance split into ordered lots of (amount, traced?)."""

    def __init__(self, opening: float, newest_first: bool):
        self.lots = [[opening, False]] if opening > EPS else []
        self.newest = newest_first

    def add(self, amount, traced):
        for amt, flag in ((amount - traced, False), (traced, True)):
            if amt > 0.005:
                self.lots.append([amt, flag])

    def take(self, amount) -> float:
        out = 0.0
        while amount > 0.005 and self.lots:
            lot = self.lots[-1 if self.newest else 0]
            use = min(lot[0], amount)
            out += use if lot[1] else 0.0
            amount -= use
            lot[0] -= use
            if lot[0] <= 0.005:
                self.lots.pop(-1 if self.newest else 0)
        return out

    def traced(self):
        return sum(a for a, f in self.lots if f)


class _Pool:
    def __init__(self, opening: float):
        self.bal, self.t = max(0.0, opening), 0.0

    def add(self, amount, traced):
        self.bal += amount
        self.t += traced

    def take(self, amount) -> float:
        share = min(1.0, amount / self.bal) if self.bal > 0.005 else 0.0
        out = min(self.t * share, amount)
        self.bal = max(0.0, self.bal - amount)
        self.t -= out
        return out

    def traced(self):
        return self.t


def balances_before(ix: Index, start: int) -> dict[str, float]:
    """Balance of every account just before a payment. Where opening balances are unknown, use the least that keeps it at or above zero."""
    known = {a: b for a, b in zip(ix.ds.accounts.account_id, ix.ds.accounts.opening_balance) if b == b and b is not None}
    run, low = defaultdict(float), defaultdict(float)
    at_start: dict[str, float] = {}
    for i in range(len(ix.ts)):
        if i == start:
            at_start = dict(run)
        s, d = ix.src[i], ix.dst[i]
        run[s] -= ix.amt[i]
        low[s] = min(low[s], run[s])
        if d != CASH:
            run[d] += ix.amt[i]
    return {a: max(0.0, max(known.get(a, 0.0), -low[a]) + at_start.get(a, 0.0)) for a in ix.accounts}


def trace(ix: Index, txn_id: str, scores: dict[str, dict], hours: float = 72, max_hops: int = 8, min_amount: float = 100,
          hold_score: int = 30) -> dict:
    def needs_review(a):
        r = scores.get(a, {})
        linked = any(s["key"] == "network" for s in r.get("signals", []))
        mostly = came[a] >= 3000 and came[a] >= 0.5 * all_in[a]  # most of what it received belongs to the reported payment
        return not established(ix, a) and (r.get("score", 0) >= hold_score or linked or mostly)

    came, all_in = defaultdict(float), defaultdict(float)

    if txn_id not in ix.by_id:
        raise KeyError(txn_id)
    start = ix.by_id[txn_id]
    t0, loss, victim = ix.ts[start], ix.amt[start], ix.src[start]
    opening = balances_before(ix, start)
    rules = ("mid", "fifo", "lifo")
    books = {r: {} for r in rules}
    cash = dict.fromkeys(rules, 0.0)
    hop = {ix.dst[start]: 1}
    arrived: dict[str, float] = {}

    def book(rule, a):
        if a not in books[rule]:
            books[rule][a] = _Pool(opening.get(a, 0.0)) if rule == "mid" else _Lots(opening.get(a, 0.0), rule == "lifo")
        return books[rule][a]

    def snapshot():
        out = {}
        for a in books["mid"]:
            v = [books[r][a].traced() for r in rules]
            if max(v) >= 1:
                out[a] = [round(min(v)), round(v[0]), round(max(v))]
        return out

    steps = []
    end = t0 + hours * HOUR
    touched = {ix.dst[start]}
    pending = defaultdict(float)  # untraced balance changes for accounts not yet touched
    for i in range(start, len(ix.ts)):
        if ix.ts[i] > end:
            break
        s, d, amt = ix.src[i], ix.dst[i], ix.amt[i]
        carried = dict.fromkeys(rules, 0.0)
        if i == start:
            carried = dict.fromkeys(rules, loss)
        elif s in touched:
            stop = hop[s] >= max_hops or (scores.get(s, {}).get("score", 0) < 15 and established(ix, s))
            for r in rules:
                got = book(r, s).take(amt)
                carried[r] = got
            if stop and max(carried.values()) > 0:  # money stays attributed to a likely genuine recipient
                for r in rules:
                    b = book(r, s)
                    if r == "mid":
                        b.t += carried[r]
                    else:
                        b.lots.append([carried[r], True])
                carried = dict.fromkeys(rules, 0.0)
        elif s not in touched:
            pending[s] -= amt
        if d == CASH:
            for r in rules:
                cash[r] += carried[r]
        elif max(carried.values()) >= 0.005 or d in touched:
            if d not in touched:
                touched.add(d)
                hop[d] = hop.get(s, 0) + 1
            for r in rules:
                if d not in books[r]:
                    opening[d] = max(0.0, opening.get(d, 0.0) + pending.pop(d, 0.0)) if r == rules[0] else opening[d]
                book(r, d).add(amt, carried[r])
            came[d] += carried["mid"]
            all_in[d] += amt
            if max(carried.values()) >= 1:
                arrived.setdefault(d, ix.ts[i])
        else:
            pending[d] += amt
        hi = max(carried.values())
        if hi >= min_amount or i == start:
            steps.append(dict(txn_id=ix.id[i], src=s, dst=d, amount=amt, ts=ix.ts[i], seconds=ix.ts[i] - t0, channel=ix.channel[i],
                              hop=hop.get(d, hop.get(s, 0) + 1), traced=[round(min(carried.values())), round(carried["mid"]), round(hi)],
                              holding=snapshot(), cash=round(cash["mid"])))
    left = snapshot()
    rows = []
    for a, (lo, mid, hi) in left.items():
        if hi < min_amount:
            continue
        sc = scores.get(a, {}).get("score", 0)
        rows.append(dict(account_id=a, low=lo, mid=mid, high=hi, hop=hop.get(a), score=sc, arrived=arrived.get(a),
                         action="review_hold" if needs_review(a) else "notify"))
    rows.sort(key=lambda r: (r["action"] != "review_hold", -r["mid"], r["account_id"]))
    for k, r in enumerate([r for r in rows if r["action"] == "review_hold"]):
        r["rank"] = k + 1
    totals = {r: sum(b.traced() for b in books[r].values()) + cash[r] for r in rules}
    hold = [r for r in rows if r["action"] == "review_hold"]
    recover = sum(r["mid"] for r in hold)
    return dict(txn_id=txn_id, victim=victim, amount=loss, start=t0, steps=steps, accounts=rows, cash=round(cash["mid"]),
                recoverable=recover, top3=sum(r["mid"] for r in hold[:3]), hops=max([s["hop"] for s in steps], default=1),
                layer1=next((r["mid"] for r in rows if r["account_id"] == ix.dst[start]), 0), hop_of=hop,
                balance_check={r: round(v - loss, 2) for r, v in totals.items()})
