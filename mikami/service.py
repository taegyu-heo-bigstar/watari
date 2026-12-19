"""Durable operator review and single-dispatch ledger."""
import json
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response, Query
from pydantic import BaseModel, ConfigDict, Field

from watari_common.common import DB, authorize, canonical, digest, ident, now, redact, sign
from watari_common.version import VERSION, metadata
from watari_common.web import WebSessions

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews(
 review_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, command_id TEXT UNIQUE NOT NULL,
 target_id TEXT NOT NULL, proposal TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'PENDING',
 revision INTEGER NOT NULL DEFAULT 1, actor TEXT, reason TEXT, approved_at INTEGER,
 expires_at INTEGER, result TEXT, created_at INTEGER NOT NULL, synced INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS history(
 review_id TEXT REFERENCES reviews(review_id), revision INTEGER, actor TEXT, state TEXT,
 reason TEXT, at INTEGER, PRIMARY KEY(review_id,revision));
"""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Intake(Strict):
    action_id: str
    case_id: str
    policy_version: int
    scope: dict
    evidence_refs: list[str]
    recovery_plan: str = Field(min_length=1, max_length=2048)


class Decision(Strict):
    revision: int
    decision: Literal["APPROVE", "REJECT", "REQUEST_EVIDENCE"]
    confirm: bool
    reason: str = Field(min_length=1, max_length=1024)


class Dispatch(Strict):
    revision: int
    confirm: bool


def create_app(path, light, runtime, tokens, signing_key):
    if len(set(tokens.values())) != len(tokens):
        raise ValueError("distinct Mikami roles required")
    app = FastAPI(title="Mikami", version=VERSION)
    db = DB(path, SCHEMA)
    ui = WebSessions(app, "mikami", tokens["admin"])

    def reader(req):
        if req.headers.get("authorization"):
            return authorize(req, tokens, ("viewer", "admin"))
        return ui.admin(req)

    def load(aid):
        row = db.one("SELECT * FROM reviews WHERE review_id=?", (ident(aid),))
        if not row:
            raise HTTPException(404, "review not found")
        row["proposal"] = json.loads(row["proposal"])
        row.pop("fingerprint")
        if row["result"]:
            row["result"] = json.loads(row["result"])
        return row

    def refresh(row):
        current = light.call("GET", "/assignments/" + row["review_id"])
        original = row["proposal"]
        if (original["scope"] != current["current_scope"]
                or original["policy_version"] != current["current_policy"]
                or any(current[k] != original[k] for k in ("command_id", "case_id", "scope", "approval_seconds"))):
            raise HTTPException(409, "scope or policy changed, submit a new proposal")
        return current

    def update(row, state, operator, note, **fields):
        # Compare-and-swap also across restarts and separate connections.
        values = dict(state=state, synced=0, **fields)
        params = list(values.values()) + [row["review_id"], row["revision"]]
        with db.tx() as c:
            sql = ",".join(k + "=?" for k in values)
            if c.execute(f"UPDATE reviews SET {sql},revision=revision+1 WHERE review_id=? AND revision=?",
                         params).rowcount != 1:
                raise HTTPException(409, "refresh review")
            c.execute("INSERT INTO history VALUES(?,?,?,?,?,?)",
                      (row["review_id"], row["revision"] + 1, operator, state, note, now()))
        return load(row["review_id"])

    def sync(row):
        if row["synced"] or row["state"] in ("PENDING", "DISPATCHING"):
            return row
        try:
            light.call("POST", "/assignments/" + row["review_id"] + "/sync", {
                "decision": "RESULT" if row["result"] else row["state"],
                "actor": row["actor"], "approved_at": row["approved_at"]})
        except HTTPException:
            return row
        with db.tx() as c:
            c.execute("UPDATE reviews SET synced=1 WHERE review_id=? AND revision=?",
                      (row["review_id"], row["revision"]))
        return load(row["review_id"])

    @app.get("/internal/summary")
    def summary(request: Request):
        authorize(request, {"runtime": runtime.token}, ("runtime",))
        return db.one("""SELECT count(*) FILTER(WHERE state='DISPATCHING') AS dispatching,
                        count(*) FILTER(WHERE state='APPROVED') AS approved,
                        count(*) FILTER(WHERE state='PENDING') AS pending FROM reviews""")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/version")
    def version(request: Request):
        reader(request)
        return metadata("mikami")

    @app.post("/reviews", status_code=201)
    def intake(body: Intake, request: Request, response: Response):
        authorize(request, tokens, ("light",))
        aid = ident(body.action_id)
        fp = digest(body.model_dump())
        if not db.one("SELECT 1 FROM reviews WHERE review_id=?", (aid,)):
            data = light.call("GET", "/assignments/" + aid)
            if (any(data[k] != getattr(body, k) for k in ("case_id", "action_id", "policy_version", "scope"))
                    or [r["report_id"] for r in data["reports"]] != body.evidence_refs
                    or data["recovery_plan"] != body.recovery_plan):
                raise HTTPException(409, "proposal does not match source")
            data["recovery_plan"] = redact(body.recovery_plan)
            with db.tx() as c:
                added = c.execute("""INSERT OR IGNORE INTO reviews
                    (review_id,fingerprint,command_id,target_id,proposal,created_at) VALUES(?,?,?,?,?,?)""",
                    (aid, fp, data["command_id"], data["scope"]["target_id"], canonical(data), now())).rowcount
                if added:
                    c.execute("INSERT INTO history VALUES(?,1,'light','PENDING','received',?)", (aid, now()))
                    return {"review_id": aid, "revision": 1, "state": "PENDING"}
        old = db.one("SELECT fingerprint,revision,state FROM reviews WHERE review_id=?", (aid,))
        if not old or old["fingerprint"] != fp:
            raise HTTPException(409, "assignment conflict")
        response.status_code = 200
        return {"review_id": aid, "revision": old["revision"], "state": old["state"]}

    @app.get("/reviews")
    def reviews(request: Request, state: str | None = None, target_id: str | None = None,
                cursor: int = Query(0, ge=0)):
        reader(request)
        rows = db.all("""SELECT rowid AS cursor,review_id,target_id,revision,state,expires_at,created_at,synced
                         FROM reviews WHERE rowid>? AND (? IS NULL OR state=?) AND (? IS NULL OR target_id=?)
                         ORDER BY rowid LIMIT 51""", (cursor, state, state, target_id, target_id))
        return {"items": rows[:50], "next_cursor": rows[49]["cursor"] if len(rows) > 50 else None}

    @app.get("/reviews/{aid}")
    def detail(aid: str, request: Request):
        reader(request)
        row = load(aid)
        row["history"] = db.all("SELECT * FROM history WHERE review_id=? ORDER BY revision", (aid,))
        if row["state"] in ("PENDING", "APPROVED"):
            current = light.call("GET", "/assignments/" + aid)
            row.update(current_scope=current["current_scope"], current_policy=current["current_policy"])
        return row

    @app.post("/reviews/{aid}/decision")
    def decide(aid: str, body: Decision, request: Request):
        actor = ui.admin(request)
        row = load(aid)
        if row["revision"] != body.revision or row["state"] != "PENDING":
            raise HTTPException(409, "not pending or stale revision")
        if not body.confirm:
            raise HTTPException(422, "confirmation required")
        state = {"APPROVE": "APPROVED", "REJECT": "REJECTED", "REQUEST_EVIDENCE": "REQUEST_EVIDENCE"}[body.decision]
        fields = {"actor": actor, "reason": redact(body.reason)}
        if state == "APPROVED":
            current = refresh(row)
            at = now()
            fields.update(approved_at=at, expires_at=at + current["approval_seconds"])
        return sync(update(row, state, actor, fields["reason"], **fields))

    def lookup(row):
        try:
            result = runtime.call("GET", "/commands/" + row["command_id"])
        except HTTPException:
            return None
        if result["action_id"] != row["review_id"] or result["role"] != "mikami":
            raise HTTPException(409, "ledger conflict")
        return result

    @app.get("/reviews/{aid}/result")
    def result(aid: str, request: Request):
        reader(request)
        row = load(aid)
        return lookup(row) or {"status": "UNKNOWN", "command_id": row["command_id"]}

    def record(row, result, actor):
        if result is None or result["status"] == "RUNNING":
            return {**row, "observation": "UNKNOWN"}
        return sync(update(row, result["status"], actor, "runtime ledger", result=canonical(result)))

    @app.post("/reviews/{aid}/reconcile")
    def reconcile(aid: str, request: Request):
        actor = ui.admin(request)
        row = load(aid)
        if row["state"] == "DISPATCHING":
            return record(row, lookup(row), actor)
        return sync(row)

    @app.post("/reviews/{aid}/dispatch", status_code=202)
    def dispatch(aid: str, body: Dispatch, request: Request):
        actor = ui.admin(request)
        row = load(aid)
        if not body.confirm:
            raise HTTPException(422, "confirmation required")
        if row["result"] or row["state"] == "DISPATCHING":
            return row
        if row["revision"] != body.revision or row["state"] != "APPROVED":
            raise HTTPException(409, "approval required")
        if now() >= row["expires_at"]:
            sync(update(row, "EXPIRED", actor, "approval expired"))
            raise HTTPException(409, "approval expired")
        try:
            refresh(row)
        except HTTPException as exc:
            if exc.status_code in (404, 409):
                sync(update(row, "EXPIRED", actor, "proposal no longer valid"))
            raise
        if now() >= row["expires_at"]:
            sync(update(row, "EXPIRED", actor, "approval expired during revalidation"))
            raise HTTPException(409, "approval expired")
        proposal = row["proposal"]
        claim = {**proposal["scope"], "action_id": aid, "command_id": row["command_id"],
                 "approved_at": row["approved_at"], "expires_at": row["expires_at"], "approver": row["actor"]}
        claim["signature"] = sign(claim, signing_key)
        row = update(row, "DISPATCHING", actor, "confirmed dispatch")
        try:
            result = runtime.call("POST", "/security/" + claim["operation"], claim)
        except HTTPException as exc:
            result = lookup(row)
            if not result and exc.status_code in (403, 409, 422):
                sync(update(row, "EXPIRED", actor, "runtime denied, review again"))
                raise
        return record(row, result, actor)

    return app
