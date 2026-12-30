"""Teams, people, sign-in sessions, roles and the activity log.

A team's id is also the workspace its cases and feedback are stored under, so one team can never read another's.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import Boolean, Column, DateTime, String, Table, and_, delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from .store import _now, cases, feedback, meta

teams = Table("teams", meta, Column("id", String(40), primary_key=True), Column("name", String(80), nullable=False), Column("demo", Boolean, nullable=False),
              Column("created_at", DateTime, nullable=False))
users = Table("users", meta, Column("id", String(40), primary_key=True), Column("team_id", String(40), index=True, nullable=False),
              Column("username", String(32), unique=True), Column("name", String(80), nullable=False), Column("role", String(20), nullable=False),
              Column("password", String(200)), Column("must_change", Boolean, nullable=False), Column("active", Boolean, nullable=False),
              Column("created_at", DateTime, nullable=False))
sessions = Table("sessions", meta, Column("token", String(64), primary_key=True), Column("user_id", String(40), index=True, nullable=False),
                 Column("created_at", DateTime, nullable=False), Column("expires_at", DateTime, nullable=False), Column("seen_at", DateTime, nullable=False))
activity = Table("activity", meta, Column("id", String(40), primary_key=True), Column("team_id", String(40), index=True, nullable=False),
                 Column("who", String(80), nullable=False), Column("role", String(20), nullable=False), Column("action", String(200), nullable=False),
                 Column("target", String(40), index=True), Column("at", DateTime, nullable=False))

ROLES = ("viewer", "analyst", "supervisor")
_WORK, _LEAD = ("analyst", "supervisor"), ("supervisor",)
# What each role may do beyond looking. The server checks this on every request; the screens only read it.
CAN = {"case.write": _WORK, "case.export": _WORK, "feedback": _WORK, "data.upload": _WORK,
       "case.decide": _LEAD, "rules.change": _LEAD, "team.manage": _LEAD, "activity.read": _LEAD}

LASTS, IDLE, DEMO_LASTS, DEMO_KEPT = timedelta(hours=12), timedelta(hours=2), timedelta(days=7), timedelta(days=30)
COMMON = {"password", "passw0rd", "qwertyuiop", "1234567890", "0123456789", "iloveyou", "administrator", "welcome", "letmein", "muletrace"}


class AccountError(ValueError):
    """A request about accounts that cannot be done, with a plain-words reason and an HTTP status."""

    def __init__(self, text: str, status: int = 422):
        super().__init__(text)
        self.status = status


# ---- passwords ----
_N, _R, _P = 2**14, 8, 5  # about 16 MB for each check, so sign-ins cannot exhaust a small server
_hashing = threading.Semaphore(2)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    with _hashing:
        key = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=64 * 1024 * 1024, dklen=32)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(key).decode()}"


_NOBODY = hash_password(secrets.token_urlsafe(16))


def password_matches(password: str, saved: str | None) -> bool:
    """Takes the same time whether or not the account exists, so names cannot be guessed from the delay."""
    against = saved or _NOBODY
    same = hmac.compare_digest(hash_password(password, base64.b64decode(against.split("$")[1])), against)
    return same and saved is not None


def check_password(password: str, username: str) -> str:
    plain = password.lower()
    if len(password) < 10:
        raise AccountError("Use at least 10 characters for the password.")
    if len(password) > 128:
        raise AccountError("The password is too long. Use 128 characters or fewer.")
    if username in plain or len(set(plain)) < 5 or plain.rstrip("0123456789!@#$.") in COMMON or plain in COMMON:
        raise AccountError("That password is too easy to guess. Try three or four unrelated words.")
    return password


def check_username(username: str) -> str:
    u = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,31}", u):
        raise AccountError("Use 3 to 32 letters, numbers, dots, dashes or underscores for the username.")
    return u


def check_name(name: str, what: str) -> str:
    n = " ".join("".join(c for c in name if c.isprintable()).split())
    if not 2 <= len(n) <= 80:
        raise AccountError(f"Enter {what} (2 to 80 characters).")
    return n


class Limiter:
    """Slows down password guessing. Counts live in memory, which is enough for one server process."""

    def __init__(self):
        self.hits: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def hit(self, key: str, most: int, seconds: float = 600) -> None:
        now = time.monotonic()
        with self.lock:
            if len(self.hits) > 10_000:
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < 600}
            recent = [t for t in self.hits.get(key, []) if now - t < seconds]
            if len(recent) >= most:
                raise AccountError(f"Too many attempts. Try again in {max(1, round((seconds - now + recent[0]) / 60))} min.", 429)
            self.hits[key] = [*recent, now]

    def clear(self, key: str) -> None:
        with self.lock:
            self.hits.pop(key, None)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, engine):
        self.engine, self.limit = engine, Limiter()
        meta.create_all(engine)
        self.tidy()

    def tidy(self) -> None:
        """Drops expired sessions, and demo teams nobody can open any more."""
        with self.engine.begin() as c:
            c.execute(delete(sessions).where(sessions.c.expires_at < _now()))
            old = select(teams.c.id).where(teams.c.demo.is_(True), teams.c.created_at < _now() - DEMO_KEPT).scalar_subquery()
            for table, column in ((cases, cases.c.workspace), (feedback, feedback.c.workspace), (activity, activity.c.team_id), (users, users.c.team_id)):
                c.execute(delete(table).where(column.in_(old)))
            c.execute(delete(teams).where(teams.c.demo.is_(True), teams.c.created_at < _now() - DEMO_KEPT))

    # ---- activity log: rows are only ever added ----
    def log(self, me: dict, action: str, target: str | None = None) -> None:
        with self.engine.begin() as c:
            c.execute(insert(activity).values(id=uuid.uuid4().hex, team_id=me["team_id"], who=me["name"], role=me["role"], action=action[:200], target=target,
                                              at=datetime.now(timezone.utc).replace(tzinfo=None)))  # exact time, so entries stay in order

    def activity(self, team_id: str, target: str | None = None) -> list[dict]:
        q = select(activity).where(activity.c.team_id == team_id)
        if target:
            q = q.where(activity.c.target == target)
        with self.engine.connect() as c:
            rows = c.execute(q.order_by(activity.c.at.desc()).limit(200)).all()
        return [dict(id=r.id, who=r.who, role=r.role, action=r.action, target=r.target, at=r.at.isoformat() + "Z") for r in rows]

    # ---- sessions ----
    def _open(self, c, user_id: str, lasts: timedelta) -> str:
        token = secrets.token_urlsafe(32)
        c.execute(insert(sessions).values(token=_digest(token), user_id=user_id, created_at=_now(), expires_at=_now() + lasts, seen_at=_now()))
        return token

    def who(self, token: str | None) -> dict | None:
        """The signed-in person, read fresh each time so a changed role or a disabled account applies at once."""
        if not token:
            return None
        now, key = _now(), _digest(token)
        with self.engine.connect() as c:
            r = c.execute(select(users, teams.c.name.label("team"), teams.c.demo, sessions.c.expires_at, sessions.c.seen_at)
                          .join(users, users.c.id == sessions.c.user_id).join(teams, teams.c.id == users.c.team_id).where(sessions.c.token == key)).first()
        if not r:
            return None
        if not r.active or r.expires_at < now or (not r.demo and r.seen_at < now - IDLE):
            self.sign_out(token)
            return None
        if now - r.seen_at > timedelta(minutes=1):
            with self.engine.begin() as c:
                c.execute(update(sessions).where(sessions.c.token == key).values(seen_at=now))
        return dict(id=r.id, team_id=r.team_id, team=r.team, demo=r.demo, username=r.username, name=r.name, role=r.role, must_change=r.must_change,
                    can=[k for k, roles in CAN.items() if r.role in roles])

    def sign_out(self, token: str | None) -> None:
        if token:
            with self.engine.begin() as c:
                c.execute(delete(sessions).where(sessions.c.token == _digest(token)))

    def _add_user(self, c, team_id, name, role, username=None, password=None, must_change=False) -> str:
        uid = uuid.uuid4().hex
        c.execute(insert(users).values(id=uid, team_id=team_id, username=username, name=name, role=role, password=password, must_change=must_change, active=True, created_at=_now()))
        return uid

    def _add_team(self, c, name, demo) -> str:
        tid = uuid.uuid4().hex
        c.execute(insert(teams).values(id=tid, name=name, demo=demo, created_at=_now()))
        return tid

    def sign_up(self, team: str, name: str, username: str, password: str) -> str:
        """A new team. The person who creates it is its first supervisor."""
        team, name, username = check_name(team, "a team name"), check_name(name, "your name"), check_username(username)
        saved = hash_password(check_password(password, username))
        try:
            with self.engine.begin() as c:
                return self._open(c, self._add_user(c, self._add_team(c, team, False), name, "supervisor", username, saved), LASTS)
        except IntegrityError:
            raise AccountError("That username is taken. Choose another.", 409) from None

    def sign_in(self, username: str, password: str, ip: str) -> str:
        username = username.strip().lower()[:64]
        self.limit.hit(f"ip:{ip}", 40)
        self.limit.hit(f"user:{username}", 5)
        with self.engine.connect() as c:
            r = c.execute(select(users).where(users.c.username == username)).first()
        if not password_matches(password[:128], r.password if r else None) or not r.active:
            if r:
                self.log(dict(team_id=r.team_id, name=r.name, role=r.role), "Failed sign-in")
            raise AccountError("The username or password is wrong.", 401)
        self.limit.clear(f"user:{username}")
        with self.engine.begin() as c:
            return self._open(c, r.id, LASTS)

    def demo(self, role: str, me: dict | None) -> str:
        """Opens a private demo team, or switches role inside the one this browser already has."""
        if role not in ROLES:
            raise AccountError("Unknown role.")
        with self.engine.begin() as c:
            if me and me["demo"]:
                tid = me["team_id"]
            else:
                tid = self._add_team(c, "Demo team", True)
                for r in ROLES:
                    self._add_user(c, tid, f"Demo {r}", r)
            return self._open(c, c.execute(select(users.c.id).where(users.c.team_id == tid, users.c.role == role)).scalar_one(), DEMO_LASTS)

    def change_password(self, me: dict, token: str, old: str, new: str) -> None:
        self.limit.hit(f"change:{me['id']}", 5)
        with self.engine.connect() as c:
            saved = c.execute(select(users.c.password).where(users.c.id == me["id"])).scalar_one()
        if not saved or not password_matches(old[:128], saved):
            raise AccountError("The current password is wrong.", 403)
        if hmac.compare_digest(old.encode(), new.encode()):
            raise AccountError("Choose a password you are not using now.")
        fresh = hash_password(check_password(new, me["username"]))
        with self.engine.begin() as c:
            c.execute(update(users).where(users.c.id == me["id"]).values(password=fresh, must_change=False))
            c.execute(delete(sessions).where(sessions.c.user_id == me["id"], sessions.c.token != _digest(token)))
        self.limit.clear(f"change:{me['id']}")

    # ---- team management, supervisors only ----
    def people(self, team_id: str) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(users).where(users.c.team_id == team_id).order_by(users.c.created_at, users.c.name)).all()
        return [dict(id=r.id, username=r.username, name=r.name, role=r.role, active=r.active, must_change=r.must_change) for r in rows]

    def add_person(self, me: dict, name: str, username: str, role: str, password: str) -> None:
        self._real_team(me)
        name, username = check_name(name, "a name"), check_username(username)
        if role not in ROLES:
            raise AccountError("Unknown role.")
        saved = hash_password(check_password(password, username))
        try:
            with self.engine.begin() as c:
                self._add_user(c, me["team_id"], name, role, username, saved, must_change=True)
        except IntegrityError:
            raise AccountError("That username is taken. Choose another.", 409) from None
        self.log(me, f"Added {name} as {role}")

    def edit_person(self, me: dict, uid: str, role: str | None = None, active: bool | None = None, password: str | None = None) -> None:
        self._real_team(me)
        with self.engine.connect() as c:
            r = c.execute(select(users).where(and_(users.c.id == uid, users.c.team_id == me["team_id"]))).first()
        if not r:
            raise AccountError("Person not found.", 404)
        if r.id == me["id"]:
            raise AccountError("You cannot change your own access. Ask another supervisor.", 403)
        if role is not None and role not in ROLES:
            raise AccountError("Unknown role.")
        new, done = {}, []
        if role is not None and role != r.role:
            new["role"] = role
            done.append(f"Changed {r.name} from {r.role} to {role}")
        if active is not None and active != r.active:
            new["active"] = active
            done.append(f"{'Restored' if active else 'Removed'} access for {r.name}")
        if password is not None:
            new |= dict(password=hash_password(check_password(password, r.username)), must_change=True)
            done.append(f"Reset the password for {r.name}")
        if not new:
            return
        with self.engine.begin() as c:
            c.execute(update(users).where(users.c.id == uid).values(**new))
            if "password" in new or new.get("active") is False:
                c.execute(delete(sessions).where(sessions.c.user_id == uid))
        for text in done:
            self.log(me, text)

    @staticmethod
    def _real_team(me: dict) -> None:
        if me["demo"]:
            raise AccountError("The demo team is fixed. Create your own team to add people.", 403)
