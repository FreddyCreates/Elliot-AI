"""Portable signed evidence; trust a separately pinned controller public key.

A signature proves origin and integrity, not real-world correctness. Numeric
graph postconditions can be rechecked without calling the execution engine.
Other tool outcomes are explicitly not independently verified.
"""
from __future__ import annotations
import argparse
import json
import re
from fractions import Fraction
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey,Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from cryptography.exceptions import InvalidSignature
from . import graph

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()

def signing_key():
    from . import store
    return Ed25519PrivateKey.from_private_bytes(store.receipt_key(".proof-key"))

def public_key():
    return signing_key().public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()

def export(task):
    from . import agent
    if task["state"] not in {"completed","failed","interrupted"} or not agent.verify(task["id"]):
        raise ValueError("No verified final task receipt to export")
    document={k:task[k] for k in ("id","objective","state","steps","results","receipt")}
    envelope={"schema":"elliot.portable-proof.v1","public_key":public_key(),"task":document}
    return {**envelope,"signature":signing_key().sign(canonical(envelope)).hex()}

def exact(s):
    if not isinstance(s,str) or not re.fullmatch(r"-?\d{1,16}(?:/\d{1,16})?",s): raise ValueError("Invalid exact value")
    return graph.checked(Fraction(s))

def check_graph(raw, result):
    nodes,levels=graph.parse(raw)
    if not isinstance(result,dict) or result.get("verified") is not True or result.get("levels")!=len(levels) or result.get("node_count")!=len(nodes):
        return False
    items=result.get("nodes")
    if not isinstance(items,list) or len(items)!=len(nodes):return False
    by_id={x["id"]:x for x in items}
    if len(by_id)!=len(nodes):return False
    outputs={}
    for level,ready in enumerate(levels):
        for node in ready:
            item=by_id[node["id"]]
            refs=[v["ref"] for v in node["inputs"] if isinstance(v,dict)]
            if item["op"]!=node["op"] or item["level"]!=level or item["depends_on"]!=refs or item["postcondition_verified"] is not True:return False
            values=[outputs[v["ref"]] if isinstance(v,dict) else v for v in node["inputs"]]
            actual=exact(item["exact"])
            if item["approx"]!=float(actual) or not graph.verify_node(node["op"],values,actual):return False
            outputs[node["id"]]=actual
    return True

def verify_bundle(bundle, trusted_public_key):
    """Never trust the key carried by the document without an external pin."""
    try:
        if not isinstance(bundle,dict) or set(bundle)!={"schema","public_key","task","signature"}: raise ValueError()
        if bundle["schema"]!="elliot.portable-proof.v1" or bundle["public_key"]!=trusted_public_key: raise ValueError()
        body={k:v for k,v in bundle.items() if k!="signature"}
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(trusted_public_key)).verify(bytes.fromhex(bundle["signature"]),canonical(body))
        task=bundle["task"]; steps=task["steps"]; results=task["results"]
        if not isinstance(steps,list) or not 1<=len(steps)<=6 or not isinstance(results,list) or len(results)>len(steps): raise ValueError()
        if task["state"] not in {"completed","failed","interrupted"}:raise ValueError()
        import hashlib
        receipt=task["receipt"]
        if receipt["task_id"]!=task["id"] or receipt["state"]!=task["state"] or receipt["plan_digest"]!=hashlib.sha256(canonical({"objective":task["objective"],"steps":steps})).hexdigest() or receipt["result_digest"]!=hashlib.sha256(canonical(results)).hexdigest():raise ValueError()
        if task["state"]=="completed" and (len(results)!=len(steps) or any(r["status"]!="completed" for r in results)):raise ValueError()
        checked=0; unchecked=0
        for i,r in enumerate(results):
            step=steps[i]
            if r["index"]!=i or r["tool"]!=step["tool"]:raise ValueError()
            if step["tool"]=="compute_graph" and r["status"]=="completed":
                if not check_graph(step["args"]["graph_json"],r["output"]):return {"valid":False,"reason":"Numeric graph postcondition failed"}
                checked+=1
            else:unchecked+=1
        return {"valid":True,"state":task["state"],"graph_steps_rechecked":checked,"other_results_not_independently_checked":unchecked,"attestation":"controller signature; graph checks are local mathematical evidence, not remote execution proof"}
    except (InvalidSignature,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,ZeroDivisionError):
        return {"valid":False,"reason":"Signature, trusted key, receipt or evidence shape invalid"}

def cli():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle")
    parser.add_argument("--public-key",required=True,help="Trusted 64-hex controller public key obtained separately")
    args=parser.parse_args()
    try:
        path=Path(args.bundle)
        if path.stat().st_size>200000:raise ValueError("Bundle too large")
        value=verify_bundle(json.loads(path.read_text()),args.public_key)
    except (OSError,ValueError):value={"valid":False,"reason":"Cannot read bounded bundle"}
    print(json.dumps(value,indent=2))
    return 0 if value["valid"] else 1

if __name__=="__main__":raise SystemExit(cli())
