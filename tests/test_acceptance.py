"""Acceptance evidence: actual in-process HTTP requests and persistent database."""
import os
import json
import asyncio
import pytest
from fastapi.testclient import TestClient

os.environ["ELLIOT_API_KEY"]="test-key-only-not-a-production-secret-12345678"
os.environ.pop("HF_TOKEN",None)
os.environ.pop("ELLIOT_HF_MODEL",None)
from elliot.main import app
from elliot import agent, store

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ELLIOT_DB",str(tmp_path/"elliot.sqlite3"))
    monkeypatch.setenv("ELLIOT_MCP_KEY","test-mcp-separate-key-1234567890")
    with TestClient(app) as c:
        yield c

@pytest.fixture
def headers():
    return {"Authorization":"Bearer test-key-only-not-a-production-secret-12345678"}


def test_health_does_not_expose_credentials(client):
    r=client.get("/health")
    assert r.status_code==200
    assert r.json()["model_configured"] is False
    assert "test-key" not in r.text


def test_rejects_unauthed_access(client):
    for path in ("/api/threads","/api/agents","/api/memory","/api/integrations"):
        assert client.get(path).status_code==401
    assert client.post("/mcp",json={"jsonrpc":"2.0","method":"tools/list","id":1}).status_code==401


def test_threads_persist_and_no_fake_model(client,headers):
    t=client.post("/api/threads",headers=headers).json()["id"]
    r=client.post("/api/chat",headers=headers,json={"thread_id":t,"content":"Hello"})
    assert r.status_code==503
    assert "not configured" in r.json()["detail"]
    assert [m["role"] for m in client.get(f"/api/threads/{t}/messages",headers=headers).json()]==["user"]
    assert client.get("/api/threads/invalid/messages",headers=headers).status_code==404


def test_mcp_live_tool_and_memory(client,headers):
    rpc=lambda method,params=None:client.post("/mcp",headers={"Authorization":"Bearer test-mcp-separate-key-1234567890"},json={"jsonrpc":"2.0","id":"one","method":method,"params":params or {}}).json()
    assert rpc("initialize")["result"]["serverInfo"]["name"]=="elliot-mcp"
    tools=rpc("tools/list")["result"]["tools"]
    assert "elliot_calculate" in [t["name"] for t in tools]
    result=rpc("tools/call",{"name":"elliot_calculate","arguments":{"expression":"(18+6)/4"}})
    assert json.loads(result["result"]["content"][0]["text"])["result"]==6
    created=rpc("tools/call",{"name":"elliot_save_memory","arguments":{"label":"Goal","content":"Proof matters"}})
    assert created["result"]["isError"] is True
    assert client.post("/api/memory",headers=headers,json={"label":"Goal","content":"Proof matters"}).status_code==200
    memory=client.get("/api/memory",headers=headers).json()
    assert len(memory)==1 and memory[0]["content"]=="Proof matters"
    invalid=rpc("tools/call",{"name":"elliot_missing","arguments":{}})
    assert invalid["result"]["isError"] is True


def test_arithmetic_rejects_code_and_resource_exhaustion(client,headers):
    for expression in ('__import__("os").system("id")',"2**999999999", "1/0", "[1,2]", "1e100*1e100"):
        try: agent.calculate(expression)
        except ValueError: pass
        else: pytest.fail(f"Unsafe expression accepted: {expression}")
    assert agent.calculate("2**5-6")["result"]==26


def test_task_approve_runs_actual_tools_and_produces_verifiable_receipt(client,headers):
    tid=store.uid("task")
    steps=[{"tool":"calculate","args":{"expression":"7*9+1"},"reason":"Actual arithmetic"}]
    stamp=store.utc()
    with store.connect() as db:
        db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?)",(tid,"Compute an arithmetic check","awaiting_approval",json.dumps(steps),"[]",stamp,stamp,None))
    assert client.get("/api/tasks",headers=headers).json()[0]["state"]=="awaiting_approval"
    approval={"approval_digest":agent.approval_digest("Compute an arithmetic check",steps)}
    r=client.post(f"/api/tasks/{tid}/approve",headers=headers,json=approval)
    assert r.status_code==200, r.text
    result=r.json()
    assert result["state"]=="completed"
    assert result["results"][0]["output"]["result"]==64
    assert result["receipt_valid"] is True
    assert client.get(f"/api/tasks/{tid}",headers=headers).json()["verified"] is True
    assert client.post(f"/api/tasks/{tid}/approve",headers=headers,json=approval).status_code==409
    with store.connect() as db:
        db.execute("UPDATE tasks SET results_json='[]' WHERE id=?",(tid,))
    assert client.get(f"/api/tasks/{tid}",headers=headers).json()["verified"] is False


def test_unauthorized_task_runs_never_execute(client,headers):
    assert client.post("/api/tasks/missing/approve",headers=headers,json={"approval_digest":"0"*64}).status_code==404
    assert client.post("/api/tasks/plan",headers=headers,json={"objective":"Please check these facts"}).status_code==503
    assert client.get("/api/tasks",headers=headers).json()==[]


def test_no_arbitrary_host_argument(client,headers):
    assert client.post("/api/chat",headers=headers,json={"content":""}).status_code==422
    payload={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"elliot_model_info","arguments":{"model_id":"http://evil.test"}}}
    r=client.post("/mcp",headers={"Authorization":"Bearer test-mcp-separate-key-1234567890"},json=payload)
    assert r.json()["result"]["isError"] is True


def test_gui_served(client):
    html=client.get("/")
    assert html.status_code==200 and "What can we" in html.text
    assert client.get("/assets/styles.css").status_code==200
    assert client.get("/assets/app.js").status_code==200
