from watari_common.version import VERSION, metadata
from watari_common.web import WebSessions
import json
import threading
from uuid import uuid4
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from watari_common.common import DB, authorize, digest, ident, now, canonical, redact

SCHEMA = """
CREATE TABLE IF NOT EXISTS eyes_models(eyes_id TEXT PRIMARY KEY, model TEXT, observed_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS models(id TEXT, version TEXT, path TEXT, sha256 TEXT, PRIMARY KEY(id,version));
CREATE TABLE IF NOT EXISTS analysis_events(event_id TEXT PRIMARY KEY, camera_id TEXT NOT NULL, fingerprint TEXT NOT NULL, summary TEXT NOT NULL, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, operation TEXT NOT NULL, result TEXT NOT NULL, at INTEGER NOT NULL);
"""

def create_app(path,runtime,tokens,model_root="/models", *, optional=False):
    app=FastAPI(title="Watari Core",version=VERSION)
    db=DB(path,SCHEMA)
    lock=threading.RLock()
    root=Path(model_root).resolve()
    ui=WebSessions(app,"core",tokens["admin"])
    if optional:
        from .services_ui import install
        install(app, ui, runtime, tokens)

    def admin(req):
        return ui.admin(req)

    if optional:
        from .discovery import install as install_discovery
        install_discovery(app, admin, runtime)

    @app.get("/version")
    def version(request:Request):
        admin(request)
        return metadata("watari-core")

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.get("/readiness")
    def readiness():
        try:
            db.one("SELECT 1 AS ok")
            return runtime.call("GET","/readiness")
        except Exception:
            raise HTTPException(503,"Core not ready")

    @app.post("/instances/{sid}/reconcile")
    def reconcile(sid:str,body:dict,request:Request):
        admin(request)
        return runtime.call("POST",f"/instances/{ident(sid)}/reconcile",body)

    @app.get("/instances/{sid}/observations")
    def observations(sid:str,request:Request):
        admin(request)
        return runtime.call("GET",f"/observations/{ident(sid)}")

    @app.get("/eyes/{sid}/metrics")
    def eyes_metrics(sid:str,request:Request):
        admin(request)
        sid=ident(sid)
        result=runtime.call("GET",f"/eyes/{sid}/metrics")
        if result.get("status")=="OBSERVED":
            with db.tx() as c:
                c.execute("INSERT OR REPLACE INTO eyes_models VALUES(?,?,?)",(sid,result["model"],result["observed_at"]))
        result["last_observed_model"]=db.one("SELECT * FROM eyes_models WHERE eyes_id=?",(sid,))
        return result

    @app.get("/instances")
    def instances(request:Request):
        admin(request)
        return runtime.call("GET","/instances")

    @app.get("/instances/{sid}")
    def instance(sid:str,request:Request):
        admin(request)
        return runtime.call("GET","/instances/"+ident(sid))

    @app.get("/instances/{sid}/version")
    def instance_version(sid:str,request:Request):
        admin(request)
        return runtime.call("GET",f"/instances/{ident(sid)}/version")

    @app.post("/instances/{sid}/version/refresh")
    def refresh_version(sid:str,request:Request):
        admin(request)
        return runtime.call("POST",f"/instances/{ident(sid)}/version/refresh")

    @app.put("/instances/{sid}/version/backend")
    def link_backend(sid:str,body:dict,request:Request):
        admin(request)
        return runtime.call("PUT",f"/instances/{ident(sid)}/version/backend",body)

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
        try:
            records=runtime.call("GET","/audit/runtime")
            runtime_status="AVAILABLE"
        except HTTPException:
            records=[]
            runtime_status="UNKNOWN"
        return {"data":db.all("SELECT * FROM audit ORDER BY id DESC LIMIT 1000"),"runtime":records,"runtime_status":runtime_status}

    return app
