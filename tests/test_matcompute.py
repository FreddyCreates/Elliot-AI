import json
import pytest
from fastapi.testclient import TestClient
from elliot import matcompute
from app import app

def run(name,**data):return matcompute.execute(name,json.dumps(data))

def test_real_matdaemon_matrix():
    r=run("matrix_multiply",a=[[1,2],[3,4]],b=[[5,6],[7,8]])
    assert r["result"]==[[19,22],[43,50]] and r["reference_verified"]
    assert r["source_commit"]==matcompute.SOURCE

def test_attention_and_ranking():
    r=run("attention_block",q=[[[0,0],[0,0]]],k=[[[1,2],[3,4]]],v=[[[2,4],[6,8]]])
    assert r["result"]==[[[4,6],[4,6]]]
    r=run("vector_rank",queries=[[1,0]],candidates=[[0,1],[1,0],[-1,0]],k=2)
    assert r["top_k"]==[[1,0]]

@pytest.mark.parametrize("data",[{"a":[[True]],"b":[[1]]},{"a":[[1,2]],"b":[[1]]},{"a":[[1e100]],"b":[[1]]},{"a":[[1]*33],"b":[[1]]}])
def test_bounds(data):
    with pytest.raises(ValueError):run("matrix_multiply",**data)

def test_actual_hosted_plan_and_mcp():
    with TestClient(app) as c:
        args={"matrix_json":json.dumps({"a":[[2,3]],"b":[[4],[5]]})}
        p=c.post("/api/public/plan",json={"objective":"Test actual SDK","steps":[{"tool":"matrix_multiply","args":args}]}).json()
        result=c.post("/api/public/execute",json={k:p[k] for k in ("objective","steps","approval_digest")}).json()
        assert result["results"][0]["output"]["result"]==[[23]]
        rpc=c.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"elliot_matrix_multiply","arguments":args}}).json()["result"]
        assert not rpc["isError"] and json.loads(rpc["content"][0]["text"])["result"]==[[23]]
        assert "elliot_attention_block" in [t["name"] for t in c.get("/api/public/capabilities").json()["tools"]]
