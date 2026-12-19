from watari_common.version import VERSION, metadata
from watari_common.llm import Provider
from fastapi import FastAPI, Request, HTTPException
from watari_common.common import authorize, digest, now, ident


class LocalModelPlanner(Provider):
    """Compatibility constructor for the original Ollama planner."""
    def __init__(self, url, model, transport=None):
        super().__init__("ollama", model, url=url, transport=transport, timeout=5)


class Investigator:
    """Bounded, read-only investigation. Neither planner can issue runtime mutations."""
    def __init__(self,runtime,light,planner=None,outbox=None):
        self.runtime=runtime
        self.light=light
        self.planner=planner or self.default_planner
        self.outbox=outbox

    @staticmethod
    def default_planner(state,observations):
        if not observations:
            return "observe" if state["actual"]["status"] in ("running","unknown","restarting","dead") else "finish"
        return "finish"

    def investigate(self,sid, *, automatic=False):
        sid=ident(sid)
        state=self.runtime.call("GET","/instances/"+sid)
        observations=[]
        model_report=False
        use_model = isinstance(self.planner, Provider)
        fallback = False
        for _ in range(3):
            planner = self.planner
            if automatic and use_model:
                # Periodic healthy polling stays local, including the first sample.
                actual = state["actual"]
                suspicious = (actual["status"] in ("dead", "restarting", "unknown")
                              or actual.get("health") == "unhealthy"
                              or (observations and (observations[-1].get("process_count") or 0) > 50))
                if not suspicious:
                    planner = self.default_planner
            try:
                selected = self.default_planner(state, observations) if fallback else planner(state, observations)
            except HTTPException as exc:
                if not automatic or exc.status_code not in (429, 503):
                    raise
                fallback = True
                selected = self.default_planner(state, observations)
            if selected=="finish":
                break
            if selected=="report":
                model_report=True
                break
            if selected!="observe":
                raise HTTPException(422,"planner requested a prohibited tool")
            try:
                observations.append(self.runtime.call("GET","/observations/"+sid))
            except HTTPException as exc:
                if exc.status_code!=503:
                    raise
                break
        last=observations[-1] if observations else {}
        abnormal=state["actual"]["status"] in ("dead","restarting","unknown") or state["actual"].get("health")=="unhealthy" or (last.get("process_count") or 0)>50
        if not abnormal and not model_report:
            return {"target_id":sid,"report":None,"observations":len(observations),"model_fallback":fallback}
        event={
               "target_id":sid,"docker_id":state["docker_id"],"severity":"medium" if abnormal else "low",
               "evidence":f"State={state['actual']['status']}; process_count={last.get('process_count')}; planner_requested_report={model_report}",
               "uncertainty":"Anomaly or planner suspicion is not proof of intrusion. Baseline and operator review required."}
        event["event_id"]=digest(["ryuzaki",event,now()//300])
        if self.outbox:
            self.outbox.enqueue(event)
            report=self.outbox.flush().get(event["event_id"])
            return {"target_id":sid,"report":report,"observations":len(observations),"model_fallback":fallback,
                    "queued_reports":self.outbox.pending()}
        report=self.light.call("POST","/reports",event)
        return {"target_id":sid,"report":report,"observations":len(observations),"model_fallback":fallback}

def create_app(investigator,token,rules,reviews=None):
    app=FastAPI(title="Ryuzaki",version=VERSION)
    @app.get("/internal/summary")
    def summary(request: Request):
        import json
        authorize(request, {"runtime": investigator.runtime.token}, ("runtime",))
        reports = []
        pending = 0
        saturated = False
        for outbox, origin in ((rules.outbox, "rule"),(investigator.outbox, "agent")):
            if not outbox:
                continue
            count = outbox.pending()
            pending += count
            saturated |= count >= outbox.max_pending
            for row in outbox.db.all(f"SELECT * FROM {outbox.table} ORDER BY rowid DESC LIMIT 10"):
                payload = json.loads(row["payload"])
                reports.append({"origin":origin, "target":payload.get("target_id"),
                                "severity":payload.get("severity"), "at":row["created_at"],
                                "delivery":["pending","delivered","local"][row["delivered"]]})
        recent = reviews.db.one("SELECT status,checked_at,summary FROM review_runs ORDER BY rowid DESC LIMIT 1") if reviews else None
        if recent and recent["summary"]:
            data = json.loads(recent.pop("summary"))
            recent.update({k:data.get(k) for k in ("priority","focus","added","updated","removed")})
        return {"reports":sorted(reports,key=lambda r:r["at"],reverse=True)[:10],
                "pending":pending,"saturated":saturated,"review":recent,"scheduled":bool(reviews and reviews.enabled)}

    @app.get("/llm/usage")
    def usage(request: Request):
        authorize(request, {"admin": token}, ("admin",))
        planner = investigator.planner
        return planner.usage() if isinstance(planner, Provider) else {"provider": "heuristic"}

    if reviews:
        reviews.routes(app, token)

    @app.get("/version")
    def version(request:Request):
        authorize(request,{"admin":token},("admin",))
        return metadata("ryuzaki")

    @app.get("/health")
    def health():
        return {"status":"ok","planner":getattr(investigator.planner, "name", "bounded heuristic")}
    @app.get("/readiness")
    def readiness():
        try:
            rules.db.one("SELECT 1 AS ok")
            return investigator.runtime.call("GET","/readiness")
        except Exception:
            raise HTTPException(503,"Ryuzaki not ready")

    @app.post("/investigate/{sid}")
    def investigate(sid:str,request:Request):
        authorize(request,{"admin":token},("admin",))
        return investigator.investigate(sid)
    @app.post("/monitor/poll")
    def rule_poll(request:Request):
        authorize(request,{"admin":token},("admin",))
        return rules.poll()
    return app
