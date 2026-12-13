import json
import copy
import pytest
from fastapi.testclient import TestClient
from elliot.main import app
from elliot import proof,graph,agent

@pytest.fixture
def setup(tmp_path,monkeypatch):
    monkeypatch.setenv("ELLIOT_DB",str(tmp_path/"proof.sqlite3"))
    monkeypatch.setenv("ELLIOT_API_KEY","portable-test-key-not-a-secret-1234")
    with TestClient(app) as c:
        yield c,{"Authorization":"Bearer portable-test-key-not-a-secret-1234"}

def test_export_and_recheck(setup):
    c,h=setup
    raw=json.dumps({"nodes":[{"id":"a","op":"sum","inputs":[2,4,6]},{"id":"b","op":"divide","inputs":[{"ref":"a"},3]}]})
    p=c.post("/api/tasks/compose",headers=h,json={"objective":"Compute verified mean","steps":[{"tool":"compute_graph","args":{"graph_json":raw}}]}).json()
    assert c.get(f"/api/tasks/{p['id']}/export",headers=h).status_code==409
    r=c.post(f"/api/tasks/{p['id']}/approve",headers=h,json={"approval_digest":p["approval_digest"]})
    assert r.status_code==200,r.text
    bundle=c.get(f"/api/tasks/{p['id']}/export",headers=h).json()
    key=c.get("/api/proof/key",headers=h).json()["public_key"]
    result=proof.verify_bundle(bundle,key)
    assert result["valid"] and result["graph_steps_rechecked"]==1
    assert not proof.verify_bundle(bundle,"0"*64)["valid"]
    tampered=copy.deepcopy(bundle)
    tampered["task"]["results"][0]["output"]["nodes"][1]["exact"]="5"
    assert not proof.verify_bundle(tampered,key)["valid"]
    # Even with a valid controller signature and receipt digests, a wrong graph fails math.
    task=tampered["task"]
    task["results"][0]["output"]["nodes"][1]["approx"]=5.0
    task["receipt"]["result_digest"]=agent.digest(task["results"])
    body={k:v for k,v in tampered.items() if k!="signature"}
    tampered["signature"]=proof.signing_key().sign(proof.canonical(body)).hex()
    assert not proof.verify_bundle(tampered,key)["valid"]

@pytest.mark.parametrize("number",["1e999999999","1e-999999999","NaN","Infinity","1234567890123456789012345"])
def test_numeric_parse_budget(number):
    with pytest.raises(ValueError):graph.parse('{"nodes":[{"id":"a","op":"sum","inputs":['+number+']}]}')

def test_malformed_inputs(setup):
    c,h=setup
    assert c.post("/api/tasks/compose",headers=h,json={"objective":"test invalid plan","steps":[{"tool":[],"args":{}}]}).status_code==422
