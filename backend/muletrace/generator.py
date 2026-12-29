"""Synthetic, labelled payment data: mule rings plus honest accounts that look suspicious.

Everything is generated from a fixed seed, so results are reproducible. No real people or accounts are used.
Labels are written to a separate file and are read only by the evaluation code, never by the detector.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

START = datetime(2026, 11, 1)
DAYS = 45
CASH = "CASH-OUT"
BANKS = ["Bank A", "Bank B", "Bank C", "Bank D", "Bank E"]
RING_TYPES = ["split_collect", "pass_chain", "overlapping", "loop", "smurf", "slow_split", "small_slow"]


@dataclass
class World:
    rng: np.random.Generator
    accounts: list[dict] = field(default_factory=list)
    devices: list[tuple] = field(default_factory=list)
    txns: list[dict] = field(default_factory=list)
    labels: dict = field(default_factory=dict)
    scenarios: list[dict] = field(default_factory=list)
    reports: list[dict] = field(default_factory=list)
    used: set = field(default_factory=set)

    def account(self, kind="savings", age_days=None, balance=None, device=True) -> str:
        while True:
            acc = f"AC{self.rng.integers(100000, 999999)}"
            if acc not in self.used:
                break
        self.used.add(acc)
        age = int(age_days if age_days is not None else self.rng.integers(200, 3000))
        bal = float(balance if balance is not None else round(self.rng.lognormal(9.3, 0.8), -1))
        self.accounts.append(dict(account_id=acc, bank=str(self.rng.choice(BANKS)), account_type=kind,
                                  opened_on=(START - timedelta(days=age)).date().isoformat(), opening_balance=bal))
        if device:
            self.devices.append((acc, f"DV{self.rng.integers(100000, 999999)}"))
        self.labels[acc] = dict(is_mule=0, scenario="", role="")
        return acc

    def pay(self, src, dst, amount, ts, channel="UPI", scenario="") -> dict:
        t = dict(src=src, dst=dst, amount=float(max(1, round(amount))), ts=ts, channel=channel, scenario=scenario)
        self.txns.append(t)
        return t

    def when(self, day, lo=8, hi=22):
        return START + timedelta(days=int(day), hours=float(self.rng.uniform(lo, hi)))

    def mark(self, accs, scenario, mule):
        for a, role in accs.items():
            self.labels[a] = dict(is_mule=int(mule), scenario=scenario, role=role)


def _minutes(rng, lo, hi):
    return timedelta(minutes=float(rng.uniform(lo, hi)))


def _everyday(w: World, n_people: int):
    """Salaries, bills, shopping and friends: the ordinary background."""
    r = w.rng
    people = [w.account() for _ in range(n_people)]
    billers = [w.account("current", balance=2_000_000, device=False) for _ in range(12)]
    suppliers = [w.account("current", balance=800_000) for _ in range(10)]
    shops = [w.account("current", balance=60_000) for _ in range(max(12, n_people // 22))]
    employers = [w.account("current", balance=40_000_000, device=False) for _ in range(max(5, n_people // 110))]
    # families sharing one phone
    for k in range(0, n_people // 8, 2):
        w.devices = [(a, d) for a, d in w.devices if a != people[k + 1]]
        w.devices.append((people[k + 1], next(d for a, d in w.devices if a == people[k])))
    groups = np.array_split(np.array(people[: int(n_people * 0.75)]), len(employers))
    for emp, staff in zip(employers, groups):
        payday = int(r.integers(0, 5))
        for p in staff:
            pay = float(r.lognormal(10.4, 0.45))
            landlord = people[int(r.integers(0, n_people))]
            for m in range(0, DAYS, 30):
                t = w.when(m + payday, 9, 11)
                w.pay(emp, p, pay, t, "NEFT")
                if r.random() < 0.8:
                    w.pay(p, billers[int(r.integers(12))], pay * r.uniform(0.05, 0.2), t + _minutes(r, 60, 3000))
                if r.random() < 0.4 and landlord != p:  # rent straight after salary
                    w.pay(p, landlord, pay * r.uniform(0.25, 0.4), t + _minutes(r, 20, 1500), "IMPS")
    for p in people:
        fav = [shops[i] for i in r.integers(0, len(shops), 3)]
        friends = [people[i] for i in r.integers(0, n_people, 4)]
        for _ in range(int(r.poisson(12))):
            w.pay(p, fav[int(r.integers(3))], r.lognormal(5.6, 0.8), w.when(r.integers(DAYS)))
        for _ in range(int(r.poisson(3))):
            f = friends[int(r.integers(4))]
            if f != p:
                w.pay(p, f, r.lognormal(6.6, 1.0), w.when(r.integers(DAYS)))
        if r.random() < 0.3:
            w.pay(p, CASH, float(r.integers(2, 20)) * 500, w.when(r.integers(DAYS)), "ATM")
    for s in shops:
        sup = [suppliers[i] for i in r.integers(0, len(suppliers), 2)]
        for d in range(DAYS):
            w.pay(s, sup[d % 2], r.uniform(3000, 9000), w.when(d, 20, 22), "IMPS")
    w.scenarios += [dict(scenario=f"H-SHOP-{i + 1:02d}", kind="busy_shop", honest=1) for i in range(len(shops))]
    w.scenarios += [dict(scenario=f"H-PAYROLL-{i + 1:02d}", kind="payroll", honest=1) for i in range(len(employers))]
    for i, s in enumerate(shops):
        w.mark({s: "shop"}, f"H-SHOP-{i + 1:02d}", 0)
    for i, e in enumerate(employers):
        w.mark({e: "employer"}, f"H-PAYROLL-{i + 1:02d}", 0)
    return people, shops, suppliers


def _lookalikes(w: World, people, suppliers, n: int):
    """Honest behaviour that trips simple rules."""
    r = w.rng
    for i in range(n):
        # group trip or festival fund: many people pay in, the organiser pays a vendor soon after
        sid = f"H-GROUP-{i + 1:02d}"
        org, vendor = w.account(), suppliers[int(r.integers(len(suppliers)))]
        members = [people[j] for j in r.choice(len(people), int(r.integers(6, 14)), replace=False)]
        rounds = [8, 22, 38] if i % 3 else [int(r.integers(15, 40))]  # every third one is a first-time collection
        share = r.uniform(800, 4000)
        for d in rounds:
            t = w.when(d, 10, 14)
            total = 0.0
            for m in members:
                w.pay(m, org, share, t + _minutes(r, 0, 300), scenario=sid)
                total += share
            w.pay(org, vendor, total * r.uniform(0.85, 1.0), t + _minutes(r, 310, 600), "IMPS", scenario=sid)
        w.mark({org: "organiser"}, sid, 0)
        w.scenarios.append(dict(scenario=sid, kind="group_payment", honest=1))
        # new account with a real, one-off large transfer (loan or property payment passed to a builder)
        sid = f"H-BIGPAY-{i + 1:02d}"
        a = w.account(age_days=int(r.integers(5, 60)))
        amt = r.uniform(80_000, 400_000)
        t = w.when(r.integers(12, 42), 10, 16)
        w.pay(people[int(r.integers(len(people)))], a, amt, t, "IMPS", sid)
        w.pay(a, suppliers[int(r.integers(len(suppliers)))], amt * r.uniform(0.85, 0.98), t + _minutes(r, 8, 240), "IMPS", sid)
        w.mark({a: "buyer"}, sid, 0)
        w.scenarios.append(dict(scenario=sid, kind="one_off_large_payment", honest=1))


def _ring(w: World, kind: str, sid: str, people, suppliers, evasive=False):
    r = w.rng
    slow = kind in ("slow_split", "small_slow")
    gap = (lambda: _minutes(r, 90, 420)) if slow else (lambda: _minutes(r, 2, 14))
    keep = lambda: r.uniform(0.86, 0.98)
    if evasive:  # stress test: mules hold back a third of the money and wait most of a day at every step
        gap, keep = (lambda: _minutes(r, 360, 1300)), (lambda: r.uniform(0.55, 0.78))
    roles: dict[str, str] = {}

    def mule(role):
        style = r.random()
        if style < 0.4:  # rented account with an ordinary past
            pool = [p for p in people if not w.labels[p]["scenario"]]
            a = pool[int(r.integers(len(pool)))]
        else:  # newly opened, or old and dormant
            a = w.account(age_days=int(r.integers(8, 60)) if style < 0.75 else int(r.integers(400, 2500)),
                          balance=float(r.integers(100, 2500)))
        roles[a] = role
        w.labels[a] = dict(is_mule=1, scenario=sid, role=role)
        return a

    def split(src, dsts, total, t):
        parts = r.dirichlet(np.full(len(dsts), 6.0)) * total
        return [(d, w.pay(src, d, p, t + _minutes(r, 0, 5 if not slow else 90), "IMPS" if p > 50_000 else "UPI", sid))
                for d, p in zip(dsts, parts)]

    victim = people[int(r.integers(len(people)))]
    while w.labels[victim]["scenario"]:
        victim = people[int(r.integers(len(people)))]
    loss = float(r.uniform(60_000, 500_000)) if kind != "small_slow" else float(r.uniform(25_000, 60_000))
    next(a for a in w.accounts if a["account_id"] == victim)["opening_balance"] += loss
    t0 = w.when(r.integers(10, DAYS - 3), 9, 18)
    first, exit_ = None, None

    def merge_on(pays, dst):  # each receiver forwards most of what it got to dst
        out = []
        for d, p in pays:
            out.append(w.pay(d, dst, p["amount"] * keep(), p["ts"] + gap(), "UPI", sid))
        return out

    if kind in ("split_collect", "slow_split", "small_slow"):
        a, x = mule("layer 1"), mule("collector")
        mids = [mule("layer 2") for _ in range(int(r.integers(3, 7)))]
        first = w.pay(victim, a, loss, t0, "IMPS", sid)
        got = merge_on(split(a, mids, loss * keep(), t0 + gap()), x)
        exit_ = (x, sum(g["amount"] for g in got), max(g["ts"] for g in got))
    elif kind == "pass_chain":
        chain = [mule("layer 1")] + [mule(f"layer {k}") for k in range(2, int(r.integers(4, 7)))]
        first = w.pay(victim, chain[0], loss, t0, "IMPS", sid)
        amt, t = loss, t0
        for s, d in zip(chain, chain[1:]):
            amt, t = amt * keep(), t + gap()
            w.pay(s, d, amt, t, "IMPS", sid)
        exit_ = (chain[-1], amt, t)
    elif kind == "overlapping":
        a, b, c, d, e, x = (mule(x) for x in ("layer 1", "layer 2", "layer 2", "layer 3", "layer 3", "collector"))
        first = w.pay(victim, a, loss, t0, "IMPS", sid)
        l2 = split(a, [b, c], loss * keep(), t0 + gap())
        l3 = [(dst, p) for s, p in l2 for dst, p in split(s, [d, e], p["amount"] * keep(), p["ts"] + gap())]
        got = merge_on(l3, x)
        exit_ = (x, sum(g["amount"] for g in got), max(g["ts"] for g in got))
    elif kind == "loop":
        a, b, c = mule("layer 1"), mule("layer 2"), mule("layer 3")
        x = mule("collector")
        first = w.pay(victim, a, loss, t0, "IMPS", sid)
        amt, t = loss, t0
        for s, d in ((a, b), (b, c), (c, a), (a, x)):
            amt, t = amt * keep(), t + gap()
            w.pay(s, d, amt, t, "IMPS", sid)
        exit_ = (x, amt, t)
    else:  # smurf: many victims pay small sums into one collector, which moves the total on
        a, x = mule("layer 1"), mule("collector")
        t, total = t0, 0.0
        free = [p for p in people if not w.labels[p]["scenario"]]
        for v in r.choice(len(free), int(r.integers(9, 16)), replace=False):
            t += _minutes(r, 1, 15)
            amt = float(r.uniform(3000, 9900))
            next(q for q in w.accounts if q["account_id"] == free[v])["opening_balance"] += amt
            first = w.pay(free[v], a, amt, t, "UPI", sid)
            total += amt
        t += gap()
        w.pay(a, x, total * keep(), t, "IMPS", sid)
        exit_ = (x, total * 0.9, t)
    acc, amt, t = exit_
    if r.random() < 0.25:  # some rings leave through a real business, for example by buying goods
        t += gap()
        w.pay(acc, suppliers[int(r.integers(len(suppliers)))], amt * r.uniform(0.4, 0.9), t, "IMPS", sid)
        amt *= 0.1
    for _ in range(int(r.integers(1, 4))):
        t += gap()
        cash = min(amt * r.uniform(0.1, 0.35), 25_000)
        w.pay(acc, CASH, round(cash / 500) * 500 or 500, t, "ATM", sid)
    # some operators run several accounts from one phone; careful ones do not, and some IDs are missing
    ring = list(roles)
    if not slow and r.random() < 0.7:
        dev, share = f"DV{r.integers(100000, 999999)}", ring[: int(r.integers(2, len(ring) + 1))]
        w.devices = [(a, d) for a, d in w.devices if a not in share] + [(a, dev) for a in share]
    for a in ring:
        if r.random() < 0.15:
            w.devices = [(x, d) for x, d in w.devices if x != a]
    w.scenarios.append(dict(scenario=sid, kind=kind, honest=0))
    w.reports.append(dict(_txn=first, delay=float(r.uniform(15, 180))))


def generate(seed: int = 2027, n_people: int = 900, n_rings: int = 14, n_lookalikes: int = 9, evasive: bool = False) -> dict[str, pd.DataFrame]:
    w = World(np.random.default_rng(seed))
    people, _, suppliers = _everyday(w, n_people)
    _lookalikes(w, people, suppliers, n_lookalikes)
    for i in range(n_rings):
        kind = RING_TYPES[i % len(RING_TYPES)]
        _ring(w, kind, f"R-{i + 1:02d}", people, suppliers, evasive)
    order = sorted(w.txns, key=lambda t: t["ts"])
    for i, t in enumerate(order):
        t["txn_id"] = f"TX{i + 1:06d}"
    reports = [dict(txn_id=q["_txn"]["txn_id"], reported_at=(q["_txn"]["ts"] + timedelta(minutes=q["delay"])).isoformat(timespec="seconds"))
               for q in w.reports]
    tx = pd.DataFrame(order)
    tx["ts"] = [t.isoformat(timespec="seconds") for t in tx["ts"]]
    return dict(
        accounts=pd.DataFrame(w.accounts),
        devices=pd.DataFrame(w.devices, columns=["account_id", "device_id"]),
        transactions=tx[["txn_id", "src", "dst", "amount", "ts", "channel"]],
        reports=pd.DataFrame(reports),
        labels=pd.DataFrame([dict(account_id=a, **v) for a, v in w.labels.items()]),
        scenario_transactions=tx.loc[tx.scenario != "", ["txn_id", "scenario"]],
        scenarios=pd.DataFrame(w.scenarios),
    )


if __name__ == "__main__":
    import sys
    from pathlib import Path

    out = Path(sys.argv[1] if len(sys.argv) > 1 else "data/demo")
    out.mkdir(parents=True, exist_ok=True)
    for name, df in generate().items():
        df.to_csv(out / f"{name}.csv", index=False)
        print(f"{name}: {len(df)} rows")
