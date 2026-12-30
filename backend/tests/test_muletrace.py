import io
import os
import tempfile

import pandas as pd
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "t.db").replace("\\", "/")

from muletrace import generator, ingest  # noqa: E402
from muletrace.app import app  # noqa: E402
from muletrace.detect import Config, band, rupees, score_all  # noqa: E402
from muletrace.rings import find_rings  # noqa: E402
from muletrace.service import Analysis, Library  # noqa: E402
from muletrace.trace import trace  # noqa: E402

H = {"X-Requested-With": "MuleTrace"}  # the screens send this with every request


def frame(rows):
    return pd.DataFrame([dict(txn_id=f"T{i}", src=s, dst=d, amount=a, ts=f"2026-12-10T10:{m:02d}:00") for i, (s, d, a, m) in enumerate(rows)])


@pytest.fixture(scope="module")
def deck():
    """The worked example on slides 2, 3 and 5 of the idea deck."""
    rows = [("V", "A", 100000, 0), ("A", "B", 40000, 3), ("A", "C", 55000, 4), ("B", "D", 36000, 9), ("C", "D", 20000, 11), ("C", "E", 33000, 12),
            ("D", "X", 30000, 18), ("E", "X", 23000, 20), ("X", "CASH-OUT", 20000, 26)]
    acc = pd.DataFrame([dict(account_id=a, opening_balance=100000 if a == "V" else 0) for a in "VABCDEX"])
    ds = ingest.build("deck", frame(rows), acc, pd.DataFrame(dict(account_id=["B", "C"], device_id=["P1", "P1"])))
    return score_all(ds)


@pytest.fixture(scope="module")
def client():
    with TestClient(app, headers=H) as c:
        c.post("/api/auth/demo", json=dict(role="supervisor"))
        yield c


def test_deck_example_money_left(deck):
    ix, sc = deck
    t = trace(ix, "T0", sc)
    assert {r["account_id"]: r["mid"] for r in t["accounts"]} == dict(X=33000, D=26000, E=10000, A=5000, B=4000, C=2000)
    assert t["cash"] == 20000 and t["recoverable"] == 80000 and t["top3"] == 69000
    assert [r["account_id"] for r in t["accounts"]][:3] == ["X", "D", "E"]


def test_timeline_matches_the_trace():
    ds = ingest.build("x", **generator.generate(7))
    a = Analysis("x", ds)
    tid = ds.reports.txn_id.iloc[0]
    points = a.timeline(tid)["points"]
    assert [p["hours"] for p in points][-2:] == [24, 72]
    for p in points[2:]:
        t = a.trace(tid, p["hours"])
        assert (p["first"], p["top3"], p["recoverable"], p["cash"]) == (t["layer1"], t["top3"], t["recoverable"], t["cash"])
        assert p["top3"] <= p["recoverable"] <= t["amount"] + 1


def test_memory_guard_keeps_the_demo_and_the_newest_file():
    lib = Library(keep=12, max_payments=5)
    make = lambda k, n: Analysis(k, ingest.build(k, frame([("A", "B", 10, m) for m in range(n)])))  # noqa: E731
    for k, n in (("demo", 9), ("old", 3), ("mid", 2), ("new", 3)):
        lib.put(make(k, n))
    assert list(lib.items) == ["demo", "mid", "new"]
    lib.put(make("big", 8))  # larger than the limit by itself, but still usable
    assert list(lib.items) == ["demo", "big"]


def test_too_many_payments_are_refused(monkeypatch):
    monkeypatch.setattr(ingest, "MAX_ROWS", 2)
    with pytest.raises(ingest.DataError, match="accepts up to 2"):
        ingest.build("x", frame([("A", "B", 10, m) for m in range(3)]))


def test_deck_example_ring_excludes_victim(deck):
    ix, sc = deck
    rings = find_rings(ix, sc, 45)
    assert len(rings) == 1 and set(rings[0]["members"]) == set("ABCDEX")
    assert not sc["V"]["alert"]


def test_mixed_money_gives_a_range():
    acc = pd.DataFrame(dict(account_id=["V", "A", "B"], opening_balance=[50000, 50000, 0]))
    ds = ingest.build("mix", frame([("V", "A", 50000, 0), ("A", "B", 50000, 5)]), acc)
    ix, sc = score_all(ds)
    b = next(r for r in trace(ix, "T0", sc)["accounts"] if r["account_id"] == "B")
    assert (b["low"], b["mid"], b["high"]) == (0, 25000, 50000)


def test_every_rupee_is_accounted_for():
    ds = ingest.build("x", **generator.generate(7))
    ix, sc = score_all(ds)
    for t in ds.reports.txn_id:
        assert all(abs(v) < 0.05 for v in trace(ix, t, sc)["balance_check"].values())


def test_one_kind_of_evidence_never_leaves_low_and_labels_are_not_used():
    d = generator.generate(8)
    ix, sc = score_all(ingest.build("x", **d))
    for r in sc.values():
        assert 0 <= r["score"] <= 100 and r["band"] == band(r["score"])
        assert len(r["families"]) >= 2 or r["score"] < 30
        assert len(r["families"]) >= 3 or r["score"] < 80
    d.pop("labels")
    assert {a: r["score"] for a, r in score_all(ingest.build("x", **d))[1].items()} == {a: r["score"] for a, r in sc.items()}


def test_no_victim_is_alerted():
    ds = ingest.build("x", **generator.generate(9))
    ix, sc = score_all(ds)
    assert not [t for t in ds.reports.txn_id if sc[ix.src[ix.by_id[t]]]["alert"]]


def test_messy_file_is_cleaned_and_reported():
    csv = ("Transaction ID,From Account,To Account,Amount (INR),Timestamp\n").replace("Amount (INR)", "Amount")
    csv += "1,A,B,500,2026-12-01 10:00\n1,A,B,500,2026-12-01 10:00\n2,A,,500,2026-12-01 10:00\n3,A,B,-5,2026-12-01 10:00\n4,A,B,5,never\n5,A,A,5,2026-12-01 10:00\n"
    q = ingest.from_uploads("m", {"m.csv": csv.encode()}).quality
    assert q["rows_used"] == 1 and q["checks"] == dict(missing_account=1, bad_amount=1, bad_time=1, self_transfer=1, duplicate=1)


@pytest.mark.parametrize("head", ["nameOrig,nameDest,amount,step", "source,target,value,timestamp", "sender_id,receiver_id,amount_inr,date"])
def test_common_column_names(head):
    row = "C1,C2,100,5" if "step" in head else "C1,C2,100,2026-12-01"
    assert ingest.from_uploads("m", {"m.csv": f"{head}\n{row}\n".encode()}).quality["rows_used"] == 1


def test_json_graph_upload():
    raw = b'{"nodes":[{"id":"A","is_mule":1},{"id":"B","is_mule":0}],"links":[{"source":"A","target":"B","amount":10,"timestamp":"2026-12-01"}]}'
    ds = ingest.from_uploads("g", {"g.json": raw})
    assert len(ds.transactions) == 1 and ds.quality["has_labels"]


def test_spreadsheet_formulas_are_neutralised():
    from muletrace.exports import _safe
    assert _safe("=1+1") == "'=1+1" and _safe("") == "" and _safe("AC1") == "AC1" and _safe(5.0) == 5.0


def test_rupee_format():
    assert rupees(1234567) == "₹12,34,567" and rupees(999) == "₹999" and rupees(100000) == "₹1,00,000"


def test_api_case_flow(client):
    s = client.get("/api/analyses/demo").json()
    assert s["rings"] and s["quality"]["rows_used"] > 10000
    ring = s["rings"][0]
    assert client.get(f"/api/analyses/demo/rings/{ring['ring_id']}").json()["nodes"]
    t = client.get(f"/api/analyses/demo/trace/{ring['start_txn']}").json()
    assert t["accounts"] and t["steps"][0]["holding"]
    line = client.get(f"/api/analyses/demo/trace/{ring['start_txn']}/timeline").json()
    assert len(line["points"]) == 9 and line["points"][-1]["top3"] == t["top3"]
    assert client.get("/api/analyses/demo/trace/nope/timeline").status_code == 404
    acc = client.get("/api/analyses/demo/alerts").json()[0]["account_id"]
    assert client.get(f"/api/analyses/demo/accounts/{acc}").json()["signals"]
    c = client.post("/api/cases", json=dict(analysis_id="demo", ring_id=ring["ring_id"], txn_id=ring["start_txn"]))
    assert c.status_code == 201
    cid = c.json()["id"]
    assert "not proof" in c.json()["snapshot"]["summary"]
    assert client.patch(f"/api/cases/{cid}", json=dict(status="Under review", notes="Call the bank ₹ → ok")).json()["status"] == "Under review"
    assert client.get(f"/api/cases/{cid}/export/pdf").content.startswith(b"%PDF")
    table = client.get(f"/api/cases/{cid}/export/csv").content
    assert b"txn_id" in table and b",'" not in table
    assert b"graphml" in client.get(f"/api/cases/{cid}/export/graph").content
    assert [h["action"] for h in client.get(f"/api/cases/{cid}").json()["history"]][-1] == "Created the case"


def test_api_cleared_accounts_and_measured_accuracy(client):
    rows = client.get("/api/analyses/demo/cleared").json()
    assert rows and all(not r["alert"] and r["why_clear"] for r in rows)
    m = client.get("/api/analyses/demo/measured").json()["result"]
    assert m["precision"] > 0.9 and m["recall"] > 0.7 and m["false_alert_rate"] < 0.01
    raw = b"sender,receiver,amount,time\nA,B,10,2026-12-01\n"
    aid = client.post("/api/analyses", files=[("files", ("t.csv", raw))]).json()["id"]
    assert client.get(f"/api/analyses/{aid}/measured").json()["result"] is None


def test_api_settings_and_feedback(client):
    r = client.post("/api/analyses/demo/settings", json=dict(alert_score=60)).json()
    assert r["id"] != "demo" and r["alerts"] < client.get("/api/analyses/demo").json()["alerts"]
    assert client.post("/api/analyses/demo/settings", json=dict(alert_score=5)).status_code == 422
    rows = [a for a in client.get("/api/analyses/demo/alerts").json() if "Fast pass-through" in a["reasons"]][:3]
    for a in rows:
        out = client.post("/api/analyses/demo/feedback", json=dict(account_id=a["account_id"], verdict="ordinary")).json()
    assert any(s["setting"] == "w_pass" and s["proposed"] < s["current"] for s in out["suggestions"])


def test_api_upload_and_errors(client):
    good = generator.generate(5, n_people=120, n_rings=3, n_lookalikes=2)
    files = [("files", (f"{k}.csv", good[k].to_csv(index=False).encode())) for k in ("transactions", "accounts", "devices")]
    r = client.post("/api/analyses", files=files)
    assert r.status_code == 200 and r.json()["rings"]
    bad = client.post("/api/analyses", files=[("files", ("x.csv", io.BytesIO(b"a,b\n1,2\n")))])
    assert bad.status_code == 422 and "payments file" in bad.json()["detail"]
    assert client.get("/api/analyses/nope").status_code == 404
