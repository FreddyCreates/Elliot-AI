"""Real subprocess, durable SQLite, authenticated API. No network providers."""
import json
import subprocess
import sys
import os
import time
import pytest
from fastapi.testclient import TestClient
from elliot.main import app
from elliot import daemon_queue as q, store

@pytest.fixture
def setup(tmp_path,monkeypatch):
    monkeypatch.setenv("ELLIOT_DB",str(tmp_path/"daemon.sqlite3"))
    monkeypatch.setenv("ELLIOT_API_KEY","owner-test-key-not-production-12345")
    monkeypatch.setenv("ELLIOT_DAEMON_KEY","daemon-test-key-not-production-12345")
    with TestClient(app) as c:
        yield c,{"Authorization":"Bearer daemon-test-key-not-production-12345"}

def submit(c,h,req="request-test-001"):
    p={"objective":"Compute actual matrix","agent_id":"matdaemon","thread_id":"local-thread","steps":[{"tool":"matrix_multiply","args":{"matrix_json":json.dumps({"a":[[2,3]],"b":[[4],[5]]})}}]}
    r=c.post("/api/daemon/preview",headers=h,json=p)
    assert r.status_code==200,r.text
    p=r.json()
    body={**p,"request_id":req}
    r=c.post("/api/daemon/jobs",headers=h,json=body)
    assert r.status_code==202,r.text
    return r.json(),body

def test_actual_worker(setup):
    c,h=setup
    j,body=submit(c,h)
    assert j["state"]=="queued"
    assert c.post("/api/daemon/jobs",headers=h,json=body).json()["id"]==j["id"]
    subprocess.run([sys.executable,"-m","elliot.daemon_worker","--once"],check=True,timeout=60)
    r=c.get("/api/daemon/jobs/"+j["id"],headers=h).json()
    assert r["state"]=="completed" and r["receipt_valid"],r
    assert r["results"][0]["output"]["result"]==[[23]]
    with store.connect() as db:db.execute("UPDATE daemon_jobs SET results='[]' WHERE id=?",(j["id"],))
    assert not q.verify(j["id"])

def test_cancel_and_expired_lease(setup):
    c,h=setup
    j,_=submit(c,h)
    assert c.post("/api/daemon/jobs/"+j["id"]+"/cancel",headers=h).json()["state"]=="cancelled"
    assert q.verify(j["id"])
    j,_=submit(c,h,"request-test-002")
    row,token=q.claim()
    assert row["id"]==j["id"]
    with store.connect() as db:db.execute("UPDATE daemon_jobs SET lease_until=? WHERE id=?",(time.time()-1,j["id"]))
    assert q.claim() is None
    assert q.get(j["id"])["state"]=="interrupted"
    assert not q.checkpoint(j["id"],token,[],"completed")
    assert q.verify(j["id"])

def test_scope_and_stale_plan(setup):
    c,h=setup
    assert c.get("/api/daemon/jobs").status_code==401
    assert c.get("/api/memory",headers=h).status_code==401
    assert c.get("/api/daemon/jobs",headers={"Authorization":"Bearer owner-test-key-not-production-12345"}).status_code==401
    j,body=submit(c,h)
    body["objective"]="Tampered objective"
    assert c.post("/api/daemon/jobs",headers=h,json=body).status_code==409
    assert c.post("/api/daemon/preview",headers=h,json={"objective":"unsafe test","steps":[{"tool":"sandbox_python","args":{"code":"print(1)"}}]}).status_code==422
    assert c.get("/api/daemon/jobs",headers={**h,"Origin":"https://evil.example"}).status_code==403
