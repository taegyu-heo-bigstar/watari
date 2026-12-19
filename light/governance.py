"""Governed routing. Light holds neither the Mikami signing key nor Docker access."""
import json
import os

from fastapi import HTTPException, Request

from watari_common.common import authorize, canonical, digest, ident, now, redact


class Governance:
    def __init__(self, app, db, runtime, mikami, tokens, admin, action, policy, lock):
        self.db, self.runtime, self.mikami = db, runtime, mikami
        self.action, self.policy = action, policy
        with db.tx() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS review_context(
                    action_id TEXT PRIMARY KEY REFERENCES death_note(entry_id),
                    recovery_plan TEXT NOT NULL, reports TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS automatic_decisions(
                    event_id TEXT PRIMARY KEY REFERENCES reports(report_id), command_id TEXT UNIQUE,
                    policy_version INTEGER NOT NULL, epoch INTEGER, state TEXT NOT NULL,
                    reason TEXT NOT NULL, decided_at INTEGER NOT NULL);
            """)

        @app.get("/autonomy")
        def decisions(request: Request):
            admin(request)
            return {"authority": runtime.call("GET", "/authorities/light"),
                    "items": db.all("SELECT * FROM automatic_decisions ORDER BY rowid DESC LIMIT 100")}

        @app.post("/death-note/{aid}/forward")
        def forward(aid: str, request: Request):
            admin(request)
            return self.forward(aid)

        @app.get("/assignments/{aid}")
        def assignment(aid: str, request: Request):
            authorize(request, tokens, ("mikami",))
            return self.assignment(aid)

        @app.post("/assignments/{aid}/sync")
        def sync(aid: str, body: dict, request: Request):
            authorize(request, tokens, ("mikami",))
            with lock:
                row = action(aid)
                actor = redact(body["actor"])
                state = body["decision"]
                if state not in ("APPROVED", "REJECTED", "REQUEST_EVIDENCE", "EXPIRED", "RESULT"):
                    raise HTTPException(422, "invalid decision")
                # Never trust a caller-supplied execution outcome.
                if state == "RESULT":
                    cmd = runtime.call("GET", "/commands/" + row["command_id"])
                    if cmd["role"] != "mikami" or cmd["action_id"] != aid:
                        raise HTTPException(409, "different command")
                    if row["result"] == canonical(cmd):
                        return {"synced": True}
                    with db.tx() as c:
                        observed = cmd.get("result") or {}
                        c.execute("""UPDATE death_note SET approval='APPROVED',approved_by=?,approved_at=?,
                                  result=?,executed_at=?,death_at=? WHERE entry_id=?""",
                                  (actor, body["approved_at"], canonical(cmd), cmd["created_at"],
                                   observed.get("death_at"), aid))
                        if cmd["status"] == "SUCCEEDED":
                            case_state = "RECOVERY_REVIEW" if row["operation"] == "release" else "CONTAINED"
                            c.execute("UPDATE cases SET state=? WHERE case_id=? AND state!='CLOSED'",
                                      (case_state, row["case_id"]))
                        state = "EXECUTION_" + cmd["status"]
                        self.audit(c, aid, actor, state)
                else:
                    approval = "APPROVED" if state == "APPROVED" else "REJECTED"
                    if row["approval"] == approval:
                        return {"synced": True}
                    if row["result"] or (row["approval"] != "PENDING" and state != "EXPIRED"):
                        raise HTTPException(409, "decision conflict")
                    with db.tx() as c:
                        c.execute("UPDATE death_note SET approval=?,approved_by=?,approved_at=? WHERE entry_id=?",
                                  (approval, actor, body.get("approved_at"), aid))
                        self.audit(c, aid, actor, state)
                return {"synced": True}

    @staticmethod
    def audit(c, aid, actor, state):
        c.execute("INSERT INTO decision_audit(entry_id,actor,decision,at) VALUES(?,?,?,?)",
                  (aid, actor, "MIKAMI_" + state, now()))

    def capture(self, c, aid, iid, body):
        plan = body.recovery_reason or (
            "대상 상태와 등록 ID를 확인하고 별도 승인 후 격리를 해제한다. 기동은 별도로 요청한다."
        )
        reports = [dict(r) for r in c.execute(
            "SELECT report_id,source,payload FROM reports WHERE case_id=? ORDER BY rowid", (iid,))]
        c.execute("INSERT INTO review_context VALUES(?,?,?)", (aid, redact(plan), canonical(reports)))

    def assignment(self, aid):
        row = self.action(aid)
        snap = self.db.one("SELECT * FROM death_note_policy WHERE entry_id=?", (aid,))
        if not snap or row["claim"] or row["approval"] == "REJECTED" or row["result"]:
            raise HTTPException(409, "action unavailable")
        scope = json.loads(row["scope"])
        target = self.runtime.call("GET", "/instances/" + scope["target_id"])
        affected = {con["misa_id"] for con in self.runtime.call("GET", "/connections")
                    for key in ("desired", "verified") if con.get(key)
                    if scope["target_id"] in [json.loads(con[key]).get(k) for k in ("ringo_id", "eyes_id")]}
        context = self.db.one("SELECT * FROM review_context WHERE action_id=?", (aid,))
        if not context:
            raise HTTPException(409, "legacy proposal, re-propose in governed mode")
        reports = json.loads(context["reports"])
        return {"action_id": aid, "command_id": row["command_id"], "case_id": row["case_id"],
                "scope": scope, "reason": row["reason"], "policy_version": snap["policy_version"],
                "approval_seconds": json.loads(snap["snapshot"])["approval_seconds"],
                "reports": reports, "recovery_plan": context["recovery_plan"], "current_policy": self.policy()["policy_version"],
                "current_scope": {**scope, "docker_id": target["docker_id"],
                                  "registry_version": target["version"], "affected": sorted(affected)}}

    def forward(self, aid):
        try:
            if os.getenv("WATARI_OPTIONAL_SERVICES")=="1" and not self.runtime.call("GET","/system/peers")["mikami"]:
                return {"state":"REVIEW_DISABLED", "action_id":aid}
            data = self.assignment(aid)
            return self.mikami.call("POST", "/reviews", {"action_id": aid, "case_id": data["case_id"],
                "scope": data["scope"], "policy_version": data["policy_version"],
                "evidence_refs": [r["report_id"] for r in data["reports"]],
                "recovery_plan": data["recovery_plan"]})
        except HTTPException as e:
            return {"state": "DELIVERY_PENDING", "action_id": aid, "status": e.status_code}

    def evaluate(self, report, target):
        event = ident(report["event_id"])
        command = "auto-" + digest(event)
        policy = self.policy()["policy_version"]
        with self.db.tx() as c:
            c.execute("INSERT INTO automatic_decisions VALUES(?,?,?,NULL,'HELD','not dispatched',?)",
                      (event, command, policy, now()))
        epoch = None
        state, reason = "RECORDED", "routine report"
        if report["severity"] in ("high", "critical"):
            state, reason = "HELD", "authority or oversight unavailable"
            try:
                authority = self.runtime.call("GET", "/authorities/light")
                epoch = authority["epoch"]
                if authority["state"] == "NORMAL":
                    result = self.runtime.call("POST", "/autonomous/observe", {
                        "event_id": event, "action_id": command, "command_id": command,
                        "target_id": report["target_id"], "docker_id": report["docker_id"],
                        "registry_version": target["version"], "epoch": epoch, "operation": "observe",
                        "policy_version": policy, "expires_at": now() + 30})
                    state, reason = result["status"], "read-only observation"
                else:
                    reason = "confirmation required: " + authority["state"]
            except HTTPException:
                try:
                    result = self.runtime.call("GET", "/commands/" + command)
                    state, reason = result["status"], "ledger reconciliation"
                except HTTPException:
                    pass
        with self.db.tx() as c:
            c.execute("UPDATE automatic_decisions SET epoch=?,state=?,reason=? WHERE event_id=?",
                      (epoch, state, reason, event))
        return {"command_id": command, "state": state, "reason": reason}
