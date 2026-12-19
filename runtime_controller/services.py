"""Lifecycle and authorization boundary for optional, internal Watari roles."""
import asyncio
import json
import logging
import threading
from contextlib import asynccontextmanager
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from watari_common.common import authorize, canonical, digest, ident, now

ROLES = ("ryuzaki", "light", "mikami", "matsuda")
NEEDS = {"ryuzaki": (), "light": ("ryuzaki",), "mikami": ("ryuzaki", "light"),
         "matsuda": ("ryuzaki", "light")}
SCHEMA = """
CREATE TABLE IF NOT EXISTS service_settings(
 singleton INTEGER PRIMARY KEY CHECK(singleton=1), revision INTEGER NOT NULL,
 enabled TEXT NOT NULL, restore INTEGER NOT NULL, result TEXT NOT NULL, changed INTEGER NOT NULL,
 light_since INTEGER NOT NULL, summary TEXT NOT NULL, consent TEXT NOT NULL);
INSERT OR IGNORE INTO service_settings VALUES(1,0,'[]',0,'IDLE',0,0,'{}','');
CREATE TABLE IF NOT EXISTS service_requests(
 id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, actor TEXT NOT NULL, request TEXT NOT NULL,
 result TEXT, created INTEGER NOT NULL);
"""
logger = logging.getLogger(__name__)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    enabled: list[Literal["ryuzaki","light","mikami","matsuda"]] = Field(max_length=4)
    restore: bool
    actor: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,80}$")


class Change(Selection):
    request_id: str
    confirmation: str = Field(pattern=r"^[a-f0-9]{64}$")


def ordered(roles):
    return [r for r in ROLES if r in roles]


class Services:
    def __init__(self, runtime, driver, tokens):
        self.runtime, self.driver, self.tokens = runtime, driver, tokens
        self.db = runtime.db
        self.lock = threading.Lock()
        self.active = frozenset()
        self.closing = False
        with self.db.tx() as c:
            c.executescript(SCHEMA)
            if c.execute("SELECT 1 FROM service_requests WHERE result IS NULL").fetchone():
                c.execute("UPDATE service_requests SET result=? WHERE result IS NULL",
                          (canonical({"result":"RECOVERY_REQUIRED","reason":"interrupted"}),))
                c.execute("UPDATE service_settings SET result='RECOVERY_REQUIRED',revision=revision+1")

    def config(self):
        row = self.db.one("SELECT * FROM service_settings")
        row["enabled"] = json.loads(row["enabled"])
        row["restore"] = bool(row["restore"])
        row["summary"] = json.loads(row["summary"])
        return row

    def actual(self):
        states = {}
        for role in ROLES:
            try:
                states[role] = self.driver.status(role)
            except Exception as exc:
                logger.warning("Cannot verify %s (%s)", role, type(exc).__name__)
                states[role] = "unknown"
        return states

    def require(self, role):
        if role == "core":
            return
        if role not in self.active:
            raise HTTPException(403, "role disabled")
        try:
            ready = all(self.driver.status(r) == "ready" for r in (*NEEDS[role], role))
        except Exception:
            ready = False
        if not ready or role not in self.active:
            raise HTTPException(503, "service not ready")

    def summary(self, role):
        try:
            return self.driver.summary(role)
        except Exception as exc:
            logger.warning("Summary unavailable for %s (%s)", role, type(exc).__name__)
            return None

    def status(self):
        data = self.config()
        data.pop("consent")
        actual = self.actual()
        if actual["ryuzaki"] == "ready":
            data["summary"] = self.summary("ryuzaki") or {}
        data.update(actual=actual, authorized=ordered(self.active), busy=self.lock.locked(),
                    authority=self.db.one("SELECT state,epoch FROM light_authority"),
                    recent=self.db.all("SELECT id,actor,created,result FROM service_requests ORDER BY rowid DESC LIMIT 5"))
        return data

    @staticmethod
    def consent(plan):
        return digest([plan["scheduled"],plan["external"]])

    def plan(self, body):
        cfg = self.config()
        if body.revision != cfg["revision"]:
            raise HTTPException(409, "settings changed")
        desired = set(body.enabled)
        if len(desired) != len(body.enabled):
            raise HTTPException(422, "duplicate role")
        missing = ordered({p for r in desired for p in NEEDS[r]} - desired)
        actual = self.actual()
        stop = [r for r in reversed(ROLES) if actual[r] not in ("absent","stopped")
                and (r not in desired or actual[r] != "ready" or r not in self.active)]
        start = [r for r in ROLES if r in desired and (actual[r] != "ready" or r in stop)]
        pending = self.summary("mikami") if "mikami" in stop and actual["mikami"] == "ready" else {}
        quarantines = self.db.one("SELECT count(*) AS n FROM quarantines WHERE released_at IS NULL")["n"]
        blocked = self.db.one("""SELECT count(*) AS n FROM commands WHERE role IN ('mikami','light')
                               AND status IN ('UNKNOWN','RUNNING')""")["n"]
        plan = dict(revision=body.revision, enabled=ordered(desired), restore=body.restore,
                    start=start, stop=stop, missing=missing, actual=actual, pending=pending,
                    unknown_commands=blocked, quarantines=quarantines,
                    scheduled=self.driver.scheduled() if "ryuzaki" in desired else False,
                    external=self.driver.external(desired))
        plan["confirmation"] = digest([body.actor,plan])
        return plan

    def restrict(self, roles):
        # Serialize revocation with the last pre-execution check, never Docker startup waits.
        with self.runtime.lock:
            self.active = frozenset(roles)
            for role in ROLES:
                if role not in self.active:
                    self.tokens.pop(role, None)
            if "mikami" not in self.active:
                self.runtime.signing_key = None

    def _enable(self, roles):
        keys = {r:self.driver.runtime_token(r) for r in roles}
        if len(set([*keys.values(), self.tokens["core"]])) != len(keys)+1:
            raise ValueError("duplicate runtime token")
        signing = self.driver.signing_key() if "mikami" in roles else None
        with self.runtime.lock:
            self.restrict(roles)
            self.runtime.signing_key = signing
            self.tokens.update(keys)
            self.active = frozenset(roles)

    def apply(self, body):
        rid = ident(body.request_id)
        payload = body.model_dump()
        fp = digest(payload)
        with self.lock:
            old = self.db.one("SELECT * FROM service_requests WHERE id=?", (rid,))
            if old:
                if old["fingerprint"] != fp or not old["result"]:
                    raise HTTPException(409,"request conflict")
                return json.loads(old["result"])
            plan = self.plan(body)
            if self.closing or body.confirmation != plan["confirmation"]:
                raise HTTPException(409, "review the new plan")
            if plan["missing"]:
                raise HTTPException(422, "missing prerequisites")
            if "unknown" in plan["actual"].values():
                raise HTTPException(409, "container identity or status unknown")
            if plan["stop"] and (plan["pending"] is None or (plan["pending"] or {}).get("dispatching")):
                raise HTTPException(409, "reconcile dispatch first")
            with self.runtime.lock, self.db.tx() as c:
                if plan["stop"] and c.execute("""SELECT 1 FROM commands WHERE role IN ('light','mikami')
                        AND status IN ('RUNNING','UNKNOWN')""").fetchone():
                    raise HTTPException(409, "reconcile commands first")
                c.execute("INSERT INTO service_requests VALUES(?,?,?,?,NULL,?)",
                          (rid,fp,body.actor,canonical(payload),now()))
                c.execute("UPDATE service_settings SET revision=revision+1,result='APPLYING',changed=?", (now(),))
                self.runtime.audit(c,rid,"services",body.actor,"apply","STARTED")
                self.restrict(self.active.intersection(plan["enabled"]).difference(plan["stop"]))
            return self._execute(rid,body.actor,plan)

    def _execute(self, rid, actor, plan):
        target = plan["enabled"]
        state, failed = "APPLIED", None
        previous = self.config()
        summary = previous["summary"]
        started = []
        role = None
        try:
            if "ryuzaki" in plan["stop"]:
                summary = self.summary("ryuzaki") or summary
            for role in plan["stop"]:
                self.driver.stop(role)
            for role in plan["start"]:
                if not all(self.driver.status(p) == "ready" for p in NEEDS[role]):
                    raise RuntimeError("prerequisite unavailable")
                started.append(role)
                self.driver.start(role)
            for role in ROLES:
                status = self.driver.status(role)
                if status not in (("ready",) if role in target else ("absent","stopped")):
                    raise RuntimeError("state mismatch")
            self._enable(target)
        except Exception as exc:
            logger.warning("Service change failed at %s (%s)",role,type(exc).__name__)
            state, failed = "RECOVERY_REQUIRED", role
            # Stop only newly launched roles, never unrelated or media containers.
            for new in reversed(started):
                try:
                    self.driver.stop(new)
                except Exception as err:
                    logger.warning("Stop unconfirmed for %s (%s)",new,type(err).__name__)
        result = dict(request_id=rid, result=state, failed=failed, revision=plan["revision"]+1,
                      actual=self.actual())
        with self.db.tx() as c:
            if state == "APPLIED":
                since = previous["light_since"] if "light" in previous["enabled"] else now()
                c.execute("UPDATE service_settings SET enabled=?,restore=?,light_since=?,consent=?",
                          (canonical(target),int(plan["restore"]),since if "light" in target else 0,self.consent(plan)))
            c.execute("UPDATE service_settings SET result=?,summary=?,changed=?", (state,canonical(summary),now()))
            c.execute("UPDATE service_requests SET result=? WHERE id=?", (canonical(result),rid))
            self.runtime.audit(c,rid,"services",actor,"apply",state)
        return result

    def recover(self):
        cfg = self.config()
        if cfg["result"] == "RECOVERY_REQUIRED":
            return
        target = cfg["enabled"] if cfg["restore"] else []
        if not target and all(v in ("absent","stopped") for v in self.actual().values()) and not cfg["enabled"]:
            return
        body = Selection(revision=cfg["revision"], enabled=target, restore=cfg["restore"], actor="startup")
        plan = self.plan(body)
        if target and self.consent(plan) != cfg["consent"]:
            with self.db.tx() as c:
                c.execute("UPDATE service_settings SET result='RECOVERY_REQUIRED',revision=revision+1")
            return
        self.apply(Change(**body.model_dump(),request_id=uuid4().hex,confirmation=plan["confirmation"]))

    def shutdown(self):
        self.closing = True
        with self.lock:
            self.restrict([])
            for role in reversed(ROLES):
                try:
                    self.driver.stop(role)
                except Exception as exc:
                    logger.warning("Shutdown unconfirmed for %s (%s)",role,type(exc).__name__)

    def install(self, app):
        @asynccontextmanager
        async def lifespan(_):
            try:
                await asyncio.to_thread(self.recover)
            except Exception as exc:
                logger.warning("Manual reconciliation required (%s)",type(exc).__name__)
            try:
                yield
            finally:
                await asyncio.to_thread(self.shutdown)

        app.router.lifespan_context = lifespan

        @app.get("/system/services")
        def status(request: Request):
            authorize(request,self.tokens,("core",))
            return self.status()

        @app.post("/system/services/plan")
        def plan(body: Selection, request: Request):
            authorize(request,self.tokens,("core",))
            return self.plan(body)

        @app.post("/system/services/apply")
        def apply(body: Change, request: Request):
            authorize(request,self.tokens,("core",))
            return self.apply(body)

        @app.get("/system/peers")
        def peers(request: Request):
            role = authorize(request,self.tokens,("ryuzaki","light"))
            self.require(role)
            cfg = self.config()
            return {"light": "light" in cfg["enabled"], "since": cfg["light_since"],
                    "mikami":"mikami" in self.active, "matsuda":"matsuda" in self.active}
