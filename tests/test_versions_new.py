import json
from fastapi.testclient import TestClient
from runtime_controller.versions import PREFIX, OCI, parse_image
from runtime_controller.service import Runtime, create_app
from test_runtime import Fake,KEY,TOKENS,auth,register
from watari_common.version import metadata,VERSION

def raw(project="misa",component="misa-runtime",revision="b"*40,version="0.0.1",contracts=None):
    return {"image_id":"sha256:"+"a"*64,"repo_digests":[],
            "labels":{OCI+"version":version,OCI+"revision":revision,OCI+"source":"https://github.com/taegyu-heo-bigstar/"+project,
                      PREFIX+"schema_version":"1",PREFIX+"project":project,PREFIX+"image_component":component,
                      PREFIX+"contracts":json.dumps(contracts or {"misa.eyes-http":"1","misa.managed-config":"1"}),
                      PREFIX+"dirty":"false"}}

class Images(Fake):
    def __init__(self):
        super().__init__()
        self.images={}
    def image_metadata(self,did):
        return self.images[did]

def test_metadata_variants():
    good=parse_image(raw(),"misa")
    assert good["version"]=="0.0.1" and good["metadata_state"]=="VERIFIED_METADATA"
    other=parse_image(raw(revision="c"*40),"misa")
    assert other["version"]==good["version"] and other["revision"]!=good["revision"]
    assert parse_image(raw(version="xx"),"misa")["metadata_state"]=="INVALID"
    assert parse_image(raw(),"ringo")["metadata_state"]=="CONFLICT"
    legacy=raw();legacy["labels"]={}
    assert parse_image(legacy,"eyes")["metadata_state"]=="UNKNOWN"
    assert parse_image(raw(),"eyes")["component"]=="shinigami-eyes"

def test_registry_persists_last_good_and_permissions(tmp_path):
    fake=Images()
    runtime=Runtime(tmp_path/"runtime.db",fake,KEY,tmp_path/"config")
    c=TestClient(create_app(runtime,TOKENS))
    did=register(c,fake,"m","misa")
    fake.images[did]=raw()
    assert c.post("/instances/m/version/refresh",headers=auth("ryuzaki")).status_code==403
    good=c.post("/instances/m/version/refresh",headers=auth("core")).json()
    assert good["version"]=="0.0.1" and good["compatibility"]=="UNKNOWN"
    assert c.get("/instances/m/version",headers=auth("light")).json()["image_id"]==good["image_id"]
    assert c.get("/instances/m",headers=auth("core")).json()["version"]==1
    fake.images.clear()
    bad=c.post("/instances/m/version/refresh",headers=auth("core")).json()
    assert bad["metadata_state"]=="UNKNOWN" and bad["last_observed"]["image_id"]==good["image_id"]
    restored=Runtime(tmp_path/"runtime.db",fake,KEY,tmp_path/"config")
    assert restored.versions.saved("m")["last_observed"]["version"]=="0.0.1"

def test_contract_mismatch_and_unverified_tuple(tmp_path):
    fake=Images();rt=Runtime(tmp_path/"runtime.db",fake,KEY,tmp_path/"c")
    a=parse_image(raw(),"misa")
    b=parse_image(raw(contracts={"misa.eyes-http":"2"}),"eyes")
    assert rt.versions.compare(a,b,"misa.eyes-http")[0]=="INCOMPATIBLE"
    assert rt.versions.compare(a,a,"misa.eyes-http")[0]=="UNKNOWN"
    assert metadata("kira-task-force")["version"]==VERSION


def test_ringo_compatibility_includes_linked_backend(tmp_path):
    rt = Runtime(tmp_path/"runtime.db", Images(), KEY, tmp_path/"c")
    contract = {"ringo.rtsp":"1"}
    misa = parse_image(raw(contracts=contract), "misa")
    gateway = parse_image(raw("ringo", "ringo-gateway", contracts=contract), "ringo")
    backend = parse_image(raw("ringo", "ringo-backend", contracts=contract), "ringo-backend")
    backend["image_id"] = "sha256:" + "c"*64
    check = lambda: rt.versions.compare(misa, gateway, "ringo.rtsp")[0]
    evidence = dict(contract="ringo.rtsp", version="1", evidence="test fixture",
                    producer_image=gateway["image_id"], producer_revision=gateway["revision"],
                    consumer_image=misa["image_id"], consumer_revision=misa["revision"])
    rt.versions.matrix = [evidence]
    assert check() == "UNKNOWN"
    gateway["backend"] = backend
    assert check() == "UNKNOWN"
    evidence.update(backend_image=backend["image_id"], backend_revision=backend["revision"])
    assert check() == "TESTED_COMPATIBLE"
    backend["dirty"] = True
    assert check() == "UNKNOWN"
    backend["dirty"] = False
    backend["contracts"] = {"ringo.rtsp":"2"}
    assert check() == "INCOMPATIBLE"
    backend["contracts"] = {}
    assert check() == "UNKNOWN"
    backend["contracts"] = contract
    backend["observed_at"] = 0
    assert check() == "UNKNOWN"
