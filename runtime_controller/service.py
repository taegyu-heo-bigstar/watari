import hmac
import json
import os
import sqlite3
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from typing import Literal

from watari_common.common import DB, authorize, canonical, digest, env_secret, ident, now, sign

SCHEMA = """
CREATE TABLE IF NOT EXISTS instances(
 service_id TEXT PRIMARY KEY, docker_id TEXT UNIQUE NOT NULL, service_type TEXT NOT NULL,
 version INTEGER NOT NULL DEFAULT 1, registration TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS connections(
 misa_id TEXT PRIMARY KEY REFERENCES instances(service_id),
 desired TEXT NOT NULL, verified TEXT, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS commands(
 command_id TEXT PRIMARY KEY, action_id TEXT UNIQUE, target_id TEXT NOT NULL,
 fingerprint TEXT NOT NULL, role TEXT NOT NULL, operation TEXT NOT NULL,
 status TEXT NOT NULL, result TEXT, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS quarantines(
 quarantine_id TEXT PRIMARY KEY, target_id TEXT NOT NULL REFERENCES instances(service_id),
 docker_id TEXT NOT NULL, opened_by TEXT NOT NULL REFERENCES commands(command_id),
 released_by TEXT REFERENCES commands(command_id), networks TEXT NOT NULL DEFAULT '[]',
 opened_at INTEGER NOT NULL, released_at INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_quarantine ON quarantines(target_id) WHERE released_at IS NULL;
CREATE TABLE IF NOT EXISTS audit_logs(
 id INTEGER PRIMARY KEY, command_id TEXT, target_id TEXT, role TEXT, operation TEXT,
 result TEXT, at INTEGER NOT NULL);
"""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Registration(Strict):
    service_id: str
    docker_id: str
    service_type: Literal["ringo", "misa", "eyes"]
    command_id: str


class Command(Strict):
    command_id: str


class Connection(Command):
    ringo_id: str | None = None
    video_url: str | None = None
    eyes_id: str | None = None


class Security(Strict):
    command_id: str
    action_id: str
    target_id: str
    docker_id: str
    registry_version: int
    operation: Literal["quarantine", "disconnect", "release"]
    networks: list[str] = []
    approver: str
    approved_at: int
    expires_at: int
    affected: list[str] = []
    signature: str


class Runtime:
    def __init__(self, path, adapter, signing_key, config_root):
        self.db = DB(path, SCHEMA)
        self.adapter = adapter
        self.signing_key = signing_key
        self.root = Path(config_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        # A crash during a Docker operation is ambiguous; do not replay it.
        with self.db.tx() as c:
            c.execute("UPDATE commands SET status='UNKNOWN' WHERE status='RUNNING'")

    def get(self, sid, active=True):
        row = self.db.one("SELECT * FROM instances WHERE service_id=?", (ident(sid),))
        if not row or (active and row["registration"] != "REGISTERED"):
            raise HTTPException(404, "instance not registered")
        return row

    def actual(self, row):
        try:
            a = self.adapter.inspect(row["docker_id"])
        except Exception:
            raise HTTPException(503, "Docker state unavailable")
        if (a["id"] != row["docker_id"] or not a["managed"] or
            a["service_id"] != row["service_id"] or a["service_type"] != row["service_type"]):
            raise HTTPException(409, "container identity or management label changed")
        return a

    def quarantine(self, sid):
        return self.db.one("SELECT * FROM quarantines WHERE target_id=? AND released_at IS NULL", (sid,))

    def view(self, sid):
        row = self.get(sid)
        try:
            a = self.actual(row)
        except HTTPException:
            a = {"status": "unknown", "health": "unknown", "networks": []}
        return {**row, "actual": a, "quarantined": bool(self.quarantine(sid))}

    def audit(self, c, cid, sid, role, op, result):
        c.execute("INSERT INTO audit_logs(command_id,target_id,role,operation,result,at) VALUES(?,?,?,?,?,?)",
                  (cid, sid, role, op, result, now()))

    def existing(self, cid, fingerprint, role):
        row = self.db.one("SELECT * FROM commands WHERE command_id=?", (ident(cid),))
        if row and (row["fingerprint"] != fingerprint or row["role"] != role):
            raise HTTPException(409, "command id conflict")
        return self.result(row) if row else None

    def result(self, row):
        return {**row, "result": json.loads(row["result"]) if row["result"] else None}

    def begin(self, c, cid, sid, role, op, fp, action_id=None):
        c.execute("INSERT INTO commands VALUES(?,?,?,?,?,?, 'RUNNING',NULL,?)",
                  (cid, action_id, sid, fp, role, op, now()))
        self.audit(c, cid, sid, role, op, "RUNNING")

    def finish(self, cid, sid, role, op, status, result):
        with self.db.tx() as c:
            c.execute("UPDATE commands SET status=?,result=? WHERE command_id=?", (status, canonical(result), cid))
            self.audit(c, cid, sid, role, op, status)
        return self.result(self.db.one("SELECT * FROM commands WHERE command_id=?", (cid,)))

    def register(self, body):
        sid, cid = ident(body["service_id"]), ident(body["command_id"])
        fp = digest(body)
        with self.lock:
            old = self.existing(cid, fp, "core")
            if old:
                return old
            if self.db.one("SELECT 1 FROM instances WHERE service_id=? OR docker_id=?", (sid, body["docker_id"])):
                raise HTTPException(409, "identity already exists; reuse disabled")
            row = {"service_id": sid, "docker_id": body["docker_id"], "service_type": body["service_type"]}
            a = self.actual(row)
            if a["restart_policy"] != "no":
                raise HTTPException(409, "managed container must use restart policy no")
            with self.db.tx() as c:
                self.begin(c, cid, sid, "core", "register", fp)
                c.execute("INSERT INTO instances VALUES(?,?,?,1,'REGISTERED')",
                          (sid, body["docker_id"], body["service_type"]))
            return self.finish(cid, sid, "core", "register", "SUCCEEDED", {"registered": sid})

    def consumers(self, sid):
        rows = self.db.all("SELECT * FROM connections")
        return [r["misa_id"] for r in rows
                if any(sid in (x.get("ringo_id"), x.get("eyes_id"))
                       for x in [json.loads(r["desired"]), json.loads(r["verified"]) if r["verified"] else {}])]

    def regular(self, sid, op, cid):
        sid, cid = ident(sid), ident(cid)
        fp = digest([sid, op, cid])
        with self.lock:
            old = self.existing(cid, fp, "core")
            if old:
                return old
            row = self.get(sid)
            a = self.actual(row)
            if self.quarantine(sid) and op != "stop":
                raise HTTPException(409, "quarantined")
            if op in ("stop", "restart", "unregister"):
                consumers = self.consumers(sid)
                if op == "unregister" and (consumers or self.db.one("SELECT 1 FROM connections WHERE misa_id=? AND status!='DISCONNECTED'", (sid,))):
                    raise HTTPException(409, "connection reference exists")
                if row["service_type"] == "eyes" and any(self.view(x)["actual"]["status"] not in ("exited", "created") for x in consumers):
                    raise HTTPException(409, "active or unknown Eyes consumer")
            if op in ("start", "restart") and row["service_type"] == "misa":
                conn = self.db.one("SELECT * FROM connections WHERE misa_id=?", (sid,))
                if not conn or conn["status"] != "APPLIED":
                    raise HTTPException(409, "verified connection required")
                cfg = json.loads(conn["desired"])
                for ref in (cfg.get("eyes_id"), cfg.get("ringo_id")):
                    if ref and (self.quarantine(ref) or self.view(ref)["actual"]["status"] != "running"):
                        raise HTTPException(409, "dependency unavailable")
            with self.db.tx() as c:
                self.begin(c, cid, sid, "core", op, fp)
            try:
                if op == "unregister":
                    with self.db.tx() as c:
                        c.execute("UPDATE instances SET registration='UNREGISTERED' WHERE service_id=?", (sid,))
                    return self.finish(cid, sid, "core", op, "SUCCEEDED", {"registration": "UNREGISTERED"})
                if not ((op == "start" and a["status"] == "running") or (op == "stop" and a["status"] in ("exited","created"))):
                    self.adapter.operate(row["docker_id"], op)
                verified = self.actual(row)
                expected = ("exited", "created") if op == "stop" else ("running",)
                success = verified["status"] in expected
                if op == "restart":
                    success = success and bool(verified.get("started_at")) and verified.get("started_at") != a.get("started_at")
                return self.finish(cid, sid, "core", op, "SUCCEEDED" if success else "FAILED", verified)
            except Exception:
                return self.finish(cid, sid, "core", op, "UNKNOWN", {"reason": "operation or verification failed"})

    def connection(self, sid, body, remove=False):
        sid, cid = ident(sid), ident(body["command_id"])
        fp = digest([sid, body, remove])
        with self.lock:
            old = self.existing(cid, fp, "core")
            if old:
                return old
            row = self.get(sid)
            if row["service_type"] != "misa" or self.quarantine(sid):
                raise HTTPException(409, "not an available Misa")
            # Opt-in file contract. No arbitrary host paths or arbitrary URL fetches.
            path = self.root / (sid+".json")
            if path.is_symlink() or not path.is_file():
                raise HTTPException(409, "compatible managed configuration file is not provisioned")
            if path.stat().st_size > 65536:
                raise HTTPException(409,"configuration exceeds allowed size")
            previous = path.read_bytes()
            cfg = {} if remove else {k: body[k] for k in ("ringo_id","video_url","eyes_id")}
            if not remove:
                if bool(cfg["ringo_id"]) == bool(cfg["video_url"]) or not cfg["eyes_id"]:
                    raise HTTPException(422, "one source and one Eyes required")
                if cfg["video_url"]:
                    from urllib.parse import urlsplit
                    parsed=urlsplit(cfg["video_url"])
                    if parsed.scheme not in ("rtsp","rtsps") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                        raise HTTPException(422, "use RTSP URI without inline credentials or query")
                for key, typ in (("ringo_id","ringo"),("eyes_id","eyes")):
                    ref = cfg.get(key)
                    if ref and (self.get(ref)["service_type"] != typ or self.quarantine(ref)):
                        raise HTTPException(409, "incompatible dependency")
            a = self.actual(row)
            op = "disconnect" if remove else "connect"
            with self.db.tx() as c:
                self.begin(c, cid, sid, "core", op, fp)
                c.execute("INSERT INTO connections VALUES(?,?,NULL,'PENDING') ON CONFLICT(misa_id) DO UPDATE SET desired=excluded.desired,status='PENDING'", (sid, canonical(cfg)))
            import tempfile
            def write_config(data):
                fd, name = tempfile.mkstemp(prefix=sid+".",dir=self.root)
                try:
                    with os.fdopen(fd,"wb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.chmod(name,0o644)
                    os.replace(name,path)
                finally:
                    if os.path.exists(name):
                        os.unlink(name)
            try:
                if a["status"] == "running":
                    self.adapter.operate(row["docker_id"], "stop")
                if self.actual(row)["status"] not in ("exited","created"):
                    raise RuntimeError("stop unverified")
                # File replacement works with directory mounts, not single-file bind mounts.
                write_config(canonical(cfg).encode())
                if json.loads(path.read_text()) != cfg:
                    raise RuntimeError("configuration verification failed")
                # Actual application confirmation is an optional adapter contract;
                # never claim APPLIED for a file-only change.
                if not remove:
                    self.adapter.operate(row["docker_id"],"start")
                confirmed = remove or (hasattr(self.adapter,"verify_connection") and self.adapter.verify_connection(row["docker_id"],cfg))
                if not confirmed:
                    raise RuntimeError("application connection not verified")
                state = "DISCONNECTED" if remove else ("APPLIED" if confirmed else "UNVERIFIED")
                with self.db.tx() as c:
                    c.execute("UPDATE connections SET verified=?,status=? WHERE misa_id=?",
                              (canonical(cfg) if confirmed else None, state, sid))
                return self.finish(cid, sid, "core", op, "SUCCEEDED" if confirmed else "UNKNOWN", {"connection_status":state})
            except Exception:
                try:
                    self.adapter.operate(row["docker_id"],"stop")
                    if self.actual(row)["status"] in ("exited","created"):
                        write_config(previous)
                except Exception:
                    pass
                with self.db.tx() as c:
                    c.execute("UPDATE connections SET status='FAILED' WHERE misa_id=?", (sid,))
                return self.finish(cid,sid,"core",op,"FAILED",{"reason":"configuration change failed; target left stopped or unknown"})

    def security(self, body):
        claim = {k:v for k,v in body.items() if k != "signature"}
        if not hmac.compare_digest(sign(claim,self.signing_key),body["signature"]):
            raise HTTPException(403,"invalid approval")
        sid, cid = ident(body["target_id"]), ident(body["command_id"])
        ident(body["action_id"])
        fp = digest(claim)
        op = body["operation"]
        with self.lock:
            old = self.existing(cid,fp,"light")
            if old:
                return old
            if body["approved_at"] > now()+5 or body["expires_at"] < now() or body["expires_at"]-body["approved_at"] > 600:
                raise HTTPException(403,"approval expired or invalid")
            row = self.get(sid)
            if row["docker_id"] != body["docker_id"] or row["version"] != body["registry_version"]:
                raise HTTPException(409,"approved target changed")
            actual = self.actual(row)
            if sorted(self.consumers(sid)) != sorted(body["affected"]):
                raise HTTPException(409,"dependent scope changed; reapproval required")
            q = self.quarantine(sid)
            if op == "release" and not q:
                raise HTTPException(409,"no open quarantine")
            if op == "release" and sorted(json.loads(q["networks"])) != sorted(body["networks"]):
                raise HTTPException(409,"recovery scope mismatch")
            if op == "quarantine" and body["networks"]:
                raise HTTPException(422,"quarantine has no network scope")
            if op == "disconnect" and (not body["networks"] or any(n not in actual["networks"] for n in body["networks"])):
                raise HTTPException(409,"approved network not attached")
            for n in body["networks"]:
                network = self.adapter.network(n)
                if network["id"] != n or not network["dedicated"]:
                    raise HTTPException(403,"network not approved for isolation")
            if self.db.one("SELECT 1 FROM commands WHERE action_id=?", (body["action_id"],)):
                raise HTTPException(409,"approval already used")
            with self.db.tx() as c:
                self.begin(c,cid,sid,"light",op,fp,body["action_id"])
                if op != "release":
                    if not q:
                        c.execute("INSERT INTO quarantines(quarantine_id,target_id,docker_id,opened_by,networks,opened_at) VALUES(?,?,?,?,?,?)",
                                  (body["action_id"],sid,row["docker_id"],cid,canonical(body["networks"]),now()))
                    elif op == "disconnect":
                        merged = sorted(set(json.loads(q["networks"])+body["networks"]))
                        c.execute("UPDATE quarantines SET networks=? WHERE quarantine_id=?", (canonical(merged),q["quarantine_id"]))
            try:
                if op == "release":
                    if actual["status"] not in ("exited","created"):
                        raise RuntimeError("target not stopped")
                    for n in body["networks"]:
                        if n not in self.actual(row)["networks"]:
                            self.adapter.reconnect(row["docker_id"],n)
                    observed = self.actual(row)
                    if not set(body["networks"]).issubset(observed["networks"]):
                        raise RuntimeError("reconnect unverified")
                    with self.db.tx() as c:
                        c.execute("UPDATE quarantines SET released_by=?,released_at=? WHERE quarantine_id=?", (cid,now(),q["quarantine_id"]))
                else:
                    if actual["status"] not in ("exited","created"):
                        self.adapter.operate(row["docker_id"],"stop")
                    observed = self.actual(row)
                    if observed["status"] not in ("exited","created"):
                        raise RuntimeError("stop unverified")
                    for n in body["networks"]:
                        if n in observed["networks"]:
                            self.adapter.disconnect(row["docker_id"],n)
                    observed = self.actual(row)
                    if observed["status"] not in ("exited","created") or set(body["networks"]) & set(observed["networks"]):
                        raise RuntimeError("isolation unverified")
                # Record a verified stop transition only; already stopped/created is not a new death.
                if op!="release" and actual["status"] not in ("exited","created") and observed["status"]=="exited":
                    observed={**observed,"death_at":now()}
                return self.finish(cid,sid,"light",op,"SUCCEEDED",observed)
            except Exception:
                return self.finish(cid,sid,"light",op,"UNKNOWN",{"reason":"security operation or verification failed; quarantine retained"})


def create_app(runtime, tokens):
    app = FastAPI(title="Kira Task Force",version="0.0.1")
    def auth(req, roles):
        return authorize(req,tokens,roles)

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.get("/instances")
    def instances(request:Request):
        auth(request,("core","light","ryuzaki"))
        return [runtime.view(x["service_id"]) for x in runtime.db.all("SELECT service_id FROM instances WHERE registration='REGISTERED'")]

    @app.get("/instances/{sid}")
    def instance(sid:str,request:Request):
        auth(request,("core","light","ryuzaki"))
        return runtime.view(sid)

    @app.post("/instances")
    def register(body:Registration,request:Request):
        auth(request,("core",))
        return runtime.register(body.model_dump())

    @app.post("/instances/{sid}/{op}")
    def control(sid:str,op:Literal["start","stop","restart","unregister"],body:Command,request:Request):
        auth(request,("core",))
        return runtime.regular(sid,op,body.command_id)

    @app.get("/connections")
    def connections(request:Request):
        auth(request,("core","light"))
        return runtime.db.all("SELECT * FROM connections")

    @app.put("/connections/{sid}")
    def connect(sid:str,body:Connection,request:Request):
        auth(request,("core",))
        return runtime.connection(sid,body.model_dump())

    @app.delete("/connections/{sid}")
    def disconnect(sid:str,body:Command,request:Request):
        auth(request,("core",))
        return runtime.connection(sid,body.model_dump(),True)

    @app.get("/observations/{sid}")
    def observations(sid:str,request:Request):
        auth(request,("core","light","ryuzaki"))
        row=runtime.get(sid)
        runtime.actual(row)
        try:
            return runtime.adapter.observe(row["docker_id"])
        except Exception:
            raise HTTPException(503,"observation unavailable")

    @app.get("/commands/{cid}")
    def command(cid:str,request:Request):
        role=auth(request,("core","light"))
        row=runtime.db.one("SELECT * FROM commands WHERE command_id=?",(ident(cid),))
        if not row or (role=="light" and row["role"]!="light"):
            raise HTTPException(404,"command not found")
        return runtime.result(row)

    @app.get("/quarantines")
    def quarantines(request:Request):
        auth(request,("core","light"))
        return runtime.db.all("SELECT * FROM quarantines")

    @app.post("/security/{op}")
    def security(op:Literal["quarantine","disconnect","release"],body:Security,request:Request):
        auth(request,("light",))
        if op!=body.operation:
            raise HTTPException(422,"operation mismatch")
        return runtime.security(body.model_dump())

    return app
