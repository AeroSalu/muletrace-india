"""Group linked suspicious accounts into rings and describe what links them."""
from __future__ import annotations

from collections import defaultdict

import networkx as nx

from .detect import DAY, HOUR, Index, duration, established, rupees
from .ingest import CASH


def find_rings(ix: Index, scores: dict[str, dict], alert: int, member_score: int = 30) -> list[dict]:
    def belongs(r):
        linked = any(s["key"] == "network" and s["strength"] >= 0.5 for s in r["signals"])
        return r["score"] >= member_score or linked

    nodes = {a for a, r in scores.items() if belongs(r) and not established(ix, a)}
    active = {a: scores[a]["window"] for a in nodes}
    link = {a: next((s["evidence"] for s in scores[a]["signals"] if s["key"] == "network"), {}) for a in nodes}
    sent = {a: sum(ix.amt[i] for i in ix.outs[a] if active[a][0] <= ix.ts[i] <= active[a][1]) for a in nodes}
    g = nx.Graph()
    links = defaultdict(list)
    for i, (s, d) in enumerate(zip(ix.src, ix.dst)):
        if s in nodes and d in nodes and ix.amt[i] >= 1000 and all(active[a][0] <= ix.ts[i] <= active[a][1] for a in (s, d)):
            links[tuple(sorted((s, d)))].append(i)
    for pair, idx in links.items():
        # a payment links two accounts only if it is a large part of what one of them moved; small everyday payments do not count
        if any(ix.amt[i] >= 3000 and (link[ix.dst[i]].get("share_in", 0) >= 0.5 or ix.amt[i] >= 0.1 * max(1, sent[ix.src[i]])
                                      and link[ix.src[i]].get("share_out", 0) >= 0.5) for i in idx):
            g.add_edge(*pair)
    for dev, accs in ix.on_device.items():
        on = [a for a in accs if a in nodes]
        for x, y in zip(on, on[1:]):
            g.add_edge(x, y)
    rings = []
    for comp in nx.connected_components(g):
        collects = any(s["key"] == "shape" and s["evidence"]["count"] >= 8 for a in comp for s in scores[a]["signals"])
        if len(comp) < (2 if collects else 3) or not any(scores[a]["score"] >= alert for a in comp):
            continue
        rings.append(describe(ix, scores, comp))
    rings.sort(key=lambda r: (-r["priority"], -r["inflow"]))
    for k, r in enumerate(rings):
        r["ring_id"] = f"RING-{k + 1:02d}"
    return rings


def describe(ix: Index, scores, comp) -> dict:
    members = set(comp)
    flows = [f["evidence"] for a in members for f in scores[a]["signals"] if f["key"] in ("pass_through", "shape")]
    lo = min((e["start"] for e in flows), default=ix.t0) - DAY
    hi = max((e["end"] for e in flows), default=ix.t1) + DAY
    inside, entry, cash, business = [], [], [], []
    for a in members:
        for i in ix.outs[a]:
            if lo <= ix.ts[i] <= hi:
                (inside if ix.dst[i] in members else cash if ix.dst[i] == CASH else business if ix.amt[i] >= 3000 and established(ix, ix.dst[i]) else []).append(i)
        for i in ix.ins[a]:
            if lo <= ix.ts[i] <= hi and ix.src[i] not in members and ix.amt[i] >= 2000:
                entry.append(i)
    inside, cash = sorted(set(inside)), sorted(set(cash))
    reports = set(ix.ds.reports.txn_id)
    reported = [i for i in entry if ix.id[i] in reports]
    start = max(reported or entry or inside, key=lambda i: ix.amt[i], default=None)
    into, outof = defaultdict(set), defaultdict(set)
    for i in inside:
        into[ix.dst[i]].add(ix.src[i])
        outof[ix.src[i]].add(ix.dst[i])
    links = []
    hub = max(outof, key=lambda a: len(outof[a]), default=None)
    if hub and len(outof[hub]) >= 2:
        links.append(dict(label="Shared source", text=f"{len(outof[hub])} accounts were funded by {hub}.", accounts=[hub]))
    sink = max(into, key=lambda a: len(into[a]), default=None)
    if sink and len(into[sink]) >= 2:
        links.append(dict(label="Shared destination", text=f"{len(into[sink])} accounts sent money on to {sink}.", accounts=[sink]))
    devs = defaultdict(list)
    for a in members:
        for d in ix.device_of.get(a, []):
            devs[d].append(a)
    for d, accs in sorted(devs.items()):
        if len(accs) > 1:
            links.append(dict(label="Shared device", text=f"{len(accs)} accounts used device {d}.", accounts=sorted(accs)))
    if any(s["key"] == "loop" for a in members for s in scores[a]["signals"]):
        links.append(dict(label="Money loop", text="Part of the money returned to an earlier account.", accounts=[]))
    core = [i for i in inside if ix.amt[i] >= 1000]
    if len(core) >= 3:
        span = ix.ts[core[-1]] - ix.ts[core[0]]
        if span <= 12 * HOUR:
            links.append(dict(label="Close timing", text=f"{len(core)} linked transfers happened within {duration(span)}.", accounts=[]))
    top = sorted((scores[a]["score"] for a in members), reverse=True)[:3]
    return dict(members=sorted(members, key=lambda a: -scores[a]["score"]), size=len(members), priority=int(round(sum(top) / len(top))),
                inflow=sum(ix.amt[i] for i in entry), cash_out=sum(ix.amt[i] for i in cash), business_out=sum(ix.amt[i] for i in business), transfers=len(inside) + len(cash),
                start_txn=ix.id[start] if start is not None else None, reported=bool(reported), links=links,
                start=ix.ts[inside[0]] if inside else lo, end=ix.ts[inside[-1]] if inside else hi,
                txns=[ix.id[i] for i in sorted(set(inside + cash + entry + business))])


def headline(ring: dict) -> str:
    return f"{ring['size']} linked accounts moved {rupees(ring['inflow'])}"
