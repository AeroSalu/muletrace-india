"""Score every account with plain, explainable rules.

Each signal returns a strength between 0 and 1 plus the evidence behind it. The score ranks accounts for human review.
It is not a probability of fraud and never proves wrongdoing.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import asdict, dataclass

import pandas as pd

from .ingest import CASH, Dataset

MIN, HOUR, DAY = 60.0, 3600.0, 86400.0


@dataclass(frozen=True)
class Config:
    pass_ratio: float = 0.80        # share of received money that leaves again
    fast_minutes: float = 10        # "within 10 minutes" from the design
    medium_minutes: float = 60
    slow_minutes: float = 720
    patient_hours: float = 36       # weaker signal: half or more leaves within a day and a half
    patient_ratio: float = 0.50
    patient_strength: float = 0.45
    min_burst: float = 5_000        # ignore small everyday flows
    min_link: float = 3_000         # smaller payments never link two accounts
    split_full: int = 8             # 8+ new receivers or senders gives full strength
    split_min: int = 3
    loop_hours: float = 48
    alert_score: int = 45
    high_score: int = 80
    w_pass: int = 34
    w_shape: int = 20
    w_loop: int = 18
    w_device: int = 16
    w_history: int = 12
    w_network: int = 30
    suspect_score: int = 28         # enough evidence to count as a linked account

    def public(self) -> dict:
        return asdict(self)


def band(score: int) -> str:
    return "High" if score >= 80 else "Elevated" if score >= 60 else "Review" if score >= 30 else "Low"


def rupees(x: float) -> str:
    n = f"{int(round(x))}"
    if len(n) <= 3:
        return "₹" + n
    head, tail, parts = n[:-3], n[-3:], []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([p for p in [head] + parts + [tail] if p])


def duration(sec: float) -> str:
    if sec < 90:
        return f"{int(round(sec))} seconds"
    if sec < 90 * MIN:
        return f"{int(round(sec / MIN))} minutes"
    return f"{sec / HOUR:.1f} hours"


class Index:
    """Per-account view of the payments, in time order."""

    def __init__(self, ds: Dataset):
        t = ds.transactions
        self.ds = ds
        self.busy: dict[str, bool] = {}
        self.ts = (t.ts - pd.Timestamp("1970-01-01")).dt.total_seconds().tolist()
        self.src, self.dst, self.amt, self.id = t.src.tolist(), t.dst.tolist(), t.amount.tolist(), t.txn_id.tolist()
        self.channel = t.channel.tolist()
        self.by_id = {x: i for i, x in enumerate(self.id)}
        self.ins, self.outs = defaultdict(list), defaultdict(list)
        self.first: dict[tuple, int] = {}
        for i, (s, d) in enumerate(zip(self.src, self.dst)):
            self.outs[s].append(i)
            if d != CASH:
                self.ins[d].append(i)
            self.first.setdefault((s, d), i)
        self.t0, self.t1 = self.ts[0], self.ts[-1]
        # at the start of the data everyone looks "new", so novelty is ignored for a short warm-up period
        self.warm = self.t0 + min(5 * DAY, 0.15 * (self.t1 - self.t0))
        self.accounts = ds.accounts.account_id.tolist()
        self.device_of, self.on_device = defaultdict(list), defaultdict(list)
        for a, d in ds.devices.itertuples(index=False):
            self.device_of[a].append(d)
            self.on_device[d].append(a)

    def is_new(self, i: int) -> bool:
        """First ever payment between this pair, seen after the warm-up."""
        return self.first[(self.src[i], self.dst[i])] == i and self.ts[i] >= self.warm


def _window_best(times, vals, width):
    """Largest sum of vals inside any window of the given width: (sum, start index, end index)."""
    best, lo, run = (0.0, 0, 0), 0, 0.0
    for hi, v in enumerate(vals):
        run += v
        while times[hi] - times[lo] > width:
            run -= vals[lo]
            lo += 1
        if run > best[0]:
            best = (run, lo, hi)
    return best


def _forwarding(ix: Index, a: str):
    """Match each payment out to the most recent money in. Returns per-credit amounts forwarded within each time limit."""
    events = sorted([(ix.ts[i], 0, i) for i in ix.ins[a]] + [(ix.ts[i], 1, i) for i in ix.outs[a]])
    stack, moved = [], {i: [] for i in ix.ins[a]}
    for t, is_out, i in events:
        if not is_out:
            stack.append([i, ix.amt[i]])
            continue
        left = ix.amt[i]
        while left > 0.5 and stack:
            j, avail = stack[-1]
            use = min(avail, left)
            moved[j].append((t - ix.ts[j], use))
            left -= use
            if avail - use < 0.5:
                stack.pop()
            else:
                stack[-1][1] = avail - use
    return moved


def sig_pass(ix: Index, a: str, c: Config):
    ins = ix.ins[a]
    if not ins or not ix.outs[a]:
        return None
    moved, best = _forwarding(ix, a), None
    times = [ix.ts[i] for i in ins]
    for minutes, strength, need in ((c.fast_minutes, 1.0, c.pass_ratio), (c.medium_minutes, 0.85, c.pass_ratio), (c.slow_minutes, 0.6, c.pass_ratio),
                                    (c.patient_hours * 60, c.patient_strength, c.patient_ratio)):
        fwd = [sum(u for dt, u in moved[i] if dt <= minutes * MIN) for i in ins]
        lo, n = 0, len(ins)
        cum_in, cum_f = [0.0], [0.0]
        for i, f in zip(ins, fwd):
            cum_in.append(cum_in[-1] + ix.amt[i])
            cum_f.append(cum_f[-1] + f)
        for lo in range(n):
            if lo and times[lo] - times[lo - 1] < HOUR and ix.amt[ins[lo - 1]] > 0.1 * ix.amt[ins[lo]]:
                continue  # part of a burst that started earlier, so judge the whole burst
            hi = bisect_right(times, times[lo] + 6 * HOUR)
            got, out = cum_in[hi] - cum_in[lo], cum_f[hi] - cum_f[lo]
            if got < c.min_burst or out / got < need:
                continue
            key = (strength, got)
            if best is None or key > best[0]:
                delays = [(dt, u) for i in ins[lo:hi] for dt, u in moved[i] if dt <= minutes * MIN]
                typical = sum(d * u for d, u in delays) / max(1.0, sum(u for _, u in delays))
                best = (key, dict(received=got, forwarded=out, ratio=out / got, typical_seconds=typical, start=times[lo],
                                  end=times[hi - 1] + minutes * MIN, txns=[ix.id[i] for i in ins[lo:hi]][:12], limit_minutes=minutes))
        if best:
            break
    if not best:
        return None
    ev = best[1]
    text = f"Received {rupees(ev['received'])} and sent on {ev['ratio']:.0%} of it, typically within {duration(ev['typical_seconds'])}."
    return dict(key="pass_through", family="flow", label="Fast pass-through", strength=best[0][0], text=text, evidence=ev)


def sig_shape(ix: Index, a: str, c: Config):
    best = None
    for side, idx, word in (("split", ix.outs[a], "receivers"), ("collect", ix.ins[a], "senders")):
        rows = [i for i in idx if ix.is_new(i) and ix.dst[i] != CASH]
        if len(rows) < c.split_min:
            continue
        times = [ix.ts[i] for i in rows]
        width = 3 * HOUR if side == "split" else 8 * HOUR
        for lo in range(len(rows)):
            hi = bisect_right(times, times[lo] + width)
            n, total = hi - lo, sum(ix.amt[i] for i in rows[lo:hi])
            if n < c.split_min or total < c.min_burst:
                continue
            if best is None or n > best["count"]:
                best = dict(kind=side, count=n, total=total, seconds=times[hi - 1] - times[lo], start=times[lo], end=times[hi - 1],
                            word=word, txns=[ix.id[i] for i in rows[lo:hi]][:20])
    if not best:
        return None
    s = min(1.0, 0.45 + 0.55 * (best["count"] - c.split_min) / max(1, c.split_full - c.split_min))
    verb = "Split" if best["kind"] == "split" else "Collected"
    prep = "across" if best["kind"] == "split" else "from"
    text = f"{verb} {rupees(best['total'])} {prep} {best['count']} first-time {best['word']} within {duration(best['seconds'])}."
    return dict(key="shape", family="shape", label="Split or collect", strength=s, text=text, evidence=best)


def find_loops(ix: Index, c: Config, sources: set[str]) -> dict[str, dict]:
    """Money that returns to where it started within a few hops, moving forward in time."""
    found: dict[str, dict] = {}
    for a in sorted(sources):
        for i in ix.outs[a]:
            if ix.amt[i] < c.min_burst / 2 or ix.dst[i] == CASH:
                continue
            stack = [(i, [a, ix.dst[i]], [ix.id[i]])]
            while stack:
                j, path, ids = stack.pop()
                here = ix.dst[j]
                outs = ix.outs[here]
                k0 = bisect_left(outs, j)
                for k in outs[k0:k0 + 12]:
                    if ix.ts[k] - ix.ts[i] > c.loop_hours * HOUR:
                        break
                    if ix.ts[k] < ix.ts[j] or not 0.4 * ix.amt[j] <= ix.amt[k] <= 1.05 * ix.amt[j]:
                        continue
                    nxt = ix.dst[k]
                    if nxt == a and len(path) >= 3:
                        ev = dict(path=path + [a], txns=ids + [ix.id[k]], amount=ix.amt[i], returned=ix.amt[k],
                                  start=ix.ts[i], end=ix.ts[k])
                        for m in path:
                            found.setdefault(m, ev)
                        stack = []
                        break
                    if nxt != CASH and nxt not in path and len(path) < 6:
                        stack.append((k, path + [nxt], ids + [ix.id[k]]))
    return found


def established(ix: Index, a: str) -> bool:
    """A long-running, busy receiving account such as a shop, biller or supplier."""
    if a not in ix.busy:
        ins = ix.ins[a]
        days = {int(ix.ts[i] / DAY) for i in ins}
        ix.busy[a] = len(ins) >= 20 and len(days) >= 0.4 * max(1.0, (ix.t1 - ix.t0) / DAY)
    return ix.busy[a]


def sig_history(ix: Index, a: str, flow, opened):
    """Sudden activity after silence, a very new account, or a burst far above the account's own normal."""
    if not flow:
        return None
    ev = flow["evidence"]
    start = ev["start"]
    before = [i for i in ix.ins[a] + ix.outs[a] if ix.ts[i] < start]
    out = []
    if opened is not None and not pd.isna(opened):
        age = (start - (opened - pd.Timestamp("1970-01-01")).total_seconds()) / DAY
        if 0 <= age <= 90:
            out.append((0.7, f"Account was only {int(age)} days old."))
        elif not before and start > ix.warm and age > 180:
            out.append((1.0, "Old account with no activity in the data before this burst."))
    if before:
        gap = (start - max(ix.ts[i] for i in before)) / DAY
        credits = [i for i in ix.ins[a] if ix.ts[i] < start]
        if gap >= 14:
            out.append((0.9, f"No activity for {int(gap)} days before this burst."))
        elif credits:
            normal = _window_best([ix.ts[i] for i in credits], [ix.amt[i] for i in credits], DAY)[0]
            if ev.get("received", 0) > 3 * max(normal, 1):
                out.append((0.6, f"Burst was {ev['received'] / max(normal, 1):.0f} times its previous busiest day."))
    if not out:
        return None
    s, text = max(out)
    return dict(key="history", family="history", label="Change from own history", strength=s, text=text, evidence=dict(start=start))


def context(ix: Index, a: str, flow, shape) -> list[dict]:
    """Checks that point to ordinary behaviour. They lower the score and are always shown to the analyst."""
    anchor = flow or shape
    if not anchor:
        return []
    ev, notes = anchor["evidence"], []
    lo, hi = ev["start"], ev["end"]
    known = total = 0.0
    for i in ix.ins[a] + ix.outs[a]:
        if lo <= ix.ts[i] <= hi:
            other = ix.src[i] if ix.dst[i] == a else ix.dst[i]
            pair = (ix.src[i], ix.dst[i])
            total += ix.amt[i]
            if other != CASH and ix.ts[ix.first[pair]] < lo - DAY:
                known += ix.amt[i]
    if total and known / total >= 0.6:
        notes.append(dict(points=22, label="Known counterparties", text=f"{known / total:.0%} of this money moved between accounts that had paid each other before."))
    out = [i for i in ix.outs[a] if lo <= ix.ts[i] <= hi + HOUR]
    sent = sum(ix.amt[i] for i in out)
    if sent and sum(ix.amt[i] for i in out if ix.dst[i] != CASH and established(ix, ix.dst[i])) / sent >= 0.8:
        notes.append(dict(points=14, label="Paid an established business", text="Nearly all of the money went to a long-running business account."))
    span = max(1.0, (ix.t1 - ix.t0) / DAY)
    days = {int((ix.ts[i] - ix.t0) / DAY) for i in ix.ins[a] + ix.outs[a]}
    if len(days) >= 0.5 * span and span >= 10:
        notes.append(dict(points=14, label="Steady activity", text=f"Active on {len(days)} of {int(span) + 1} days, a regular pattern."))
    past = [i for i in ix.ins[a] if ix.ts[i] < lo - HOUR]
    got = ev.get("received", ev.get("total", 0))
    if past:
        normal = _window_best([ix.ts[i] for i in past], [ix.amt[i] for i in past], DAY)[0]
        if normal and got <= 1.5 * normal and total and known / total >= 0.25:
            notes.append(dict(points=10, label="Normal volume", text="The amount is in line with this account's own past activity."))
    return notes


def _active(r: dict, link: dict | None) -> tuple[float, float]:
    """The time span in which an account behaved suspiciously."""
    evs = [s["evidence"] for s in r["signals"] if "start" in s["evidence"] and "end" in s["evidence"]] + ([link["evidence"]] if link else [])
    if not evs:
        return (0.0, float("inf"))
    return min(e["start"] for e in evs) - HOUR, max(e["end"] for e in evs) + 12 * HOUR


def _n(k: int) -> str:
    return f"{k} account{'' if k == 1 else 's'}"


def _links(ix: Index, res, suspect, window, c: Config) -> dict[str, dict]:
    """Money received from, or passed on to, other accounts that already show warning signs."""
    got, sent = defaultdict(list), defaultdict(list)
    for a in suspect:
        lo, hi = window[a]
        for i in ix.outs[a]:
            if lo <= ix.ts[i] <= hi and ix.amt[i] >= c.min_link and ix.dst[i] in res:
                got[ix.dst[i]].append(i)
        for i in ix.ins[a]:
            if lo <= ix.ts[i] <= hi and ix.amt[i] >= c.min_link and ix.src[i] in res:
                sent[ix.src[i]].append(i)
    out = {}
    for a in set(got) | set(sent):
        rows_in, rows_out = got.get(a, []), sent.get(a, [])
        own = any(s["key"] in ("pass_through", "shape", "loop") for s in res[a]["signals"])
        if not rows_in and not own:
            continue  # someone who only paid a suspicious account is more likely a victim
        if established(ix, a):
            continue  # a busy shop or supplier paid by a suspicious account is an exit point, not a member
        share_in = share_out = 0.0
        senders = {ix.src[i] for i in rows_in}
        if rows_in:
            lo, hi = min(ix.ts[i] for i in rows_in) - DAY / 2, max(ix.ts[i] for i in rows_in) + DAY / 2
            share_in = sum(ix.amt[i] for i in rows_in) / sum(ix.amt[i] for i in ix.ins[a] if lo <= ix.ts[i] <= hi)
        if rows_out and own:
            lo, hi = min(ix.ts[i] for i in rows_out) - DAY / 2, max(ix.ts[i] for i in rows_out) + DAY / 2
            share_out = sum(ix.amt[i] for i in rows_out) / sum(ix.amt[i] for i in ix.outs[a] if lo <= ix.ts[i] <= hi)
        strength = min(1.0, 0.7 * share_in + 0.15 * min(3, max(0, len(senders) - 1)) + 0.4 * share_out)
        if strength < 0.15:
            continue
        others = sorted(senders | {ix.dst[i] for i in rows_out})
        bits = []
        if rows_in:
            bits.append(f"received {rupees(sum(ix.amt[i] for i in rows_in))} from {_n(len(senders))}")
        if rows_out and own:
            bits.append(f"sent {rupees(sum(ix.amt[i] for i in rows_out))} to {_n(len({ix.dst[i] for i in rows_out}))}")
        text = " and ".join(bits)
        rows = sorted(rows_in + rows_out)
        out[a] = dict(key="network", family="network", label="Linked to other alerts", strength=strength,
                      text=f"{text[0].upper()}{text[1:]} with warning signs.",
                      evidence=dict(accounts=others[:20], share_in=share_in, share_out=share_out, txns=[ix.id[i] for i in rows][:20], start=ix.ts[rows[0]], end=ix.ts[rows[-1]]))
    return out


def score_all(ds: Dataset, c: Config = Config()) -> tuple[Index, dict[str, dict]]:
    ix = Index(ds)
    opened = dict(zip(ds.accounts.account_id, ds.accounts.opened_on))
    res: dict[str, dict] = {}
    for a in ix.accounts:
        flow, shape = sig_pass(ix, a, c), sig_shape(ix, a, c)
        sigs = [s for s in (flow, shape, sig_history(ix, a, flow, opened.get(a))) if s]
        ctx = context(ix, a, flow, shape)
        res[a] = dict(account_id=a, signals=sigs, context=ctx)
    loops = find_loops(ix, c, {a for a, r in res.items() if any(s["key"] == "pass_through" for s in r["signals"])})
    for a, ev in loops.items():
        res[a]["signals"].append(dict(key="loop", family="loop", label="Money loop", strength=1.0, evidence=ev,
                                      text=f"{rupees(ev['returned'])} came back to where it started after {len(ev['path']) - 1} hops."))
    weights = dict(pass_through=c.w_pass, shape=c.w_shape, loop=c.w_loop, shared_device=c.w_device, history=c.w_history, network=c.w_network)

    def total(r):
        pts = sum(weights[s["key"]] * s["strength"] for s in r["signals"])
        return pts - sum(n["points"] for n in r["context"])

    base = {a: total(r) for a, r in res.items()}
    suspect = {a for a, v in base.items() if v >= c.suspect_score}
    for a, r in res.items():
        r["devices"] = ix.device_of.get(a, [])
        mates = sorted({m for d in r["devices"] for m in ix.on_device[d]} - {a})
        bad = [m for m in mates if m in suspect]
        if bad or len(mates) >= 3:
            s = min(1.0, 0.6 + 0.2 * len(bad)) if bad else 0.4
            who = f"{len(bad)} other account{'s' if len(bad) > 1 else ''} with warning signs" if bad else f"{len(mates)} other accounts"
            r["signals"].append(dict(key="shared_device", family="identifier", label="Shared device", strength=s, evidence=dict(accounts=mates[:20]),
                                     text=f"Uses the same device as {who}."))
    linked: dict[str, dict] = {}
    for _ in range(4):  # evidence spreads one hop per round, only along money that moved during the suspicious burst
        window = {a: _active(res[a], linked.get(a)) for a in suspect}
        linked = _links(ix, res, suspect, window, c)
        now = {a for a, r in res.items() if total(r) + (c.w_network * linked[a]["strength"] if a in linked else 0) >= c.suspect_score}
        if now == suspect:
            break
        suspect = now
    for a, sig in linked.items():
        res[a]["signals"].append(sig)
        if not any(s["key"] == "history" for s in res[a]["signals"]):
            late = sig_history(ix, a, sig, opened.get(a))
            if late:
                res[a]["signals"].append(late)
    for t in ds.reports.txn_id:  # the person who reported a loss is first of all a possible victim
        r = res.get(ix.src[ix.by_id[t]])
        if r and r["signals"] and not any(n["label"] == "Reported a loss" for n in r["context"]):
            r["context"].append(dict(points=30, label="Reported a loss", text="This account reported a fraud payment, so it is treated as a possible victim."))
    for a, r in res.items():
        r["window"] = _active(r, None)
        for s in r["signals"]:
            s["points"] = round(weights[s["key"]] * s["strength"], 1)
        raw = max(0.0, min(100.0, total(r)))
        fam = {s["family"] for s in r["signals"] if s["strength"] >= 0.4}
        limit = None
        if len(fam) < 2 and raw >= 30:
            raw, limit = min(raw, 29), "Held at Low: only one kind of evidence was found."
        elif len(fam) < 3 and raw >= 80:
            raw, limit = 79, "Held below High: fewer than three kinds of evidence were found."
        r["score"] = int(round(raw))
        r["band"], r["limit"], r["families"] = band(r["score"]), limit, sorted(fam)
        r["alert"] = r["score"] >= c.alert_score
        r["signals"].sort(key=lambda s: -s["points"])
    return ix, res
