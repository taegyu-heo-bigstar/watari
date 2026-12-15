import json
import threading
from uuid import uuid4
from typing import Literal
from fastapi import FastAPI, HTTPException, Request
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

def create_app(path,runtime,tokens,signing_key):
    if len(set(tokens.values()))!=len(tokens):
        raise ValueError("Light role tokens must differ")
    app=FastAPI(title="Light",version="0.0.1")
    db=initialize(path)
    lock=threading.RLock()
    def admin(req):
        authorize(req,tokens,("admin",))

    def action(aid):
        row=db.one("SELECT * FROM death_note WHERE entry_id=?",(ident(aid),))
        if not row:
            raise HTTPException(404,"action not found")
        return row

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.post("/reports")
    @app.post("/threats",deprecated=True)
    def report(body:Report,request:Request):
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
        return {"case_id":iid,"incident_id":iid}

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
        return {"case":row,"incident":row,"reports":db.all("SELECT *,report_id AS event_id,case_id AS incident_id FROM reports WHERE case_id=?",(iid,)),
                "death_note":entries,"actions":entries}

    @app.post("/cases/{iid}/death-note")
    @app.post("/incidents/{iid}/actions",deprecated=True)
    def propose(iid:str,body:Proposal,request:Request):
        admin(request)
        row=db.one("SELECT *,case_id AS id FROM cases WHERE case_id=?",(ident(iid),))
        if not row:
            raise HTTPException(404,"incident not found")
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
        scope={**body.model_dump(exclude={"cause_of_death","reason"}),"target_id":row["target_id"],"docker_id":row["docker_id"],
               "registry_version":target["version"],"affected":sorted(set(affected))}
        aid,cid=uuid4().hex,uuid4().hex
        with db.tx() as c:
            c.execute("""INSERT INTO death_note(entry_id,case_id,command_id,written_by,victim_id,victim_docker_id,
                      operation,reason,cause_of_death,scope,approval,written_at)
                      VALUES(?,?,?,?,?,?,?,?,?, ?,'PENDING',?)""",
                      (aid,iid,cid,"light-admin",row["target_id"],row["docker_id"],body.operation,reason,cause,canonical(scope),now()))
        return {"entry_id":aid,"action_id":aid,"scope":scope,"approval":"PENDING","reason":reason,"cause_of_death":cause}

    @app.post("/death-note/{aid}/approve")
    @app.post("/actions/{aid}/approve",deprecated=True)
    def approve(aid:str,body:dict,request:Request):
        admin(request)
        if body.get("confirm") is not True:
            raise HTTPException(422,"explicit confirmation required")
        with lock:
            row=action(aid)
            if row["approval"]!="PENDING":
                raise HTTPException(409,"not pending")
            scope=json.loads(row["scope"])
            t=now()
            claim={"command_id":row["command_id"],"action_id":aid,"target_id":scope["target_id"],
                   "docker_id":scope["docker_id"],"registry_version":scope["registry_version"],
                   "operation":scope["operation"],"networks":scope["networks"],
                   "approver":"light-admin","approved_at":t,"expires_at":t+300,"affected":scope["affected"]}
            claim["signature"]=sign(claim,signing_key)
            with db.tx() as c:
                c.execute("UPDATE death_note SET approval='APPROVED',claim=?,approved_by=?,approved_at=? WHERE entry_id=?",(canonical(claim),"light-admin",t,aid))
            return {"action_id":aid,"approval":"APPROVED","expires_at":t+300}

    @app.post("/death-note/{aid}/reject")
    @app.post("/actions/{aid}/reject",deprecated=True)
    def reject(aid:str,request:Request):
        admin(request)
        with lock,db.tx() as c:
            if c.execute("UPDATE death_note SET approval='REJECTED' WHERE entry_id=? AND approval='PENDING'",(ident(aid),)).rowcount!=1:
                raise HTTPException(409,"not pending")
        return {"approval":"REJECTED"}

    @app.post("/death-note/{aid}/execute")
    @app.post("/actions/{aid}/execute",deprecated=True)
    def execute(aid:str,request:Request):
        admin(request)
        with lock:
            row=action(aid)
            if row["approval"]!="APPROVED":
                raise HTTPException(409,"approval required")
            claim=json.loads(row["claim"])
            try:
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
        return {**row,"action_id":row["entry_id"],"incident_id":row["case_id"],"created_at":row["written_at"]}

    return app
