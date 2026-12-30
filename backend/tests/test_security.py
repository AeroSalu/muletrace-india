"""Sign-in, roles, and keeping teams apart."""
import os
import tempfile
from datetime import timedelta

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select, update

os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(), "t.db").replace("\\", "/"))

from muletrace import accounts as ac  # noqa: E402
from muletrace.app import COOKIE, app  # noqa: E402

ac._N = 2**8  # quick hashing for the tests only
H = {"X-Requested-With": "MuleTrace"}
GOOD, OTHER = "quiet-river-lamp-42", "seven-orange-kites-9"
OPEN = {"/api/health", "/api/auth/sign-in", "/api/auth/sign-up", "/api/auth/demo", "/api/auth/sign-out"}


@pytest.fixture(scope="module", autouse=True)
def server():
    with TestClient(app):
        yield


@pytest.fixture(autouse=True)
def fresh_limits():
    app.state.accounts.limit.hits.clear()


def browser() -> TestClient:
    return TestClient(app, headers=H)


def team(username: str) -> TestClient:
    b = browser()
    r = b.post("/api/auth/sign-up", json=dict(team=f"Team {username}", name=f"Lead {username}", username=username, password=GOOD))
    assert r.status_code == 201, r.text
    return b


def person(lead: TestClient, username: str, role: str) -> TestClient:
    """Adds a teammate and signs them in, including the forced password change."""
    assert lead.post("/api/team", json=dict(name=f"P {username}", username=username, role=role, password=GOOD)).status_code == 201
    b = browser()
    assert b.post("/api/auth/sign-in", json=dict(username=username, password=GOOD)).json()["must_change"]
    assert b.get("/api/cases").status_code == 403, "a temporary password must not open anything"
    assert b.post("/api/auth/password", json=dict(old=GOOD, new=OTHER)).status_code == 200
    return b


def first_ring(b: TestClient) -> dict:
    r = b.get("/api/analyses/demo").json()["rings"][0]
    return dict(analysis_id="demo", ring_id=r["ring_id"], txn_id=r["start_txn"])


def test_every_route_needs_a_sign_in():
    checked = 0
    for r in app.routes:
        if isinstance(r, APIRoute) and r.path not in OPEN:
            path = r.path.replace("{", "").replace("}", "")
            for method in r.methods:
                files = dict(files=[("files", ("a.csv", b"x"))]) if r.path == "/api/analyses" else dict(json={})
                got = browser().request(method, path, **({} if method == "GET" else files))
                assert got.status_code == 401, f"{method} {r.path} answered {got.status_code}"
                checked += 1
    assert checked >= 22


def test_other_websites_cannot_send_requests():
    b = team("csrf")
    for method, path in (("POST", "/api/cases"), ("PATCH", "/api/cases/x"), ("POST", "/api/auth/sign-out"), ("POST", "/api/auth/demo")):
        r = TestClient(app, cookies=dict(b.cookies)).request(method, path, json={})
        assert r.status_code == 403 and "MuleTrace screens" in r.json()["detail"]
    assert b.get("/api/auth/me").status_code == 200


def test_cookie_and_headers():
    r = browser().post("/api/auth/demo", json={}, headers={"X-Forwarded-Proto": "https"})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie
    assert r.headers["cache-control"] == "no-store" and "max-age" in r.headers["strict-transport-security"]
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"] and "'unsafe-eval'" not in r.headers["content-security-policy"]
    assert "secure" not in browser().post("/api/auth/demo", json={}).headers["set-cookie"].lower()  # plain http on localhost still works


def test_passwords_and_sessions_are_not_stored_readable():
    b = team("stored")
    with app.state.accounts.engine.connect() as c:
        saved = c.execute(select(ac.users.c.password).where(ac.users.c.username == "stored")).scalar_one()
        tokens = c.execute(select(ac.sessions.c.token)).scalars().all()
    assert GOOD not in saved and saved.startswith("scrypt$") and b.cookies[COOKIE] not in tokens
    assert ac.hash_password(GOOD) != ac.hash_password(GOOD), "each password gets its own salt"
    assert "password" not in b.get("/api/team").text.replace("must_change", "")


@pytest.mark.parametrize("bad", ["short", "password123", "aaaaaaaaaaaa", "weakling-weakling", "MuleTrace2027!"])
def test_weak_passwords_are_refused(bad):
    r = browser().post("/api/auth/sign-up", json=dict(team="Team", name="Name", username="weakling", password=bad))
    assert r.status_code == 422


def test_wrong_sign_ins_say_the_same_thing_and_are_slowed_down():
    team("guessed")
    b = browser()
    wrong = b.post("/api/auth/sign-in", json=dict(username="guessed", password="nope"))
    nobody = b.post("/api/auth/sign-in", json=dict(username="not-a-person", password="nope"))
    assert wrong.status_code == nobody.status_code == 401 and wrong.json() == nobody.json()
    for _ in range(4):
        b.post("/api/auth/sign-in", json=dict(username="guessed", password="nope"))
    assert b.post("/api/auth/sign-in", json=dict(username="GUESSED ", password=GOOD)).status_code == 429


def test_teams_cannot_see_each_other():
    a, b = team("alpha"), team("bravo")
    cid = a.post("/api/cases", json=first_ring(a)).json()["id"]
    aid = a.post("/api/analyses", files=[("files", ("t.csv", b"sender,receiver,amount,time\nA,B,10,2026-12-01\n"))]).json()["id"]
    a.post("/api/analyses/demo/feedback", json=dict(account_id=a.get("/api/analyses/demo/alerts").json()[0]["account_id"], verdict="ordinary"))
    uid = a.get("/api/auth/me").json()["id"]
    assert a.get(f"/api/cases/{cid}").status_code == a.get(f"/api/analyses/{aid}").status_code == 200
    for method, path, body in (("GET", f"/api/cases/{cid}", None), ("PATCH", f"/api/cases/{cid}", dict(notes="x")), ("GET", f"/api/cases/{cid}/export/pdf", None),
                               ("GET", f"/api/analyses/{aid}", None), ("GET", f"/api/analyses/{aid}/alerts", None), ("POST", f"/api/analyses/{aid}/settings", {}),
                               ("PATCH", f"/api/team/{uid}", dict(role="viewer")), ("POST", "/api/cases", dict(analysis_id=aid))):
        assert b.request(method, path, json=body).status_code == 404, path
    assert b.get("/api/cases").json() == [] and b.get("/api/analyses/demo/feedback").json()["verdicts"] == {}
    assert all("alpha" not in x["who"] for x in b.get("/api/activity").json())


def test_what_each_role_may_do():
    lead = team("roles")
    analyst, viewer = person(lead, "roles.an", "analyst"), person(lead, "roles.vi", "viewer")
    new = first_ring(lead)
    assert viewer.post("/api/cases", json=new).status_code == 403
    cid = analyst.post("/api/cases", json=new).json()["id"]
    csv = [("files", ("t.csv", b"sender,receiver,amount,time\nA,B,10,2026-12-01\n"))]
    acc = lead.get("/api/analyses/demo/alerts").json()[0]["account_id"]
    # request, then the expected answer for viewer, analyst, supervisor
    table = [("GET", f"/api/cases/{cid}", None, 200, 200, 200), ("GET", f"/api/cases/{cid}/export/csv", None, 403, 200, 200),
             ("PATCH", f"/api/cases/{cid}", dict(notes="n"), 403, 200, 200), ("PATCH", f"/api/cases/{cid}", dict(status="Under review"), 403, 200, 200),
             ("POST", "/api/analyses/demo/feedback", dict(account_id=acc, verdict="ordinary"), 403, 200, 200),
             ("POST", "/api/analyses/demo/settings", dict(alert_score=60), 403, 403, 200),
             ("GET", "/api/team", None, 403, 403, 200), ("GET", "/api/activity", None, 403, 403, 200),
             ("POST", "/api/team", dict(name="Xx", username="roles.x", role="supervisor", password=GOOD), 403, 403, 201),
             ("PATCH", f"/api/cases/{cid}", dict(status="Escalated to bank"), 403, 403, 200),
             ("PATCH", f"/api/cases/{cid}", dict(notes="changed after the decision"), 403, 403, 200),
             ("PATCH", f"/api/cases/{cid}", dict(status="Open"), 403, 403, 200)]
    for method, path, body, *expected in table:
        got = [b.request(method, path, json=body).status_code for b in (viewer, analyst, lead)]
        assert got == expected, (method, path, body, got)
    assert [b.post("/api/analyses", files=csv).status_code for b in (viewer, analyst, lead)] == [403, 200, 200]
    history = [(h["who"], h["action"]) for h in viewer.get(f"/api/cases/{cid}").json()["history"]]
    assert ("P roles.an", "Created the case") in history and ("Lead roles", "Changed the status from Under review to Escalated to bank") in history


def test_access_changes_apply_at_once():
    lead = team("access")
    b = person(lead, "access.b", "analyst")
    uid = b.get("/api/auth/me").json()["id"]
    lead.patch(f"/api/team/{uid}", json=dict(role="viewer"))
    assert b.post("/api/cases", json=first_ring(b)).status_code == 403
    lead.patch(f"/api/team/{uid}", json=dict(active=False))
    assert b.get("/api/cases").status_code == 401
    assert browser().post("/api/auth/sign-in", json=dict(username="access.b", password=OTHER)).status_code == 401
    lead.patch(f"/api/team/{uid}", json=dict(active=True, password=GOOD))
    assert browser().post("/api/auth/sign-in", json=dict(username="access.b", password=GOOD)).json()["must_change"]
    mine = lead.get("/api/auth/me").json()["id"]
    assert lead.patch(f"/api/team/{mine}", json=dict(role="viewer")).status_code == 403, "a team always keeps a supervisor"


def test_sign_out_and_password_change_end_sessions():
    first = team("ends")
    second = browser()
    second.post("/api/auth/sign-in", json=dict(username="ends", password=GOOD))
    assert first.post("/api/auth/password", json=dict(old="wrong-password-1", new=OTHER)).status_code == 403
    assert first.post("/api/auth/password", json=dict(old=GOOD, new=OTHER)).status_code == 200
    assert second.get("/api/auth/me").status_code == 401 and first.get("/api/auth/me").status_code == 200
    old = first.cookies[COOKIE]
    first.post("/api/auth/sign-out")
    assert TestClient(app, headers=H, cookies={COOKIE: old}).get("/api/auth/me").status_code == 401


def test_sessions_run_out():
    b = team("idle")
    key, engine = ac._digest(b.cookies[COOKIE]), app.state.accounts.engine
    with engine.begin() as c:
        c.execute(update(ac.sessions).where(ac.sessions.c.token == key).values(seen_at=ac._now() - ac.IDLE - timedelta(minutes=1)))
    assert b.get("/api/auth/me").status_code == 401


def test_demo_is_private_and_can_switch_roles():
    a, b = browser(), browser()
    a.post("/api/auth/demo", json=dict(role="analyst"))
    cid = a.post("/api/cases", json=first_ring(a)).json()["id"]
    assert a.patch(f"/api/cases/{cid}", json=dict(status="Closed: looks ordinary")).status_code == 403
    a.post("/api/auth/demo", json=dict(role="supervisor"))
    assert a.patch(f"/api/cases/{cid}", json=dict(status="Closed: looks ordinary")).status_code == 200, "same demo team, new role"
    assert a.post("/api/team", json=dict(name="Xx", username="demo.x", role="viewer", password=GOOD)).status_code == 403
    b.post("/api/auth/demo", json=dict(role="supervisor"))
    assert b.get("/api/cases").json() == []
    real = team("not-demo")
    before = real.get("/api/auth/me").json()["team_id"]
    assert real.post("/api/auth/demo", json=dict(role="supervisor")).json()["team_id"] != before


def test_old_demo_teams_are_removed_and_real_ones_kept():
    d, real = browser(), team("kept")
    d.post("/api/auth/demo", json={})
    d.post("/api/cases", json=first_ring(d))
    kept = real.post("/api/cases", json=first_ring(real)).json()["id"]
    people = app.state.accounts
    with people.engine.begin() as c:
        c.execute(update(ac.teams).where(ac.teams.c.id.in_([d.get("/api/auth/me").json()["team_id"], real.get("/api/auth/me").json()["team_id"]])).values(created_at=ac._now() - timedelta(days=400)))
    people.tidy()
    assert d.get("/api/auth/me").status_code == 401 and real.get(f"/api/cases/{kept}").status_code == 200


def test_new_teams_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("ALLOW_SIGNUP", "false")
    assert browser().post("/api/auth/sign-up", json=dict(team="Team", name="Name", username="late", password=GOOD)).status_code == 403
