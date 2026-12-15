import json
import threading
from uuid import uuid4
from typing import Literal
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from watari_common.common import DB, authorize, canonical, digest, ident, now, sign, redact

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents(id TEXT PRIMARY KEY,target_id TEXT NOT NULL,docker_id TEXT NOT NULL,state TEXT NOT NULL,opened_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS threats(event_id TEXT PRIMARY KEY,incident_id TEXT NOT NULL REFERENCES incidents(id),source TEXT NOT NULL,fingerprint TEXT NOT NULL,payload TEXT NOT NULL,received_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS actions(action_id TEXT PRIMARY KEY,incident_id TEXT NOT NULL REFERENCES incidents(id),command_id TEXT UNIQUE NOT NULL,operation TEXT NOT NULL,scope TEXT NOT NULL,approval TEXT NOT NULL,claim TEXT,result TEXT,created_at INTEGER NOT NULL);
"""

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

def create_app(path,runtime,tokens,signing_key):
    if len(set(tokens.values()))!=len(tokens):
        raise ValueError("Light role tokens must differ")
    app=FastAPI(title="Light",version="0.0.1")
    db=DB(path,SCHEMA)
    lock=threading.RLock()
    def admin(req):
        authorize(req,tokens,("admin",))

    def action(aid):
        row=db.one("SELECT * FROM actions WHERE action_id=?",(ident(aid),))
        if not row:
            raise HTTPException(404,"action not found")
        return row

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.post("/threats")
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
            existing=c.execute("SELECT * FROM threats WHERE event_id=?",(b["event_id"],)).fetchone()
            if existing:
                if existing["fingerprint"]!=fp:
                    raise HTTPException(409,"report id conflict")
                return {"incident_id":existing["incident_id"]}
            old=c.execute("SELECT id FROM incidents WHERE target_id=? AND docker_id=? AND state!='CLOSED'",(b["target_id"],b["docker_id"])).fetchone()
            iid=old[0] if old else uuid4().hex
            if not old:
                c.execute("INSERT INTO incidents VALUES(?,?,?,'OPEN',?)",(iid,b["target_id"],b["docker_id"],now()))
            c.execute("INSERT INTO threats VALUES(?,?,?,?,?,?)",(b["event_id"],iid,role,fp,canonical(b),now()))
        return {"incident_id":iid}

    @app.get("/incidents")
    def incidents(request:Request):
        admin(request)
        return db.all("SELECT * FROM incidents ORDER BY opened_at DESC")

    @app.get("/incidents/{iid}")
    def incident(iid:str,request:Request):
        admin(request)
        row=db.one("SELECT * FROM incidents WHERE id=?",(ident(iid),))
        if not row:
            raise HTTPException(404,"incident not found")
        return {"incident":row,"reports":db.all("SELECT * FROM threats WHERE incident_id=?",(iid,)),
                "actions":db.all("SELECT action_id,operation,approval,result FROM actions WHERE incident_id=?",(iid,))}

    @app.post("/incidents/{iid}/actions")
    def propose(iid:str,body:Proposal,request:Request):
        admin(request)
        row=db.one("SELECT * FROM incidents WHERE id=?",(ident(iid),))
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
        scope={**body.model_dump(),"target_id":row["target_id"],"docker_id":row["docker_id"],
               "registry_version":target["version"],"affected":sorted(set(affected))}
        aid,cid=uuid4().hex,uuid4().hex
        with db.tx() as c:
            c.execute("INSERT INTO actions VALUES(?,?,?,?,?,'PENDING',NULL,NULL,?)",
                      (aid,iid,cid,body.operation,canonical(scope),now()))
        return {"action_id":aid,"scope":scope,"approval":"PENDING"}

    @app.post("/actions/{aid}/approve")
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
                c.execute("UPDATE actions SET approval='APPROVED',claim=? WHERE action_id=?",(canonical(claim),aid))
            return {"action_id":aid,"approval":"APPROVED","expires_at":t+300}

    @app.post("/actions/{aid}/reject")
    def reject(aid:str,request:Request):
        admin(request)
        with lock,db.tx() as c:
            if c.execute("UPDATE actions SET approval='REJECTED' WHERE action_id=? AND approval='PENDING'",(ident(aid),)).rowcount!=1:
                raise HTTPException(409,"not pending")
        return {"approval":"REJECTED"}

    @app.post("/actions/{aid}/execute")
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
                c.execute("UPDATE actions SET result=? WHERE action_id=?",(canonical(result),aid))
                if result["status"]=="SUCCEEDED":
                    c.execute("UPDATE incidents SET state=? WHERE id=?",
                              ("RECOVERY_REVIEW" if row["operation"]=="release" else "CONTAINED",row["incident_id"]))
            return result

    @app.get("/actions/{aid}")
    def get_action(aid:str,request:Request):
        admin(request)
        row=action(aid)
        row.pop("claim")
        return row

    return app
