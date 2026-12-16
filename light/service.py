from watari_common.version import VERSION, metadata
from watari_common.web import WebSessions
import json
import threading
from uuid import uuid4
from typing import Literal
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from .advice import Advice
from pydantic import BaseModel, ConfigDict, Field
from light.storage import initialize
from watari_common.common import authorize, canonical, digest, ident, now, sign, redact

class Report(BaseModel):
    model_config=ConfigDict(extra="forbid")
    event_id:str
    target_id:str
    docker_id:str
    severity:Literal["low","medium","high","critical"]
    evidence:str=Field(min_length=1,max_length=2048)
    uncertainty:str=Field(min_length=1,max_length=1024)

class Proposal(BaseModel):
    model_config=ConfigDict(extra="forbid")
    operation:Literal["quarantine","disconnect","release"]
    networks:list[str]=Field(default_factory=list,max_length=8)
    recovery_reason:str|None=Field(default=None,max_length=1024)
    reason:str|None=Field(default=None,min_length=1,max_length=1024)
    cause_of_death:str|None=Field(default=None,min_length=1,max_length=64)

def create_app(path,runtime,tokens,signing_key,mikami=None,provider=None):
    if len(set(tokens.values()))!=len(tokens):
        raise ValueError("Light role tokens must differ")
    app=FastAPI(title="Light",version=VERSION)
    db=initialize(path)
    lock=threading.RLock()
    ui=WebSessions(app,"light",tokens["admin"])
    def admin(req):
        return ui.admin(req)

    def policy():
        row=db.one("SELECT * FROM policy_versions ORDER BY policy_version DESC LIMIT 1")
        return {**row,"body":json.loads(row["body"])}

    def action(aid):
        row=db.one("SELECT * FROM death_note WHERE entry_id=?",(ident(aid),))
        if not row:
            raise HTTPException(404,"action not found")
        return row

    advisory = Advice(app, db, admin, tokens, provider)
    governed = None
    if mikami is not None:
        from .governance import Governance
        governed = Governance(app, db, runtime, mikami, tokens, admin, action, policy, lock)
        ui.governed = True

    @app.get("/version")
    def version(request:Request):
        admin(request)
        return metadata("light")

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.get("/readiness")
    def readiness():
        try:
            db.one("SELECT 1 AS ok")
            return runtime.call("GET","/readiness")
        except Exception:
            raise HTTPException(503,"Light not ready")

    @app.get("/policies")
    def policies(request:Request):
        admin(request)
        return db.all("SELECT * FROM policy_versions ORDER BY policy_version DESC")

    @app.post("/policies")
    def new_policy(body:dict,request:Request):
        actor=admin(request)
        ops=body.get("allowed_operations")
        seconds=body.get("approval_seconds")
        reason=body.get("reason")
        if not isinstance(ops,list) or not ops or "release" not in ops or any(x not in ("quarantine","disconnect","release") for x in ops) or len(set(ops))!=len(ops) or type(seconds) is not int or not 1<=seconds<=300 or not isinstance(reason,str) or not 1<=len(reason)<=1024:
            raise HTTPException(422,"invalid policy; approval always mandatory")
        with lock,db.tx() as c:
            version=c.execute("SELECT MAX(policy_version) FROM policy_versions").fetchone()[0]+1
            c.execute("INSERT INTO policy_versions VALUES(?,?,?,?,?)",(version,canonical({"allowed_operations":sorted(ops),"approval_seconds":seconds}),actor,redact(reason),now()))
        return policy()

    @app.post("/cases/{iid}/close")
    def close_case(iid:str,body:dict,request:Request):
        actor=admin(request)
        reason=body.get("reason")
        if body.get("confirm") is not True or not isinstance(reason,str) or not 1<=len(reason)<=1024:
            raise HTTPException(422,"explicit confirmed recovery review required")
        with lock:
            row=db.one("SELECT * FROM cases WHERE case_id=?",(ident(iid),))
            if not row or row["state"]!="RECOVERY_REVIEW":
                raise HTTPException(409,"case not in recovery review")
            target=runtime.call("GET","/instances/"+row["target_id"])
            if target["docker_id"]!=row["docker_id"] or target["quarantined"] or target.get("recovery_required"):
                raise HTTPException(409,"recovery not verified")
            with db.tx() as c:
                if c.execute("SELECT 1 FROM death_note WHERE case_id=? AND (approval='PENDING' OR (approval='APPROVED' AND result IS NULL))",(iid,)).fetchone():
                    raise HTTPException(409,"unresolved action")
                c.execute("INSERT INTO case_closures VALUES(?,?,?,?)",(iid,actor,redact(reason),now()))
                c.execute("UPDATE cases SET state='CLOSED' WHERE case_id=?",(iid,))
        return {"case_id":iid,"state":"CLOSED"}

    @app.post("/reports")
    @app.post("/threats",deprecated=True)
    def report(body:Report,request:Request,tasks:BackgroundTasks):
        role=authorize(request,tokens,("ryuzaki_rule","ryuzaki_agent"))
        b=body.model_dump()
        ident(b["event_id"]); ident(b["target_id"])
        fp=digest([role,b])
        target=runtime.call("GET","/instances/"+b["target_id"])
        if target["docker_id"]!=b["docker_id"]:
            raise HTTPException(409,"target identity changed")
        b["evidence"]=redact(b["evidence"])
        b["uncertainty"]=redact(b["uncertainty"])
        with lock,db.tx() as c:
            existing=c.execute("SELECT * FROM reports WHERE report_id=?",(b["event_id"],)).fetchone()
            if existing:
                if existing["fingerprint"]!=fp:
                    raise HTTPException(409,"report id conflict")
                return {"case_id":existing["case_id"],"incident_id":existing["case_id"]}
            old=c.execute("SELECT case_id FROM cases WHERE target_id=? AND docker_id=? AND state!='CLOSED'",(b["target_id"],b["docker_id"])).fetchone()
            iid=old[0] if old else uuid4().hex
            if not old:
                c.execute("INSERT INTO cases VALUES(?,?,?,'OPEN',?)",(iid,b["target_id"],b["docker_id"],now()))
            c.execute("INSERT INTO reports VALUES(?,?,?,?,?,?)",(b["event_id"],iid,role,fp,canonical(b),now()))
        result = {"case_id":iid,"incident_id":iid}
        if governed:
            result["autonomy"] = governed.evaluate(b, target)
        tasks.add_task(advisory.incident, b, role, target)
        return result

    @app.get("/cases")
    @app.get("/incidents",deprecated=True)
    def incidents(request:Request):
        admin(request)
        return db.all("SELECT *,case_id AS id FROM cases ORDER BY opened_at DESC")

    @app.get("/cases/{iid}")
    @app.get("/incidents/{iid}",deprecated=True)
    def incident(iid:str,request:Request):
        admin(request)
        row=db.one("SELECT *,case_id AS id FROM cases WHERE case_id=?",(ident(iid),))
        if not row:
            raise HTTPException(404,"incident not found")
        entries=db.all("SELECT entry_id,entry_id AS action_id,operation,approval,result,cause_of_death,death_at FROM death_note WHERE case_id=?",(iid,))
        row["closure"]=db.one("SELECT * FROM case_closures WHERE case_id=?",(iid,))
        return {"case":row,"incident":row,"reports":db.all("SELECT *,report_id AS event_id,case_id AS incident_id FROM reports WHERE case_id=?",(iid,)),
                "death_note":entries,"actions":entries,"advice":advisory.for_case(iid)}

    @app.post("/cases/{iid}/death-note")
    @app.post("/incidents/{iid}/actions",deprecated=True)
    def propose(iid:str,body:Proposal,request:Request):
        actor=admin(request)
        current=policy()
        if body.operation not in current["body"]["allowed_operations"]:
            raise HTTPException(403,"operation not allowed by policy")
        row=db.one("SELECT *,case_id AS id FROM cases WHERE case_id=?",(ident(iid),))
        if not row:
            raise HTTPException(404,"incident not found")
        if row["state"]=="CLOSED":
            raise HTTPException(409,"case closed")
        target=runtime.call("GET","/instances/"+row["target_id"])
        if target["docker_id"]!=row["docker_id"]:
            raise HTTPException(409,"target changed")
        if body.operation=="release" and (not body.recovery_reason or not target["quarantined"]):
            raise HTTPException(422,"recovery reason and open quarantine required")
        if body.operation=="quarantine" and body.networks:
            raise HTTPException(422,"unexpected network scope")
        if body.operation=="disconnect" and not body.networks:
            raise HTTPException(422,"network scope required")
        if len(set(body.networks))!=len(body.networks):
            raise HTTPException(422,"duplicate networks")
        for net in body.networks:
            ident(net)
        # Display the exact dependent services to the approver; runtime rechecks identity.
        connections=runtime.call("GET","/connections")
        affected=[]
        for con in connections:
            for field in ("desired","verified"):
                cfg=json.loads(con[field]) if con.get(field) else {}
                if row["target_id"] in (cfg.get("ringo_id"),cfg.get("eyes_id")):
                    affected.append(con["misa_id"])
        if body.operation=="release" and body.cause_of_death is not None:
            raise HTTPException(422,"release does not have a cause of death")
        cause=None if body.operation=="release" else (body.cause_of_death or "heart_attack")
        reason=redact(body.reason or body.recovery_reason or "not_specified")
        scope={**body.model_dump(exclude={"cause_of_death","reason","recovery_reason"}),"target_id":row["target_id"],"docker_id":row["docker_id"],
               "registry_version":target["version"],"affected":sorted(set(affected))}
        aid,cid=uuid4().hex,uuid4().hex
        with lock,db.tx() as c:
            if c.execute("SELECT state FROM cases WHERE case_id=?",(iid,)).fetchone()[0]=="CLOSED":
                raise HTTPException(409,"case closed")
            if c.execute("SELECT MAX(policy_version) FROM policy_versions").fetchone()[0]!=current["policy_version"]:
                raise HTTPException(409,"policy changed; re-propose")
            c.execute("""INSERT INTO death_note(entry_id,case_id,command_id,written_by,victim_id,victim_docker_id,
                      operation,reason,cause_of_death,scope,approval,written_at)
                      VALUES(?,?,?,?,?,?,?,?,?, ?,'PENDING',?)""",
                      (aid,iid,cid,actor,row["target_id"],row["docker_id"],body.operation,reason,cause,canonical(scope),now()))
            c.execute("INSERT INTO death_note_policy VALUES(?,?,?)",(aid,current["policy_version"],canonical(current["body"])))
            if governed:
                governed.capture(c, aid, iid, body)
        result = {"policy_version":current["policy_version"],"entry_id":aid,"action_id":aid,"scope":scope,"approval":"PENDING","reason":reason,"cause_of_death":cause}

        if governed:
            result["review"] = governed.forward(aid)
        return result

    @app.post("/death-note/{aid}/approve")
    @app.post("/actions/{aid}/approve",deprecated=True)
    def approve(aid:str,body:dict,request:Request):
        actor=admin(request)
        if governed:
            raise HTTPException(403, "Mikami confirmation required")
        if body.get("confirm") is not True:
            raise HTTPException(422,"explicit confirmation required")
        with lock:
            row=action(aid)
            if row["approval"]!="PENDING":
                raise HTTPException(409,"not pending")
            snap=db.one("SELECT * FROM death_note_policy WHERE entry_id=?",(aid,))
            if not snap or snap["policy_version"]!=policy()["policy_version"]:
                raise HTTPException(409,"policy changed or unknown; reject and re-propose")
            scope=json.loads(row["scope"])
            duration=json.loads(snap["snapshot"])["approval_seconds"]
            t=now()
            claim={"command_id":row["command_id"],"action_id":aid,"target_id":scope["target_id"],
                   "docker_id":scope["docker_id"],"registry_version":scope["registry_version"],
                   "operation":scope["operation"],"networks":scope["networks"],
                   "approver":actor,"approved_at":t,"expires_at":t+duration,"affected":scope["affected"]}
            claim["signature"]=sign(claim,signing_key)
            with db.tx() as c:
                c.execute("UPDATE death_note SET approval='APPROVED',claim=?,approved_by=?,approved_at=? WHERE entry_id=?",(canonical(claim),actor,t,aid))
                c.execute("INSERT INTO decision_audit(entry_id,actor,decision,at) VALUES(?,?,?,?)",(aid,actor,"APPROVED",t))
            return {"action_id":aid,"approval":"APPROVED","expires_at":t+duration}

    @app.post("/death-note/{aid}/reject")
    @app.post("/actions/{aid}/reject",deprecated=True)
    def reject(aid:str,request:Request):
        actor=admin(request)
        if governed:
            raise HTTPException(403, "Mikami confirmation required")
        with lock,db.tx() as c:
            if c.execute("UPDATE death_note SET approval='REJECTED' WHERE entry_id=? AND approval='PENDING'",(ident(aid),)).rowcount!=1:
                raise HTTPException(409,"not pending")
            c.execute("INSERT INTO decision_audit(entry_id,actor,decision,at) VALUES(?,?,?,?)",(aid,actor,"REJECTED",now()))
        return {"approval":"REJECTED"}

    @app.post("/death-note/{aid}/execute")
    @app.post("/actions/{aid}/execute",deprecated=True)
    def execute(aid:str,request:Request):
        actor=admin(request)
        if governed:
            raise HTTPException(403, "Mikami confirmation required")
        with lock:
            row=action(aid)
            if row["approval"]!="APPROVED":
                raise HTTPException(409,"approval required")
            claim=json.loads(row["claim"])
            if row["result"]:
                cached=json.loads(row["result"])
                if cached.get("status") in ("SUCCEEDED","FAILED","UNKNOWN"):
                    return cached
            snap=db.one("SELECT * FROM death_note_policy WHERE entry_id=?",(aid,))
            try:
                if claim.get("expires_at",0)<=now() or not snap or snap["policy_version"]!=policy()["policy_version"]:
                    try:
                        result=runtime.call("GET","/commands/"+row["command_id"])
                    except HTTPException:
                        raise HTTPException(409,"approval expired or policy changed; no new dispatch")
                else:
                    result=runtime.call("POST","/security/"+row["operation"],claim)
            except HTTPException as exc:
                # The request may have been received. Query the fixed command ID.
                if exc.status_code!=503:
                    raise
                try:
                    result=runtime.call("GET","/commands/"+row["command_id"])
                except HTTPException:
                    raise HTTPException(503,"execution unknown; check command status")
            with db.tx() as c:
                c.execute("INSERT INTO decision_audit(entry_id,actor,decision,at) VALUES(?,?,?,?)",(aid,actor,"EXECUTION_"+result["status"],now()))
                observed=result.get("result") or {}
                death_at=observed.get("death_at") if row["operation"]!="release" and result["status"]=="SUCCEEDED" and observed.get("status")=="exited" else None
                c.execute("UPDATE death_note SET result=?,executed_at=COALESCE(executed_at,?),death_at=COALESCE(death_at,?) WHERE entry_id=?",
                          (canonical(result),result.get("created_at"),death_at,aid))
                if result["status"]=="SUCCEEDED":
                    c.execute("UPDATE cases SET state=? WHERE case_id=?",
                              ("RECOVERY_REVIEW" if row["operation"]=="release" else "CONTAINED",row["case_id"]))
            return result

    @app.get("/death-note/{aid}")
    @app.get("/actions/{aid}",deprecated=True)
    def get_action(aid:str,request:Request):
        admin(request)
        row=action(aid)
        row.pop("claim")
        row["policy"]=db.one("SELECT * FROM death_note_policy WHERE entry_id=?",(aid,))
        return {**row,"action_id":row["entry_id"],"incident_id":row["case_id"],"created_at":row["written_at"]}

    return app
