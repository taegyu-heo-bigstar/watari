"""Read-only local image metadata; the data are declarations, not attestation."""
import json
import re
from pathlib import Path
from watari_common.common import canonical, now
from fastapi import HTTPException

PREFIX = "io.github.taegyu-heo-bigstar.watari."
OCI = "org.opencontainers.image."
LABEL_KEYS = [OCI + k for k in ("version", "revision", "source")] + [
    PREFIX + k for k in ("schema_version", "project", "image_component", "contracts", "dirty")]
ROLES = {
    "ringo": ("ringo", "ringo-gateway", "gateway"),
    "ringo-backend": ("ringo", "ringo-backend", "backend"),
    "misa": ("misa", "misa-runtime", "misa-misa"),
    "eyes": ("misa", "misa-runtime", "shinigami-eyes"),
}
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA = re.compile(r"[0-9a-f]{40}")
IMAGE = re.compile(r"sha256:[0-9a-f]{64}")
CONTRACT = re.compile(r"[a-z][a-z0-9.-]{0,63}")
TTL = 60
MATRIX_PATH = Path(__file__).with_name("compatibility_matrix.json")

def unavailable(reason="IMAGE_UNAVAILABLE"):
    return dict(image_id=None, repo_digests=[], schema_version=None, project=None,
                image_component=None, component=None, version=None, revision=None,
                dirty=None, contracts={}, source=None, metadata_state="UNKNOWN",
                error_code=reason, runtime_version=None, observed_at=now())

def parse_image(raw, kind):
    result = unavailable()
    project, image_component, component = ROLES[kind]
    result["component"] = component
    image_id = raw.get("image_id")
    if not isinstance(image_id, str) or not IMAGE.fullmatch(image_id):
        result.update(metadata_state="INVALID", error_code="INVALID_IMAGE_ID")
        return result
    result["image_id"] = image_id
    # Never emit arbitrary label values. Digests are limited and validated.
    result["repo_digests"] = [d for d in raw.get("repo_digests", [])[:10]
                              if isinstance(d,str) and re.fullmatch(r"[a-zA-Z0-9._:/-]{1,240}@sha256:[0-9a-f]{64}",d)]
    labels = raw.get("labels") or {}
    if not isinstance(labels, dict):
        result.update(metadata_state="INVALID", error_code="INVALID_LABELS")
        return result
    version = labels.get(OCI+"version")
    revision = labels.get(OCI+"revision")
    if version is None and not any(k.startswith(PREFIX) for k in labels):
        result["error_code"] = "LEGACY_IMAGE"
        return result
    if not isinstance(version,str) or len(version)>64 or not VERSION.fullmatch(version):
        result.update(metadata_state="INVALID", error_code="INVALID_VERSION")
        return result
    result["version"] = version
    if revision:
        if not isinstance(revision,str) or not SHA.fullmatch(revision):
            result.update(metadata_state="INVALID", error_code="INVALID_REVISION")
            return result
        result["revision"] = revision
    declared = labels.get(PREFIX+"schema_version")
    if declared is None:
        result.update(metadata_state="PARTIAL",error_code="SCHEMA_NOT_DECLARED")
        return result
    if declared != "1":
        result.update(metadata_state="INVALID",error_code="UNSUPPORTED_SCHEMA")
        return result
    result["schema_version"] = 1
    if (labels.get(PREFIX+"project"),labels.get(PREFIX+"image_component")) != (project,image_component):
        result.update(metadata_state="CONFLICT",error_code="ROLE_IMAGE_MISMATCH")
        return result
    source = "https://github.com/taegyu-heo-bigstar/"+project
    if labels.get(OCI+"source") != source:
        result.update(metadata_state="CONFLICT",error_code="SOURCE_MISMATCH")
        return result
    result.update(project=project,image_component=image_component,source=source)
    try:
        raw_contracts = labels[PREFIX+"contracts"]
        if not isinstance(raw_contracts,str) or len(raw_contracts)>2048:
            raise ValueError
        contracts = json.loads(raw_contracts)
        if not isinstance(contracts,dict) or len(contracts)>16 or any(
            not CONTRACT.fullmatch(k) or not isinstance(v,str) or not re.fullmatch(r"[1-9][0-9]{0,5}",v)
            for k,v in contracts.items()):
            raise ValueError
        dirty = labels[PREFIX+"dirty"]
        if dirty not in ("true","false","unknown") or (dirty=="false" and not revision):
            raise ValueError
    except (KeyError,ValueError,TypeError):
        result.update(metadata_state="INVALID",error_code="INVALID_CONTRACT_METADATA")
        return result
    result.update(contracts=contracts,dirty={"true":True,"false":False,"unknown":None}[dirty],
                  metadata_state="VERIFIED_METADATA" if revision and dirty!="unknown" else "PARTIAL",
                  error_code=None if revision and dirty!="unknown" else "BUILD_PROVENANCE_UNKNOWN")
    return result

class VersionRegistry:
    def __init__(self,runtime):
        self.runtime = runtime
        self.db = runtime.db
        # Packaged, offline, evidence-only matrix. No inferred compatibility entries.
        self.matrix = json.loads(MATRIX_PATH.read_text())["tested"]

    def saved(self,sid):
        row=self.db.one("SELECT * FROM instance_versions WHERE service_id=?",(sid,))
        return json.loads(row["observed"]) if row else None

    def refresh(self,sid):
        with self.runtime.lock:
            row=self.runtime.get(sid)
            prior=self.saved(sid)
            try:
                self.runtime.actual(row)
                raw=self.runtime.adapter.image_metadata(row["docker_id"])
                info=parse_image(raw,row["service_type"])
            except (HTTPException,AttributeError):
                info=unavailable("TARGET_OR_IMAGE_UNAVAILABLE")
            except Exception:
                info=unavailable()
            info.update(service_id=sid,docker_id=row["docker_id"],last_observed=None)
            if row["service_type"]=="ringo":
                info["backend"]=unavailable("BACKEND_NOT_LINKED")
                linked=self.db.one("SELECT backend_id FROM ringo_backend_refs WHERE service_id=?",(sid,))
                if linked and info["image_id"]:
                    try:
                        raw=self.runtime.adapter.ringo_backend_image(row["docker_id"],linked["backend_id"])
                        backend=parse_image(raw,"ringo-backend")
                        backend["docker_id"]=linked["backend_id"]
                        info["backend"]=backend
                        if info["version"] and backend["version"] and (
                            info["version"] != backend["version"] or
                            (info["revision"] and backend["revision"] and info["revision"] != backend["revision"])):
                            info.update(metadata_state="CONFLICT",error_code="RINGO_COMPONENT_DRIFT")
                    except Exception:
                        info["backend"]=unavailable("BACKEND_IDENTITY_OR_IMAGE_UNAVAILABLE")
            if prior and prior["docker_id"]==row["docker_id"]:
                if prior["metadata_state"] == "VERIFIED_METADATA":
                    info["last_observed"]={k:v for k,v in prior.items() if k!="last_observed"}
                else:
                    info["last_observed"]=prior.get("last_observed")
            with self.db.tx() as c:
                c.execute("""INSERT INTO instance_versions(service_id,docker_id,image_id,observed,observed_at)
                             VALUES(?,?,?,?,?) ON CONFLICT(service_id) DO UPDATE SET docker_id=excluded.docker_id,
                             image_id=excluded.image_id,observed=excluded.observed,observed_at=excluded.observed_at""",
                          (sid,row["docker_id"],info["image_id"],canonical(info),info["observed_at"]))
            return self.decorate(info)

    def get(self,sid):
        self.runtime.get(sid)
        info=self.saved(sid)
        if not info or now()-info["observed_at"]>=TTL:
            return self.refresh(sid)
        return self.decorate(info)

    def summary(self,sid):
        data=self.saved(sid)
        if not data:
            return {"metadata_state":"UNKNOWN","version":None}
        return {"version":data.get("version"),"revision":data.get("revision"),"image_id":data.get("image_id"),
                "metadata_state":data["metadata_state"] if now()-data["observed_at"]<TTL else "UNKNOWN",
                "observed_at":data["observed_at"],"stale":now()-data["observed_at"]>=TTL}

    def link_backend(self,sid,docker_id):
        with self.runtime.lock:
            row=self.runtime.get(sid)
            if row["service_type"]!="ringo":
                raise HTTPException(409,"Ringo gateway required")
            self.runtime.actual(row)
            if not re.fullmatch(r"[0-9a-f]{64}", docker_id):
                raise HTTPException(422,"full backend Docker ID required")
            try:
                self.runtime.adapter.ringo_backend_image(row["docker_id"],docker_id)
            except Exception:
                raise HTTPException(409,"backend identity/namespace not verified")
            with self.db.tx() as c:
                c.execute("INSERT INTO ringo_backend_refs VALUES(?,?) ON CONFLICT(service_id) DO UPDATE SET backend_id=excluded.backend_id",(sid,docker_id))
            return self.refresh(sid)

    def compare(self,a,b,name):
        backend = b.get("backend") if b and name == "ringo.rtsp" else None
        peers = (a, b, backend) if name == "ringo.rtsp" else (a, b)
        if any(not x or now()-x.get("observed_at",0)>=TTL or x.get("metadata_state") not in ("PARTIAL","VERIFIED_METADATA") for x in peers):
            return "UNKNOWN", "metadata absent, stale, or invalid"
        declarations = [x["contracts"].get(name) for x in peers]
        if not all(declarations):
            return "UNKNOWN","contract not declared"
        if len(set(declarations)) != 1:
            return "INCOMPATIBLE","declared contract versions differ"
        expected = {
            "contract": name, "version": declarations[0],
            "producer_image": b["image_id"], "producer_revision": b["revision"],
            "consumer_image": a["image_id"], "consumer_revision": a["revision"],
        }
        if backend:
            # The gateway alone does not identify the Ringo media deployment.
            expected.update(backend_image=backend["image_id"], backend_revision=backend["revision"])
        if all(x["metadata_state"] == "VERIFIED_METADATA" and x["dirty"] is False for x in peers):
            for entry in self.matrix:
                if entry.get("evidence") and all(entry.get(k) == v for k, v in expected.items()):
                    return "TESTED_COMPATIBLE", entry["evidence"]
        return "UNKNOWN","matching declarations; actual interoperability not verified"

    def decorate(self,info):
        row=self.runtime.get(info["service_id"])
        checks=[]
        if row["service_type"]=="misa":
            conn=self.db.one("SELECT desired FROM connections WHERE misa_id=?",(info["service_id"],))
            if conn:
                cfg=json.loads(conn["desired"])
                for key,name in (("eyes_id","misa.eyes-http"),("ringo_id","ringo.rtsp")):
                    ref=cfg.get(key)
                    if ref:
                        peer=self.saved(ref)
                        state,reason=self.compare(info,peer,name)
                        checks.append({"peer":ref,"contract":name,"state":state,"reason":reason})
            checks.append({"peer":"kira-task-force","contract":"misa.managed-config",
                           "state":"INCOMPATIBLE" if info.get("contracts",{}).get("misa.managed-config") not in (None,"1") else "UNKNOWN",
                           "reason":"declared version mismatch" if info.get("contracts",{}).get("misa.managed-config") not in (None,"1") else "no tested deployment tuple"})
        state=("INCOMPATIBLE" if any(x["state"]=="INCOMPATIBLE" for x in checks) else
               "TESTED_COMPATIBLE" if checks and all(x["state"]=="TESTED_COMPATIBLE" for x in checks) else "UNKNOWN")
        return {**info,"compatibility":state,"compatibility_checks":checks,
                "compatibility_reason":"warning only; physical connection and security checks remain independent"}
