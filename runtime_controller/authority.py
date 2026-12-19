"""Runtime-owned authority and read-only, single-use Light observations."""
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from watari_common.common import authorize, canonical, digest, ident, now


SCHEMA = """
CREATE TABLE IF NOT EXISTS light_authority(
 singleton INTEGER PRIMARY KEY CHECK(singleton=1), state TEXT NOT NULL, epoch INTEGER NOT NULL);
INSERT OR IGNORE INTO light_authority VALUES(1,'NORMAL',1);
CREATE TABLE IF NOT EXISTS authority_history(
 request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, request TEXT NOT NULL,
 epoch INTEGER UNIQUE NOT NULL, state TEXT NOT NULL, applied_at INTEGER NOT NULL);
"""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Transition(Strict):
    request_id: str
    oversight_id: str
    assessment_id: str
    expected_epoch: int = Field(ge=1)
    requested_state: Literal["NORMAL", "RESTRICTED", "SUSPENDED"]


class Observation(Strict):
    action_id: str
    command_id: str
    event_id: str
    target_id: str
    docker_id: str
    registry_version: int
    epoch: int
    policy_version: int
    expires_at: int
    operation: Literal["observe"]


def install(app, runtime, tokens, supervisor):
    db = runtime.db
    with db.tx() as c:
        c.executescript(SCHEMA)

    def authority():
        row = db.one("SELECT state,epoch FROM light_authority WHERE singleton=1")
        if not row:
            raise HTTPException(503, "authority unavailable")
        return row

    @app.get("/authorities/light")
    def status(request: Request, request_id: str | None = None):
        role = authorize(request, tokens, ("matsuda", "light"))
        if runtime.services:
            runtime.services.require(role)
        state = authority()
        if runtime.services and role == "light" and "matsuda" not in runtime.services.active:
            state["state"] = "OFFLINE"
        state["observed_at"] = now()
        if request_id:
            state["transition"] = db.one(
                "SELECT request_id,state,epoch,applied_at FROM authority_history WHERE request_id=?",
                (ident(request_id),))
        return state

    @app.post("/authorities/light/transitions")
    def transition(body: Transition, request: Request):
        authorize(request, tokens, ("matsuda",))
        rid = ident(body.request_id)
        ident(body.oversight_id)
        ident(body.assessment_id)
        payload = body.model_dump()
        fp = digest(payload)
        with runtime.lock, db.tx() as c:
            if runtime.services:
                runtime.services.require("matsuda")
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT * FROM authority_history WHERE request_id=?", (rid,)).fetchone()
            if old:
                if old["fingerprint"] != fp:
                    raise HTTPException(409, "request ID conflict")
                return {k: old[k] for k in ("request_id", "state", "epoch", "applied_at")}
            current = c.execute("SELECT state,epoch FROM light_authority WHERE singleton=1").fetchone()
            edges = {"NORMAL": {"RESTRICTED"}, "RESTRICTED": {"NORMAL", "SUSPENDED"},
                     "SUSPENDED": {"NORMAL"}}
            if not current or current["epoch"] != body.expected_epoch or body.requested_state not in edges[current["state"]]:
                raise HTTPException(409, "invalid authority transition or stale epoch")
            if body.requested_state == "NORMAL" and c.execute(
                "SELECT 1 FROM commands WHERE role='light' AND operation='observe' AND status IN ('RUNNING','UNKNOWN')"
            ).fetchone():
                raise HTTPException(409, "unresolved autonomous command")
            epoch, stamp = current["epoch"] + 1, now()
            c.execute("UPDATE light_authority SET state=?,epoch=?", (body.requested_state, epoch))
            c.execute("INSERT INTO authority_history VALUES(?,?,?,?,?,?)",
                      (rid, fp, canonical(payload), epoch, body.requested_state, stamp))
            runtime.audit(c, rid, "light", "matsuda", "authority", body.requested_state)
            return {"request_id": rid, "state": body.requested_state, "epoch": epoch, "applied_at": stamp}

    @app.post("/autonomous/observe")
    def observe(body: Observation, request: Request):
        authorize(request, tokens, ("light",))
        payload = body.model_dump()
        sid, cid = ident(body.target_id), ident(body.command_id)
        aid = ident(body.action_id)
        if aid != "auto-" + digest(ident(body.event_id)) or cid != aid:
            raise HTTPException(422, "one command per event required")
        fp = digest(payload)

        def check():
            if runtime.services:
                runtime.services.require("matsuda")
            if (authority() != {"state": "NORMAL", "epoch": body.epoch}
                    or not now() < body.expires_at <= now() + 60):
                raise HTTPException(409, "observation not authorized")
            row = runtime.get(sid)
            if (row["docker_id"], row["version"]) != (body.docker_id, body.registry_version):
                raise HTTPException(409, "stale identity")
            return row

        with runtime.lock:
            if runtime.services:
                runtime.services.require("matsuda")
                revision = runtime.services.config()["revision"]
            old = runtime.existing(cid, fp, "light")
            if old:
                return old
            check()
        # Never wait on another service while holding the Docker mutation lock.
        permit = supervisor.call("POST", "/admissions", payload)
        if permit.get("fingerprint") != fp:
            raise HTTPException(503, "oversight unavailable")
        with runtime.lock:
            if runtime.services:
                runtime.services.require("matsuda")
                if revision != runtime.services.config()["revision"]:
                    raise HTTPException(409, "oversight changed during admission")
            old = runtime.existing(cid, fp, "light")
            if old:
                return old
            row = check()
            actual = runtime.actual(row)
            check()
            summary = {"status": actual["status"], "health": actual.get("health"),
                       "docker_id": body.docker_id, "observed_at": now(), "epoch": body.epoch,
                       "event_id": body.event_id, "policy_version": body.policy_version}
            # No external side effect. Persist acceptance and completion atomically.
            with db.tx() as c:
                runtime.begin(c, cid, sid, "light", "observe", fp, aid)
                c.execute("UPDATE commands SET status='SUCCEEDED',result=? WHERE command_id=?",
                          (canonical(summary), cid))
                runtime.audit(c, cid, sid, "light", "observe", "SUCCEEDED")
            return runtime.result(db.one("SELECT * FROM commands WHERE command_id=?", (cid,)))
