import httpx
import pytest
from fastapi import HTTPException
from ryuzaki.service import LocalModelPlanner,Investigator

def test_model_uses_only_structured_observation_and_rejects_action():
    def respond(req):
        assert b"secret" not in req.content
        assert req.url.path=="/api/generate"
        return httpx.Response(200,json={"response":'{"action":"kill"}'})
    planner=LocalModelPlanner("http://ollama:11434","fixture",httpx.MockTransport(respond))
    with pytest.raises(HTTPException) as err:
        planner({"actual":{"status":"running","health":"ok","raw":"secret"}},[{"process_count":1,"raw":"secret"}])
    assert err.value.status_code==503

def test_model_planner_action():
    planner=LocalModelPlanner("http://ollama:11434","fixture",httpx.MockTransport(
        lambda req:httpx.Response(200,json={"response":'{"action":"report"}'})))
    assert planner({"actual":{"status":"running"}},[])=="report"

def test_public_model_url_refused():
    with pytest.raises(ValueError):
        LocalModelPlanner("https://example.com","fixture")
