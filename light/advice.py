"""Non-authorizing Light recommendations, isolated from approval and dispatch."""
import json

from fastapi import BackgroundTasks, HTTPException, Request, Response

from watari_common.common import authorize, canonical, digest, ident, now
from watari_common.llm import safe_telemetry
from watari_common.reviews import ReviewSummary


class Advice:
    def __init__(self, app, db, admin, tokens, provider):
        self.db, self.provider = db, provider
        with db.tx() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS security_reviews(
                review_id TEXT PRIMARY KEY, fingerprint TEXT, summary TEXT, received_at INTEGER);
            CREATE TABLE IF NOT EXISTS recommendations(
                kind TEXT, reference TEXT, method TEXT, model TEXT, assessment TEXT, created_at INTEGER,
                PRIMARY KEY(kind,reference));
            """)

        @app.get("/llm/usage")
        def usage(request: Request):
            admin(request)
            return provider.usage() if provider else {"provider": "heuristic"}

        @app.post("/security-reviews", status_code=201)
        def receive(body: ReviewSummary, request: Request, response: Response, tasks: BackgroundTasks):
            authorize(request, tokens, ("ryuzaki_agent",))
            data = body.model_dump()
            fp = digest(data)
            with db.tx() as c:
                added = c.execute("INSERT OR IGNORE INTO security_reviews VALUES(?,?,?,?)",
                                  (body.review_id, fp, canonical(data), now())).rowcount
                if not added:
                    if c.execute("SELECT fingerprint FROM security_reviews WHERE review_id=?",
                                 (body.review_id,)).fetchone()[0] != fp:
                        raise HTTPException(409, "review conflict")
                    response.status_code = 200
            if added:
                facts = {k: data[k] for k in ("priority", "focus", "added", "updated", "removed",
                                              "inventory_changed", "unknown_versions", "unhealthy")}
                tasks.add_task(self.assess, "review", body.review_id, facts, body.priority != "routine")
            return {"review_id": body.review_id}

        @app.get("/security-reviews")
        def reviews(request: Request):
            admin(request)
            rows = db.all("""SELECT summary FROM security_reviews ORDER BY rowid DESC LIMIT 100""")
            return [self.with_advice(json.loads(row["summary"])) for row in rows]

        @app.get("/cases/{iid}/advice")
        def advice(iid: str, request: Request):
            admin(request)
            if not db.one("SELECT 1 FROM cases WHERE case_id=?", (ident(iid),)):
                raise HTTPException(404, "case not found")
            return self.for_case(iid)

    def with_advice(self, summary):
        row = self.db.one("SELECT * FROM recommendations WHERE kind='review' AND reference=?",
                          (summary["review_id"],))
        if row:
            row["assessment"] = json.loads(row["assessment"])
        return {**summary, "advice": row}

    def for_case(self, iid):
        rows = self.db.all("""SELECT r.report_id,a.method,a.model,a.assessment,a.created_at
                  FROM reports r LEFT JOIN recommendations a ON a.reference=r.report_id AND a.kind='incident'
                  WHERE r.case_id=? ORDER BY r.rowid DESC""", (iid,))

        for row in rows:
            if row["assessment"]:
                row["assessment"] = json.loads(row["assessment"])
        return rows

    def incident(self, event, role, target):
        # No identifiers, raw text, container labels, configuration, camera data or model-generated prompts.
        facts = {"severity": event["severity"], "source": role,
                 "quarantined": bool(target.get("quarantined")),
                 "recovery_required": bool(target.get("recovery_required")),
                 **safe_telemetry(target.get("actual") or {})}
        self.assess("incident", event["event_id"], facts, True)

    def assess(self, kind, reference, facts, use_model):
        urgent = facts.get("severity") in ("high", "critical") or facts.get("priority") == "urgent"
        assessment = {"priority": "urgent" if urgent else facts.get("priority", "review"),
                      "recommendation": ("operator_review" if urgent else
                                         "review_maintenance" if kind == "review" else "request_evidence"),
                      "impact": "unknown"}
        method, model = "heuristic", None
        if self.provider and use_model:
            model = self.provider.model
            try:
                assessment = self.provider.complete("advise", facts)
                method = self.provider.name
            except HTTPException:
                method = "fallback"
        with self.db.tx() as c:
            c.execute("INSERT OR IGNORE INTO recommendations VALUES(?,?,?,?,?,?)",
                      (kind, reference, method, model, canonical(assessment), now()))
