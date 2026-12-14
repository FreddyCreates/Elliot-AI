"""Bounded owner-approved agent tools with verifiable deterministic outcomes."""
from __future__ import annotations
import ast
import asyncio
import statistics
import hashlib
import hmac
import json
import math
import os
from decimal import Decimal
from typing import Any
from . import store, graph, matcompute
from .integrations import hf_model_info, search_agents, sandbox_python, IntegrationUnavailable, infer

TOOLS = {
    "sandbox_python": {"description":"Execute owner-approved Python in a Sandcovery ephemeral remote sandbox (may use credits)", "schema":{"type":"object","properties":{"code":{"type":"string"}},"required":["code"]}},
    "calculate": {"description":"Evaluate a restricted arithmetic expression, no Python execution", "schema":{"type":"object","properties":{"expression":{"type":"string"}},"required":["expression"]}},
    "search_agents": {"description":"Search Wellknown's currently observed live index", "schema":{"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}},
    "model_info": {"description":"Read Hugging Face Hub model metadata", "schema":{"type":"object","properties":{"model_id":{"type":"string"}},"required":["model_id"]}},
    "save_memory": {"description":"Persist an owner-approved note to Elliot's workspace", "schema":{"type":"object","properties":{"label":{"type":"string"},"content":{"type":"string"}},"required":["label","content"]}},
    "summarize_numbers": {"description":"Compute count, sum, mean, median, range and population deviation of a JSON array of finite numbers", "schema":{"type":"object","properties":{"values_json":{"type":"string"}},"required":["values_json"]}},
    "sha256_text": {"description":"Compute SHA-256 of supplied UTF-8 text", "schema":{"type":"object","properties":{"text":{"type":"string"}},"required":["text"]}},
    "compute_graph":{"description":"Execute a bounded numeric dependency graph with exact rational results and per-node algebraic checks. JSON object nodes with id, op, inputs (numbers or {ref:id}); no external effects.","schema":{"type":"object","properties":{"graph_json":{"type":"string"}},"required":["graph_json"]}},
    "matrix_multiply":{"description":"MatDaemon matrix multiplication; matrix_json is JSON object with a,b 2D numeric arrays. Max axis 32, bounded inputs.","schema":{"type":"object","properties":{"matrix_json":{"type":"string"}},"required":["matrix_json"]}},
    "attention_block":{"description":"MatDaemon unmasked scaled dot-product attention; matrix_json contains q,k,v equal 3D arrays [heads,sequence,dimension]. Max axis 32.","schema":{"type":"object","properties":{"matrix_json":{"type":"string"}},"required":["matrix_json"]}},
    "vector_rank":{"description":"MatDaemon cosine retrieval on supplied vectors; matrix_json contains queries,candidates 2D arrays and integer k. No document upload or embedding model.","schema":{"type":"object","properties":{"matrix_json":{"type":"string"}},"required":["matrix_json"]}},
    "list_memory": {"description":"List memory titles (not their full contents)", "schema":{"type":"object","properties":{}}},
}
ALLOWED_AST = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.UAdd, ast.USub)


def calculate(expression: str):
    if not isinstance(expression, str) or len(expression) > 180:
        raise ValueError("Expression too long")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("Invalid expression") from exc
    nodes = list(ast.walk(tree))
    if len(nodes) > 48 or any(not isinstance(n, ALLOWED_AST) for n in nodes):
        raise ValueError("Unsupported arithmetic expression")
    def walk(n, depth=0):
        if depth > 12:
            raise ValueError("Expression too deep")
        if isinstance(n, ast.Expression): return walk(n.body, depth+1)
        if isinstance(n, ast.Constant):
            if type(n.value) not in (int, float) or abs(n.value)>1e12: raise ValueError("Out-of-range constant")
            return n.value
        if isinstance(n, ast.UnaryOp):
            v=walk(n.operand, depth+1)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp):
            left,right=walk(n.left, depth+1),walk(n.right, depth+1)
            if isinstance(n.op, ast.Add): result=left+right
            elif isinstance(n.op, ast.Sub): result=left-right
            elif isinstance(n.op, ast.Mult): result=left*right
            elif isinstance(n.op, ast.Div): result=left/right
            elif isinstance(n.op, ast.FloorDiv): result=left//right
            elif isinstance(n.op, ast.Mod): result=left%right
            elif isinstance(n.op, ast.Pow):
                if abs(right)>9 or abs(left)>1e6: raise ValueError("Exponent limit exceeded")
                result=left**right
            else: raise ValueError("Operation not supported")
            if not isinstance(result,(float,int)) or not math.isfinite(result) or abs(result)>1e15: raise ValueError("Result out of range")
            return result
        raise ValueError("Unrecognized expression")
    try:
        value=walk(tree)
    except (ZeroDivisionError, OverflowError) as exc:
        raise ValueError("Arithmetic overflow or division by zero") from exc
    return {"expression":expression,"result":value}


async def tool(name: str, args: dict[str,Any]):
    if name not in TOOLS or not isinstance(args,dict): raise ValueError("Unknown tool")
    schema=TOOLS[name]["schema"]
    if set(args)!=set(schema.get("required",[])) or any(not isinstance(v,str) for v in args.values()) or len(json.dumps(args))>5000:
        raise ValueError("Invalid tool arguments")
    if name=="summarize_numbers":
        try: values=json.loads(args["values_json"])
        except ValueError as exc: raise ValueError("Expected JSON numeric array") from exc
        if not isinstance(values,list) or not 1<=len(values)<=256 or any(type(v) not in (int,float) or abs(v)>1e12 or not math.isfinite(v) for v in values):
            raise ValueError("Expected 1-256 finite numbers within bounds")
        return {"count":len(values),"sum":math.fsum(values),"mean":statistics.mean(values),"median":statistics.median(values),"min":min(values),"max":max(values),"population_stdev":statistics.pstdev(values)}
    if name=="sha256_text":
        raw=args["text"].encode("utf-8")
        return {"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
    if name in matcompute.NAMES:return await asyncio.to_thread(matcompute.execute,name,args["matrix_json"])
    if name=="compute_graph": return await graph.execute(args["graph_json"])
    if name=="calculate": return calculate(args.get("expression", ""))
    if name=="sandbox_python": return await sandbox_python(args.get("code", ""))
    if name=="search_agents": return await search_agents(args.get("query", ""))
    if name=="model_info": return await hf_model_info(args.get("model_id", ""))
    if name=="list_memory": return store.rows("SELECT id,label,created FROM memories ORDER BY created DESC LIMIT 50")
    if name=="save_memory":
        label,content=args.get("label", ""),args.get("content", "")
        if not isinstance(label,str) or not 1<=len(label)<=100 or not isinstance(content,str) or not 1<=len(content)<=4000:
            raise ValueError("Invalid memory content")
        mid=store.uid("mem")
        with store.connect() as db: db.execute("INSERT INTO memories VALUES(?,?,?,?)",(mid,label,content,store.utc()))
        return {"id":mid,"label":label,"persisted":True}
    raise ValueError("Tool unavailable")


def normalized_plan(payload):
    if not isinstance(payload,dict) or not isinstance(payload.get("steps"),list):
        raise ValueError("Invalid plan")
    steps=payload["steps"]
    if not 1<=len(steps)<=6: raise ValueError("Plan requires 1–6 steps")
    clean=[]
    for step in steps:
        if not isinstance(step,dict) or not isinstance(step.get("tool"),str) or step.get("tool") not in TOOLS or not isinstance(step.get("args"),dict):
            raise ValueError("Plan contains an unapproved capability")
        name=step["tool"]
        required=TOOLS[name]["schema"].get("required",[])
        args=step["args"]
        if any(k not in TOOLS[name]["schema"]["properties"] for k in args): raise ValueError("Unexpected tool argument")
        if any(not isinstance(args.get(k),str) for k in required): raise ValueError("Missing tool argument")
        if len(json.dumps(args))>5000: raise ValueError("Tool argument budget exceeded")
        clean.append({"tool":name,"args":args,"reason":str(step.get("reason", ""))[:200]})
    return clean


async def propose(objective:str):
    system=("You are Elliot's work planner. Return ONLY JSON {\"steps\":[{\"tool\":\"calculate|summarize_numbers|sha256_text|compute_graph|matrix_multiply|attention_block|vector_rank|sandbox_python|search_agents|model_info|save_memory|list_memory\",\"args\":{},\"reason\":\"\"}]}. "
            "Use between 1 and 6 steps. Do not claim steps have run. Do not invent unavailable capabilities. "
            "save_memory writes lasting user data and requires approval. Available schemas: "+json.dumps(TOOLS))
    result=await infer([{"role":"system","content":system[:7000]},{"role":"user","content":objective[:2500]}])
    raw=result["text"].strip()
    if raw.startswith("```"):
        raw=raw.split("\n",1)[1].rsplit("```",1)[0].strip()
    try: steps=normalized_plan(json.loads(raw))
    except (ValueError,TypeError,KeyError,IndexError) as exc: raise ValueError("Model returned an invalid plan; no work executed") from exc
    return create_plan(objective,steps,result["model"])

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def approval_digest(objective,steps):
    return digest({"objective":objective,"steps":steps})

def create_plan(objective,steps,model="owner-authored"):
    steps=normalized_plan({"steps":steps})
    tid=store.uid("task")
    stamp=store.utc()
    with store.connect() as db:
        db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?)",(tid,objective,"awaiting_approval",json.dumps(steps),"[]",stamp,stamp,None))
    store.log(tid,"plan.proposed",{"steps":len(steps),"model":model})
    return {"id":tid,"state":"awaiting_approval","steps":steps,"objective":objective,"model":model,"approval_digest":approval_digest(objective,steps)}


def receipt(task_id, objective, steps, results, state, generated_at=None):
    evidence={"version":"elliot.receipt.v2","task_id":task_id,"plan_digest":approval_digest(objective,steps),"result_digest":digest(results),"state":state,"generated_at":generated_at or store.utc(),"attestation":"controller-hmac; not independent or hardware attestation"}
    evidence["hmac_sha256"]=hmac.new(store.receipt_key(),digest(evidence).encode(),hashlib.sha256).hexdigest()
    return evidence

def verify(task_id):
    try:
        with store.connect() as db:
            r=db.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
        if not r or not r["receipt"]: return False
        saved=json.loads(r["receipt"])
        expected=receipt(task_id,r["objective"],json.loads(r["steps_json"]),json.loads(r["results_json"]),r["state"],saved["generated_at"])
        return hmac.compare_digest(digest(saved),digest(expected))
    except (ValueError,TypeError,KeyError,RuntimeError,OSError):
        return False

def recover_interrupted():
    # One controller process only. Never retry ambiguous side effects on restart.
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for r in db.execute("SELECT * FROM tasks WHERE state='running'").fetchall():
            proof=receipt(r["id"],r["objective"],json.loads(r["steps_json"]),json.loads(r["results_json"]),"interrupted")
            db.execute("UPDATE tasks SET state='interrupted',receipt=?,updated=? WHERE id=?",(json.dumps(proof),store.utc(),r["id"]))
            db.execute("INSERT INTO events(task_id,kind,payload,created) VALUES(?,?,?,?)",(r["id"],"task.interrupted",json.dumps({"reason":"controller restart; external effects require reconciliation"}),store.utc()))
        db.execute("COMMIT")

async def execute(task_id, expected_digest):
    store.receipt_key()
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
        if not row:
            db.execute("ROLLBACK")
            raise KeyError("Task not found")
        if row["state"]!="awaiting_approval":
            db.execute("ROLLBACK")
            raise ValueError("Task already processed or unavailable")
        if not hmac.compare_digest(approval_digest(row["objective"],json.loads(row["steps_json"])),expected_digest):
            db.execute("ROLLBACK")
            raise ValueError("Plan changed; review again")
        db.execute("UPDATE tasks SET state='running',updated=? WHERE id=?",(store.utc(),task_id))
        db.execute("COMMIT")
    steps=json.loads(row["steps_json"])
    results=[]
    store.log(task_id,"task.authorized",{"step_count":len(steps)})
    state="completed"
    for index,step in enumerate(steps):
        try:
            async with asyncio.timeout(150):
                result=await tool(step["tool"],step["args"])
            if step["tool"]=="sandbox_python" and (result.get("status")!="completed" or result.get("cleanup")!="destroyed"):
                state="failed"
            text=json.dumps(result,ensure_ascii=False)
            # Keep durable results bounded and avoid raw secret-bearing provider dumps.
            if len(text)>16000:
                result={"truncated":True,"preview":text[:15000]}
            item={"index":index,"tool":step["tool"],"status":state,"output":result}
        except Exception as exc:
            item={"index":index,"tool":step["tool"],"status":"failed","error":type(exc).__name__+": "+str(exc)[:240]}
            state="failed"
        results.append(item)
        with store.connect() as db:
            db.execute("UPDATE tasks SET results_json=?,updated=? WHERE id=? AND state='running'",(json.dumps(results),store.utc(),task_id))
        store.log(task_id,"step."+item["status"],{"index":index,"tool":step["tool"]})
        if state=="failed":break
    proof=receipt(task_id,row['objective'],steps,results,state)
    with store.connect() as db:
        db.execute("UPDATE tasks SET state=?,results_json=?,receipt=?,updated=? WHERE id=?",(state,json.dumps(results),json.dumps(proof),store.utc(),task_id))
    store.log(task_id,"task."+state,{"result_digest":proof["result_digest"]})
    return {"id":task_id,"state":state,"results":results,"receipt":proof,"receipt_valid":verify(task_id)}
