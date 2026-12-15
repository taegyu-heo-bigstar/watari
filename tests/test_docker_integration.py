import os
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from runtime_controller.service import Runtime,create_app
from runtime_controller.docker_adapter import DockerRuntime
from test_runtime import KEY,TOKENS,auth,claim

@pytest.mark.skipif(os.getenv("WATARI_REAL_DOCKER_TEST")!="1",reason="explicit disposable Docker test required")
def test_real_docker_lifecycle(tmp_path):
    import docker
    client=docker.from_env(timeout=10)
    sid="watari-test-"+uuid4().hex[:12]
    obj=client.containers.run("alpine:3.20",["sleep","120"],detach=True,
        labels={"watari.managed":"true","watari.service_id":sid,"watari.service_type":"ringo"},
        restart_policy={"Name":"no"},network_disabled=True)
    try:
        r=Runtime(tmp_path/"runtime.db",DockerRuntime(client),KEY,tmp_path/"configs")
        c=TestClient(create_app(r,TOKENS))
        res=c.post("/instances",headers=auth("core"),json={"service_id":sid,"docker_id":obj.id,"service_type":"ringo","command_id":"reg"})
        assert res.status_code==200,res.text
        res=c.post("/security/quarantine",headers=auth("light"),json=claim(sid,obj.id))
        assert res.json()["status"]=="SUCCEEDED",res.text
        obj.reload()
        assert obj.status=="exited"
        assert c.post(f"/instances/{sid}/start",headers=auth("core"),json={"command_id":"start"}).status_code==409
    finally:
        obj.remove(force=True)
