import asyncio
import json
import pytest
from elliot import graph,agent

def run(nodes):
    return asyncio.run(graph.execute(json.dumps({"nodes":nodes})))

def test_fanout_fanin_exact():
    v=[12,8,24,16]
    result=run([*({"id":op,"op":op,"inputs":v} for op in ("sum","count","min","max")),{"id":"mean","op":"divide","inputs":[{"ref":"sum"},{"ref":"count"}]}])
    assert result["verified"] and result["levels"]==2
    assert {n["id"]:n["exact"] for n in result["nodes"]}=={"sum":"60","count":"4","min":"8","max":"24","mean":"15"}

def test_fractional_precision():
    result=run([{"id":"x","op":"add","inputs":[0.1,0.2]}])
    assert result["nodes"][0]["exact"]=="3/10"

@pytest.mark.parametrize("nodes",[
    [{"id":"x","op":"sum","inputs":[{"ref":"x"}]}],
    [{"id":"x","op":"sum","inputs":[{"ref":"missing"}]}],
    [{"id":"x","op":"divide","inputs":[1,0]}],
    [{"id":"x","op":"sum","inputs":[True]}],
    [{"id":"x","op":"multiply","inputs":[10**12,10**12]}],
    [{"id":f"x{i}","op":"sum","inputs":[1]} for i in range(5)],
])
def test_reject_invalid_graph(nodes):
    with pytest.raises(ValueError): run(nodes)

def test_verifier_rejects_wrong_output(monkeypatch):
    from fractions import Fraction
    monkeypatch.setattr(graph,"evaluate",lambda op,values:Fraction(999))
    with pytest.raises(ValueError,match="verifier rejected"):
        run([{"id":"x","op":"sum","inputs":[1,2]}])

def test_native_tool():
    value=asyncio.run(agent.tool("compute_graph",{"graph_json":json.dumps({"nodes":[{"id":"x","op":"mean","inputs":[1,2,3]}]})}))
    assert value["nodes"][0]["exact"]=="2"
