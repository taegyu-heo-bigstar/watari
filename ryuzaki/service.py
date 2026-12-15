from fastapi import FastAPI, Request, HTTPException
from watari_common.common import authorize, digest, now, ident

class Investigator:
    """Bounded, read-only investigation. Pluggable local planner, no external AI by default."""
    def __init__(self,runtime,light,planner=None):
        self.runtime=runtime
        self.light=light
        self.planner=planner or self.default_planner

    @staticmethod
    def default_planner(state,observations):
        if not observations:
            return "observe" if state["actual"]["status"] in ("running","unknown","restarting","dead") else "finish"
        return "finish"

    def investigate(self,sid):
        sid=ident(sid)
        state=self.runtime.call("GET","/instances/"+sid)
        observations=[]
        for _ in range(3):
            selected=self.planner(state,observations)
            if selected=="finish":
                break
            if selected!="observe":
                raise HTTPException(422,"planner requested a prohibited tool")
            observations.append(self.runtime.call("GET","/observations/"+sid))
        last=observations[-1] if observations else {}
        abnormal=state["actual"]["status"] in ("dead","restarting","unknown") or (last.get("process_count") or 0)>50
        if not abnormal:
            return {"target_id":sid,"report":None,"observations":len(observations)}
        event={"event_id":digest([state["docker_id"],state["actual"]["status"],now()//300]),
               "target_id":sid,"docker_id":state["docker_id"],"severity":"medium",
               "evidence":f"State={state['actual']['status']}; process_count={last.get('process_count')}",
               "uncertainty":"Anomaly is not proof of intrusion. Baseline and operator review required."}
        # Namespace separately from fixed-rule reports.
        event["event_id"]=digest(["ryuzaki",event["event_id"]])
        report=self.light.call("POST","/threats",event)
        return {"target_id":sid,"report":report,"observations":len(observations)}

def create_app(investigator,token):
    app=FastAPI(title="Ryuzaki",version="0.0.1")
    @app.get("/health")
    def health():
        return {"status":"ok","planner":"bounded heuristic (not LLM)"}
    @app.post("/investigate/{sid}")
    def investigate(sid:str,request:Request):
        authorize(request,{"admin":token},("admin",))
        return investigator.investigate(sid)
    return app
