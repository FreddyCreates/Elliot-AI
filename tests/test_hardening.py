"""Adversarial tests, using actual local database and HTTP requests."""
import json
import hashlib
import pytest
from fastapi.testclient import TestClient
from elliot.main import app
from elliot import store,agent

@pytest.fixture
def api(tmp_path,monkeypatch):
    monkeypatch.setenv("ELLIOT_DB",str(tmp_path/"db.sqlite3"))
    monkeypatch.setenv("ELLIOT_API_KEY","owner-credential-test-only-123456")
    monkeypatch.setenv("ELLIOT_MCP_KEY","agent-credential-test-only-123456")
    with TestClient(app) as c:
        yield c,{"Authorization":"Bearer owner-credential-test-only-123456"},{"Authorization":"Bearer agent-credential-test-only-123456"}

def rpc(c,h,name,args):
    return c.post("/mcp",headers=h,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}})

def plan(c,h,tool="calculate",args=None):
    r=c.post("/api/tasks/compose",headers=h,json={"objective":"Calculate total","steps":[{"tool":tool,"args":args or {"expression":"7*9+1"}}]})
    assert r.status_code==200,r.text
    return r.json()

def test_scoped_credentials(api):
    c,owner,mcp=api
    assert c.get("/api/memory",headers=mcp).status_code==401
    assert rpc(c,owner,"elliot_calculate",{"expression":"2+2"}).status_code==401
    assert rpc(c,mcp,"elliot_sandbox_python",{"code":"print(1)"}).json()["result"]["isError"]
    assert rpc(c,mcp,"elliot_save_memory",{"label":"x","content":"y"}).json()["result"]["isError"]
    assert c.get("/api/memory",headers=owner).json()==[]
    assert rpc(c,{**mcp,"Origin":"https://evil.example"},"elliot_calculate",{"expression":"1"}).status_code==403

def test_native_compute(api):
    c,_,mcp=api
    r=rpc(c,mcp,"elliot_summarize_numbers",{"values_json":"[1,2,3,4,5]"}).json()["result"]
    assert json.loads(r["content"][0]["text"])["mean"]==3
    r=rpc(c,mcp,"elliot_sha256_text",{"text":"Elliot"}).json()["result"]
    assert json.loads(r["content"][0]["text"])["sha256"]==hashlib.sha256(b"Elliot").hexdigest()
    for values in ("[NaN]","[true]","[]","[1e100]"):
        assert rpc(c,mcp,"elliot_summarize_numbers",{"values_json":values}).json()["result"]["isError"]

def test_stale_approval_and_receipt_tamper(api):
    c,h,_=api
    p=plan(c,h); tid=p["id"]
    assert c.post(f"/api/tasks/{tid}/approve",headers=h,json={"approval_digest":"0"*64}).status_code==409
    r=c.post(f"/api/tasks/{tid}/approve",headers=h,json={"approval_digest":p["approval_digest"]})
    assert r.status_code==200,r.text
    assert r.json()["results"][0]["output"]["result"]==64
    assert r.json()["receipt_valid"]
    with store.connect() as db:
        db.execute("UPDATE tasks SET objective='tampered' WHERE id=?",(tid,))
    assert not c.get(f"/api/tasks/{tid}",headers=h).json()["verified"]

def test_failed_provider_not_success(api,monkeypatch):
    c,h,_=api
    async def remote(_): return {"status":"failed","exit_code":1,"cleanup":"destroyed"}
    monkeypatch.setattr(agent,"sandbox_python",remote)
    p=plan(c,h,"sandbox_python",{"code":"raise Exception()"})
    r=c.post(f"/api/tasks/{p['id']}/approve",headers=h,json={"approval_digest":p["approval_digest"]}).json()
    assert r["state"]=="failed" and r["results"][0]["status"]=="failed" and r["receipt_valid"]

def test_protocol_and_headers(api):
    c,h,mcp=api
    assert c.get("/").headers["x-frame-options"]=="DENY"
    assert c.get("/api/tasks",headers=h).headers["cache-control"]=="no-store"
    r=c.post("/mcp",headers=mcp,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":[1]})
    assert r.status_code==400
    assert c.post("/mcp",headers=mcp,json={"jsonrpc":"2.0","method":"notifications/initialized"}).content==b""
    assert rpc(c,mcp,"elliot_calculate",{"expression":"1","unexpected":"x"}).json()["result"]["isError"]

def test_recovery_no_replay(api):
    c,h,_=api
    p=plan(c,h); tid=p["id"]
    with store.connect() as db:
        db.execute("UPDATE tasks SET state='running' WHERE id=?",(tid,))
    agent.recover_interrupted()
    r=c.get(f"/api/tasks/{tid}",headers=h).json()
    assert r["state"]=="interrupted" and r["verified"] and r["results"]==[]
    assert c.post(f"/api/tasks/{tid}/approve",headers=h,json={"approval_digest":p["approval_digest"]}).status_code==409
