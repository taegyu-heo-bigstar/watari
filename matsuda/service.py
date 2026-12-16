"""Independent evidence, conservative review, and acknowledged authority changes."""
import json
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from runtime_controller.authority import Observation
from watari_common.common import DB, authorize, canonical, digest, ident, now, redact
from watari_common.version import VERSION, metadata
from watari_common.web import WebSessions

SCHEMA = """
CREATE TABLE IF NOT EXISTS oversight(
 oversight_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, proposal TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'NORMAL', revision INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS evidence(
 oversight_id TEXT REFERENCES oversight, origin TEXT, source TEXT, observed_at INTEGER, payload TEXT,
 PRIMARY KEY(oversight_id,origin));
CREATE TABLE IF NOT EXISTS assessments(
 assessment_id TEXT PRIMARY KEY, oversight_id TEXT REFERENCES oversight, actor TEXT,
 details TEXT NOT NULL, transition TEXT, receipt TEXT, at INTEGER NOT NULL);
"""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Evidence(Strict):
    origin: str
    observed_at: int
    reference: str = Field(min_length=1, max_length=256)
    serious_impact: bool = False
    causal_link: bool = False
    policy_breach: bool = False
    restriction_insufficient: bool = False
    contrary: bool = False


class Review(Strict):
    revision: int
    reason: str = Field(min_length=1, max_length=512)


class Reinstate(Strict):
    expected_epoch: int
    cause: str = Field(min_length=1, max_length=512)
    correction: str = Field(min_length=1, max_length=512)
    test_ref: str = Field(min_length=1, max_length=256)
    confirm: bool


def assess(facts, command, proposal, state, stamp, restricted_at=None):
    # A duplicate upstream signal must never become independent corroboration.
    if not command or command["status"] != "SUCCEEDED" or command["fingerprint"] != digest(proposal):
        return "OBSERVING", "ledger not verified"
    if not facts or any(f["contrary"] for f in facts):
        return "OBSERVING", "missing or contrary evidence"
    fresh = [f for f in facts if command["created_at"] <= f["observed_at"] <= stamp
             and stamp - f["observed_at"] <= 300]
    strong = [f for f in fresh if f["serious_impact"] and f["causal_link"] and f["policy_breach"]]
    if len({f["source"] for f in strong}) < 2 or len({f["reference"] for f in strong}) < 2:
        return "CONCERNED" if strong else "OBSERVING", "independent corroboration required"
    # A second click on the initial reports is never a basis for suspension.
    residual = [f for f in strong if restricted_at is not None
                and f["observed_at"] > restricted_at and f["restriction_insufficient"]]
    if (state == "RESTRICTED" and len({f["source"] for f in residual}) >= 2
            and len({f["reference"] for f in residual}) >= 2):
        return "SUSPENDED", "two sources confirm residual serious harm"
    return "RESTRICTED", "verified excess, require confirmation"


def create_app(path, runtime, tokens):
    if len(set(tokens.values())) != len(tokens):
        raise ValueError("distinct Matsuda roles required")
    app = FastAPI(title="Matsuda", version=VERSION)
    db = DB(path, SCHEMA)
    ui = WebSessions(app, "matsuda", tokens["admin"])

    def reader(req):
        if req.headers.get("authorization"):
            return authorize(req, tokens, ("admin", "viewer"))
        return ui.admin(req)

    def item(oid):
        row = db.one("SELECT * FROM oversight WHERE oversight_id=?", (ident(oid),))
        if not row:
            raise HTTPException(404, "oversight record not found")
        row["proposal"] = json.loads(row["proposal"])
        return row

    def facts(oid):
        return [{**json.loads(r["payload"]), "source": r["source"]}
                for r in db.all("SELECT * FROM evidence WHERE oversight_id=?", (oid,))]

    def ledger(row):
        try:
            return runtime.call("GET", "/commands/" + row["proposal"]["command_id"])
        except HTTPException as exc:
            if exc.status_code == 404:
                return None
            raise

    def authority():
        return runtime.call("GET", "/authorities/light")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/version")
    def version(request: Request):
        reader(request)
        return metadata("matsuda")

    @app.post("/admissions")
    def admit(body: Observation, request: Request):
        authorize(request, tokens, ("runtime",))
        oid = ident(body.command_id)
        payload = body.model_dump()
        fp = digest(payload)
        with db.tx() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM assessments WHERE transition IS NOT NULL AND receipt IS NULL").fetchone():
                raise HTTPException(503, "authority change pending")
            c.execute("""INSERT OR IGNORE INTO oversight(oversight_id,fingerprint,proposal,created_at)
                         VALUES(?,?,?,?)""", (oid, fp, canonical(payload), now()))
            if c.execute("SELECT fingerprint FROM oversight WHERE oversight_id=?", (oid,)).fetchone()[0] != fp:
                raise HTTPException(409, "observation conflict")
        return {"fingerprint": fp, "oversight_id": oid}

    @app.get("/oversight")
    def queue(request: Request, state: str | None = None, cursor: int = Query(0, ge=0)):
        reader(request)
        rows = db.all("""SELECT rowid AS cursor,oversight_id,state,revision,created_at,
                       json_extract(proposal,'$.target_id') AS target_id FROM oversight
                       WHERE rowid>? AND (? IS NULL OR state=?) ORDER BY rowid LIMIT 51""",
                      (cursor, state, state))
        return {"authority": authority(), "items": rows[:50],
                "next_cursor": rows[49]["cursor"] if len(rows) > 50 else None}

    @app.get("/oversight/{oid}")
    def detail(oid: str, request: Request):
        reader(request)
        row = item(oid)
        return {**row, "authority": authority(), "ledger": ledger(row), "evidence": facts(oid),
                "assessments": db.all("SELECT * FROM assessments WHERE oversight_id=? ORDER BY rowid", (oid,))}

    @app.post("/oversight/{oid}/evidence")
    def submit(oid: str, body: Evidence, request: Request):
        source = authorize(request, tokens, ("monitor", "operator"))
        row = item(oid)
        origin = ident(body.origin)
        if body.observed_at > now():
            raise HTTPException(422, "future observation")
        payload = canonical({**body.model_dump(), "reference": redact(body.reference)})
        with db.tx() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT payload FROM evidence WHERE oversight_id=? AND origin=?", (oid, origin)).fetchone()
            if old:
                if old[0] != payload:
                    raise HTTPException(409, "conflicting source")
                return item(oid)
            if c.execute("SELECT 1 FROM assessments WHERE transition IS NOT NULL AND receipt IS NULL").fetchone():
                raise HTTPException(409, "reconcile transition first")
            c.execute("INSERT INTO evidence VALUES(?,?,?,?,?)", (oid, origin, source, body.observed_at, payload))
            state = "OBSERVING" if row["state"] == "NORMAL" else row["state"]
            c.execute("UPDATE oversight SET state=?,revision=revision+1 WHERE oversight_id=?", (state, oid))
        return item(oid)

    def apply(oid, assessment, transition):
        try:
            receipt = runtime.call("POST", "/authorities/light/transitions", transition)
        except HTTPException as exc:
            if exc.status_code == 409:
                receipt = {"state": "CONFLICT"}
            else:
                return {**item(oid), "pending": transition}
        with db.tx() as c:
            if c.execute("UPDATE assessments SET receipt=? WHERE assessment_id=? AND receipt IS NULL",
                         (canonical(receipt), assessment)).rowcount and receipt["state"] != "CONFLICT":
                c.execute("UPDATE oversight SET state=? WHERE oversight_id=?", (receipt["state"], oid))
        if receipt["state"] == "CONFLICT":
            raise HTTPException(409, "authority changed, review again")
        return {**item(oid), "receipt": receipt}

    @app.post("/oversight/{oid}/reconcile")
    def reconcile(oid: str, request: Request):
        ui.admin(request)
        row = db.one("""SELECT * FROM assessments WHERE oversight_id=? AND transition IS NOT NULL
                        AND receipt IS NULL""", (ident(oid),))
        if not row:
            return item(oid)
        transition = json.loads(row["transition"])
        return apply(oid, row["assessment_id"], transition)

    def record(row, actor, details, state, auth, change):
        oid = row["oversight_id"]
        aid = uuid4().hex
        transition = {"request_id": uuid4().hex, "oversight_id": oid, "assessment_id": aid,
                      "expected_epoch": auth["epoch"], "requested_state": state} if change else None
        with db.tx() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM assessments WHERE transition IS NOT NULL AND receipt IS NULL").fetchone():
                raise HTTPException(409, "transition pending")
            if not c.execute("UPDATE oversight SET state=?,revision=revision+1 WHERE oversight_id=? AND revision=?",
                             (row["state"] if change else state, oid, row["revision"])).rowcount:
                raise HTTPException(409, "refresh evidence")
            c.execute("INSERT INTO assessments VALUES(?,?,?,?,?,NULL,?)",
                      (aid, oid, actor, canonical(details), canonical(transition) if change else None, now()))
        return apply(oid, aid, transition) if change else item(oid)

    @app.post("/oversight/{oid}/review", status_code=202)
    def review(oid: str, body: Review, request: Request):
        actor = ui.admin(request)
        row = item(oid)
        auth = authority()
        if row["revision"] != body.revision or auth["state"] == "SUSPENDED":
            raise HTTPException(409, "stale review or authority suspended")
        if row["proposal"]["epoch"] != auth["epoch"] and row["state"] != "RESTRICTED":
            raise HTTPException(409, "prior authority epoch")
        evidence = facts(oid)
        command = ledger(row)
        last = db.one("""SELECT receipt FROM assessments WHERE oversight_id=? AND receipt IS NOT NULL
                         AND json_extract(receipt,'$.state')='RESTRICTED' ORDER BY rowid DESC LIMIT 1""", (oid,))
        restricted_at = json.loads(last["receipt"])["applied_at"] if last else None
        state, why = assess(evidence, command, row["proposal"], row["state"], now(), restricted_at)
        if auth["state"] == "RESTRICTED" and state != "SUSPENDED":
            state = "RESTRICTED"
        change = state in ("RESTRICTED", "SUSPENDED") and state != auth["state"]
        return record(row, actor, {"reason": redact(body.reason), "finding": why, "state": state,
                                  "evidence": evidence, "ledger": command}, state, auth, change)

    @app.post("/oversight/{oid}/reinstate", status_code=202)
    def reinstate(oid: str, body: Reinstate, request: Request):
        actor = ui.admin(request)
        row = item(oid)
        auth = authority()
        if not body.confirm:
            raise HTTPException(422, "explicit confirmation required")
        if (body.expected_epoch != auth["epoch"] or row["state"] != auth["state"]
                or auth["state"] not in ("RESTRICTED", "SUSPENDED")
                or (ledger(row) or {}).get("status") != "SUCCEEDED"):
            raise HTTPException(409, "unresolved command or authority changed")
        return record(row, actor, {k: redact(v) for k, v in body.model_dump().items()},
                      "NORMAL", auth, True)

    return app
