"""Validation and denial tests for the preview-only Vercel bridge.
No deployment credentials, network requests or production project changes.
"""
import hashlib
import json
import pytest
from fastapi.testclient import TestClient
from app import app
from elliot.preview_service import digest, check_files

client=TestClient(app)
FILES={"index.html":"<h1>Hi</h1>","main.js":"console.log('hi')","styles.css":"body{}"}
TOKEN="local-test-value-not-a-real-token"

def payload(**changes):
    body={"project":"elliot-preview-test","token":TOKEN,"approved":True,"files":FILES,
      "approved_digest":digest(FILES)}
    body.update(changes)
    return body

def test_digest_matches_browser_canonical_order():
    expected=hashlib.sha256(json.dumps(sorted(FILES.items()),separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    assert digest(FILES)==expected

@pytest.mark.parametrize("bad",[
    {"approved":False},
    {"approved_digest":"0"*64},
    {"project":"Invalid Project"},
    {"files":{"index.html":"only"}},
    {"files":{**FILES,"../evil.js":"alert(1)"}},
    {"files":{**FILES,"foo//bar.js":"alert(1)"}},
    {"files":{**FILES,"big.js":"x"*251000}},
])
def test_invalid_deploy_never_calls_provider(monkeypatch,bad):
    def network_disabled(*args,**kwargs):
        raise AssertionError("External deployment call on rejected payload")
    monkeypatch.setattr("elliot.preview_service.httpx.AsyncClient",network_disabled)
    response=client.post("/api/public/forge/preview",json=payload(**bad))
    assert response.status_code in (403,409,413,422),response.text

def test_approved_deploy_requires_existing_project(monkeypatch):
    class FakeResponse:
        status_code=404
    class FakeClient:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
        async def get(self,url,**kwargs):
            assert url.startswith("https://api.vercel.com/v9/projects/")
            return FakeResponse()
        async def post(self,*args,**kwargs):
            raise AssertionError("Must not deploy to nonexistent project")
    monkeypatch.setattr("elliot.preview_service.httpx.AsyncClient",FakeClient)
    response=client.post("/api/public/forge/preview",json=payload())
    assert response.status_code==422

def test_preview_payload_never_production(monkeypatch):
    events=[]
    class FakeResponse:
        status_code=200
        def json(self):return {"id":"dpl_1234567890abcdef","readyState":"QUEUED","url":"test-abc.vercel.app"}
    class FakeClient:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
        async def get(self,url,**kwargs):
            events.append(("get",url,kwargs))
            return FakeResponse()
        async def post(self,url,**kwargs):
            assert url=="https://api.vercel.com/v13/deployments"
            assert kwargs["json"]["target"]=="preview"
            assert kwargs["json"]["name"]=="elliot-preview-test"
            assert {x["file"] for x in kwargs["json"]["files"]}==set(FILES)
            assert "Authorization" in kwargs["headers"]
            events.append(("post",url,kwargs))
            return FakeResponse()
    monkeypatch.setattr("elliot.preview_service.httpx.AsyncClient",FakeClient)
    r=client.post("/api/public/forge/preview",json=payload())
    assert r.status_code==200,r.text
    assert r.json()["target"]=="preview"
    assert len(events)==2

def test_status_never_dereferences_external_host(monkeypatch):
    r=client.post("/api/public/forge/preview/status",json={
       "token":TOKEN,"deployment_id":"https://attacker.example/path"})
    assert r.status_code==422

def test_large_preview_goes_through_middleware(monkeypatch):
    class FakeResponse:status_code=404
    class FakeClient:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
        async def get(self,*args,**kwargs):return FakeResponse()
        async def post(self,*args,**kwargs):raise AssertionError("No deployment")
    monkeypatch.setattr("elliot.preview_service.httpx.AsyncClient",FakeClient)
    files={**FILES,"README.md":"r"*65000}
    r=client.post("/api/public/forge/preview",json=payload(files=files,approved_digest=digest(files)))
    assert r.status_code==422,r.text
