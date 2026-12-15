import json
import threading
from uuid import uuid4
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from watari_common.common import DB, authorize, digest, ident, now, canonical, redact

SCHEMA = """
CREATE TABLE IF NOT EXISTS models(id TEXT, version TEXT, path TEXT, sha256 TEXT, PRIMARY KEY(id,version));
CREATE TABLE IF NOT EXISTS analysis_events(event_id TEXT PRIMARY KEY, camera_id TEXT NOT NULL, fingerprint TEXT NOT NULL, summary TEXT NOT NULL, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, operation TEXT NOT NULL, result TEXT NOT NULL, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS pending_reports(event_id TEXT PRIMARY KEY, payload TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0);
"""

def create_app(path,runtime,light,tokens,model_root="/models"):
    app=FastAPI(title="Watari Core",version="0.0.1")
    db=DB(path,SCHEMA)
    lock=threading.RLock()
    root=Path(model_root).resolve()
    def admin(req):
        return authorize(req,tokens,("admin",))

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.get("/instances")
    def instances(request:Request):
        admin(request)
        return runtime.call("GET","/instances")

    @app.get("/instances/{sid}")
    def instance(sid:str,request:Request):
        admin(request)
        return runtime.call("GET","/instances/"+ident(sid))

    @app.post("/instances")
    def register(body:dict,request:Request):
        admin(request)
        return runtime.call("POST","/instances",body)

    @app.post("/instances/{sid}/{op}")
    def operate(sid:str,op:str,body:dict,request:Request):
        admin(request)
        if op not in ("start","stop","restart","unregister"):
            raise HTTPException(422,"unsupported operation")
        return runtime.call("POST",f"/instances/{ident(sid)}/{op}",body)

    @app.delete("/instances/{sid}")
    def unregister(sid:str,body:dict,request:Request):
        admin(request)
        return runtime.call("POST",f"/instances/{ident(sid)}/unregister",body)

    @app.get("/connections")
    def connections(request:Request):
        admin(request)
        return runtime.call("GET","/connections")

    @app.put("/connections/{sid}")
    def connect(sid:str,body:dict,request:Request):
        admin(request)
        return runtime.call("PUT","/connections/"+ident(sid),body)

    @app.delete("/connections/{sid}")
    def disconnect(sid:str,body:dict,request:Request):
        admin(request)
        return runtime.call("DELETE","/connections/"+ident(sid),body)

    @app.get("/commands/{cid}")
    def command(cid:str,request:Request):
        admin(request)
        return runtime.call("GET","/commands/"+ident(cid))

    @app.get("/quarantines")
    def quarantines(request:Request):
        admin(request)
        return runtime.call("GET","/quarantines")

    @app.get("/models")
    def models(request:Request):
        admin(request)
        return db.all("SELECT * FROM models")

    @app.post("/models")
    def model(body:dict,request:Request):
        admin(request)
        mid,version=ident(body.get("id")),ident(body.get("version"))
        file=(root/str(body.get("path",""))).resolve()
        if not file.is_relative_to(root) or not file.is_file():
            raise HTTPException(422,"model must be an existing file under model root")
        import hashlib
        with file.open("rb") as stream:
            sha=hashlib.file_digest(stream,"sha256").hexdigest()
        if body.get("sha256") and body["sha256"]!=sha:
            raise HTTPException(409,"hash mismatch")
        with db.tx() as c:
            if c.execute("SELECT 1 FROM models WHERE id=? AND version=?",(mid,version)).fetchone():
                raise HTTPException(409,"model version already exists")
            c.execute("INSERT INTO models VALUES(?,?,?,?)",(mid,version,str(file.relative_to(root)),sha))
        return {"id":mid,"version":version,"sha256":sha}

    @app.post("/events/analysis")
    def analysis(body:dict,request:Request):
        authorize(request,tokens,("misa",))
        eid=ident(body.get("event_id"))
        camera=ident(body.get("camera_id"))
        summary=body.get("summary")
        if not isinstance(summary,str) or len(summary)>2048:
            raise HTTPException(422,"invalid summary")
        fp=digest(body)
        with lock,db.tx() as c:
            existing=c.execute("SELECT fingerprint FROM analysis_events WHERE event_id=?",(eid,)).fetchone()
            if existing and existing[0]!=fp:
                raise HTTPException(409,"event id conflict")
            if not existing:
                c.execute("INSERT INTO analysis_events VALUES(?,?,?,?,?)",(eid,camera,fp,redact(summary),now()))
        return {"event_id":eid}

    @app.get("/events/analysis")
    def events(request:Request):
        admin(request)
        return db.all("SELECT * FROM analysis_events ORDER BY at DESC LIMIT 1000")

    @app.post("/events/analysis/delete")
    def delete_events(body:dict,request:Request):
        admin(request)
        camera=body.get("camera_id")
        if camera is not None:
            ident(camera)
        elif body.get("all") is not True:
            raise HTTPException(422,"explicit scope required")
        where,args=(" WHERE camera_id=?",(camera,)) if camera else ("",())
        with lock,db.tx() as c:
            count=c.execute("SELECT count(*) FROM analysis_events"+where,args).fetchone()[0]
            if body.get("confirm") is not True:
                return {"count":count,"scope":camera or "all"}
            if type(body.get("expected_count")) is not int or body["expected_count"]!=count:
                raise HTTPException(409,"count changed; reconfirm")
            c.execute("DELETE FROM analysis_events"+where,args)
            c.execute("INSERT INTO audit(operation,result,at) VALUES(?,?,?)",
                      ("analysis_delete",canonical({"scope":camera or "all","count":count}),now()))
        return {"deleted":count}

    @app.get("/audit")
    def audit(request:Request):
        admin(request)
        return {"data":db.all("SELECT * FROM audit ORDER BY id DESC LIMIT 1000")}

    def poll():
        # Fixed rules over structured observations only. No arbitrary shell or raw logs.
        for row in runtime.call("GET","/instances"):
            if row["quarantined"]:
                continue
            status=row["actual"]["status"]
            if status not in ("dead","restarting","unknown"):
                continue
            event={"event_id":digest([row["docker_id"],status,now()//300]),
                   "target_id":row["service_id"],"docker_id":row["docker_id"],
                   "severity":"medium","evidence":f"Observed status: {status}",
                   "uncertainty":"May be an ordinary operational failure; investigate."}
            with db.tx() as c:
                c.execute("INSERT OR IGNORE INTO pending_reports(event_id,payload) VALUES(?,?)",
                          (event["event_id"],canonical(event)))
        for p in db.all("SELECT * FROM pending_reports WHERE delivered=0 LIMIT 50"):
            try:
                light.call("POST","/threats",json.loads(p["payload"]))
            except HTTPException:
                continue
            with db.tx() as c:
                c.execute("UPDATE pending_reports SET delivered=1 WHERE event_id=?",(p["event_id"],))
        return {"ok":True}

    @app.post("/monitor/poll")
    def monitor(request:Request):
        admin(request)
        return poll()

    app.state.poll=poll
    return app
