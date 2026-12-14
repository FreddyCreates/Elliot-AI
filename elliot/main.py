"""Elliot AI embodied: live APIs and original MCP surface, not a simulated demo."""
from __future__ import annotations
import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Depends, Header, HTTPException, Request, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import store, agent, integrations, proof, daemon_queue

ROOT=Path(__file__).resolve().parent.parent

@asynccontextmanager
async def lifespan(app):
    store.init()
    store.receipt_key()
    proof.public_key()
    agent.recover_interrupted()
    daemon_queue.init()
    store.receipt_key('.daemon-key')
    yield

app=FastAPI(title="Elliot AI",description="A governed agent, API and MCP toolkit",version="0.1.0",lifespan=lifespan)
app.mount("/assets",StaticFiles(directory=ROOT/"static"),name="assets")


def auth(authorization: str|None=Header(None)):
    key=os.getenv("ELLIOT_API_KEY", "")
    if len(key)<24:
        raise HTTPException(503,"Configure ELLIOT_API_KEY with 24+ characters")
    if not authorization or not hmac.compare_digest(authorization.encode(),("Bearer "+key).encode()):
        raise HTTPException(401,"Invalid operator credentials",headers={"WWW-Authenticate":"Bearer"})
    return True


def mcp_auth(request:Request, authorization:str|None=Header(None)):
    key=os.getenv("ELLIOT_MCP_KEY","")
    if not authorization: raise HTTPException(401,"MCP credential required")
    if len(key)<24 or key==os.getenv("ELLIOT_API_KEY"):
        raise HTTPException(503,"Set a separate ELLIOT_MCP_KEY")
    if not hmac.compare_digest(authorization.encode(),("Bearer "+key).encode()):
        raise HTTPException(401,"Invalid MCP credential")
    origin=request.headers.get("origin")
    if origin and origin not in os.getenv("ELLIOT_MCP_ORIGINS","").split(","):
        raise HTTPException(403,"Origin not allowed")
    return True

MCP_TOOLS={"calculate","summarize_numbers","sha256_text","compute_graph","matrix_multiply","attention_block","vector_rank"}

@app.middleware("http")
async def security_headers(request,call_next):
    size=request.headers.get("content-length")
    if size and (not size.isdigit() or int(size)>65536):
        return JSONResponse({"detail":"Request too large"},status_code=413)
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer"
    if request.url.path.startswith(("/api/","/mcp")):response.headers["Cache-Control"]="no-store"
    if request.url.path=="/":response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    return response

@app.get("/")
def home(): return FileResponse(ROOT/"static"/"index.html")


@app.get("/health")
def health(): return {"service":"elliot","status":"ok","model_configured":bool(os.getenv("HF_TOKEN") and os.getenv("ELLIOT_HF_MODEL")),"auth_configured":len(os.getenv("ELLIOT_API_KEY", ""))>=24}


class Chat(BaseModel):
    thread_id: str|None=None
    content: str=Field(min_length=1,max_length=5000)


@app.get("/api/threads",dependencies=[Depends(auth)])
def threads(): return store.rows("SELECT * FROM threads ORDER BY updated DESC LIMIT 100")


@app.post("/api/threads",dependencies=[Depends(auth)])
def new_thread():
    tid=store.insert_thread("New conversation")
    return {"id":tid}


@app.get("/api/threads/{tid}/messages",dependencies=[Depends(auth)])
def messages(tid:str):
    if not store.rows("SELECT id FROM threads WHERE id=?",(tid,)): raise HTTPException(404,"Thread not found")
    return store.rows("SELECT id,role,content,created FROM messages WHERE thread_id=? ORDER BY created,id LIMIT 200",(tid,))


@app.post("/api/chat",dependencies=[Depends(auth)])
async def chat(body:Chat):
    if body.thread_id:
        if not store.rows("SELECT id FROM threads WHERE id=?",(body.thread_id,)): raise HTTPException(404,"Thread not found")
        tid=body.thread_id
    else:
        tid=store.insert_thread(body.content[:75])
    try: store.add_message(tid,"user",body.content)
    except KeyError: raise HTTPException(404,"Thread not found")
    past=store.rows("SELECT role,content FROM messages WHERE thread_id=? ORDER BY created DESC,id DESC LIMIT 12",(tid,))
    context=list(reversed(past))
    try:
        result=await integrations.infer([{"role":"system","content":"You are Elliot, a capable AI work assistant. Be clear and useful. Distinguish completed actions from proposals. Never claim tools were used unless the system provided evidence. No financial actions without separate authorization."},*context])
    except integrations.IntegrationUnavailable as exc:
        raise HTTPException(503,str(exc)) from exc
    store.add_message(tid,"assistant",result["text"])
    return {"thread_id":tid,"content":result["text"],"model":result["model"],"usage":result["usage"],"execution":"model-only"}


class Goal(BaseModel):
    objective:str=Field(min_length=8,max_length=2500)


@app.post("/api/tasks/plan",dependencies=[Depends(auth)])
async def plan(body:Goal):
    try:return await agent.propose(body.objective)
    except integrations.IntegrationUnavailable as exc:raise HTTPException(503,str(exc)) from exc
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc


@app.get("/api/tasks",dependencies=[Depends(auth)])
def tasks():return store.rows("SELECT id,objective,state,created,updated FROM tasks ORDER BY created DESC LIMIT 100")


@app.get("/api/tasks/{tid}",dependencies=[Depends(auth)])
def task(tid:str):
    a=store.rows("SELECT * FROM tasks WHERE id=?",(tid,))
    if not a:raise HTTPException(404,"Task not found")
    x=a[0]; x["steps"]=json.loads(x.pop("steps_json"));x["results"]=json.loads(x.pop("results_json"));x["receipt"]=json.loads(x["receipt"]) if x["receipt"] else None;x["verified"]=agent.verify(tid)
    x["approval_digest"]=agent.approval_digest(x["objective"],x["steps"])
    x["events"]=store.rows("SELECT kind,payload,created FROM events WHERE task_id=? ORDER BY id",(tid,))
    return x


@app.get("/api/proof/key",dependencies=[Depends(auth)])
def proof_key():return {"algorithm":"Ed25519","public_key":proof.public_key()}

@app.get("/api/tasks/{tid}/export",dependencies=[Depends(auth)])
def export_task(tid:str):
    value=task(tid)
    try:return proof.export(value)
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc

class Approval(BaseModel):
    approval_digest:str=Field(pattern=r"^[a-f0-9]{64}$")

class TypedPlan(BaseModel):
    objective:str=Field(min_length=3,max_length=2500)
    steps:list[dict]=Field(min_length=1,max_length=6)

@app.post("/api/tasks/compose",dependencies=[Depends(auth)])
def compose(body:TypedPlan):
    try:return agent.create_plan(body.objective,body.steps)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc

@app.post("/api/tasks/{tid}/approve",dependencies=[Depends(auth)])
async def approve(tid:str,body:Approval):
    try:return await agent.execute(tid,body.approval_digest)
    except KeyError:raise HTTPException(404,"Task not found")
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc


@app.get("/api/agents",dependencies=[Depends(auth)])
def agents():return store.rows("SELECT id,name,role,summary,status FROM agents ORDER BY id")


@app.get("/api/memory",dependencies=[Depends(auth)])
def memory():return store.rows("SELECT id,label,content,created FROM memories ORDER BY created DESC LIMIT 100")


class Note(BaseModel):
    label:str=Field(min_length=1,max_length=100)
    content:str=Field(min_length=1,max_length=4000)

@app.post("/api/memory",dependencies=[Depends(auth)])
async def save_memory(body:Note):
    return await agent.tool("save_memory",body.model_dump())

@app.get("/api/integrations",dependencies=[Depends(auth)])
def integration_status():return integrations.status()


@app.get("/api/huggingface/models",dependencies=[Depends(auth)])
async def huggingface_models(q:str=Query(default="Qwen",min_length=1,max_length=100)):
    try:return await integrations.hf_models(q)
    except (ValueError,integrations.IntegrationUnavailable) as exc:raise HTTPException(502,str(exc)) from exc


@app.get("/api/wellknown/search",dependencies=[Depends(auth)])
async def wellknown_search(q:str=Query(min_length=3,max_length=180)):
    try:return await integrations.search_agents(q)
    except (ValueError,integrations.IntegrationUnavailable) as exc:raise HTTPException(502,str(exc)) from exc


class RpcInput(BaseModel):
    jsonrpc: str="2.0"
    id: str|int|None=None
    method:str
    params:dict={}


@app.post("/mcp",dependencies=[Depends(mcp_auth)])
async def mcp(request:Request):
    # Minimal HTTP JSON-RPC MCP tool provider (JSON response transport); not SSE sessions.
    try: data=await request.json()
    except ValueError:return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Parse error"}},status_code=400)
    if not isinstance(data,dict) or data.get("jsonrpc")!="2.0" or not isinstance(data.get("method"),str):
        return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Invalid request"}},status_code=400)
    method,params,rid=data["method"],data.get("params",{}),data.get("id")
    if not isinstance(params,dict) or (rid is not None and type(rid) not in (str,int)):
        return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Invalid request"}},status_code=400)
    if "id" not in data:return Response(status_code=202)
    try:
        if method=="initialize":
            result={"protocolVersion":"2025-03-26","capabilities":{"tools":{"listChanged":False}},"serverInfo":{"name":"elliot-mcp","version":"0.1.0"}}
        elif method=="ping":result={}
        elif method=="tools/list":
            result={"tools":[{"name":"elliot_"+name,"description":item["description"],"inputSchema":item["schema"]} for name,item in agent.TOOLS.items() if name in MCP_TOOLS]}
        elif method=="tools/call":
            name=params.get("name", "")
            if not isinstance(name,str) or not name.startswith("elliot_") or name[7:] not in MCP_TOOLS: raise ValueError("Tool not in this credential scope")
            value=await agent.tool(name[7:],params.get("arguments",{}))
            result={"content":[{"type":"text","text":json.dumps(value,ensure_ascii=False)[:16000]}],"isError":False}
        else: return {"jsonrpc":"2.0","id":rid,"error":{"code":-32601,"message":"Method not found"}}
    except (ValueError, integrations.IntegrationUnavailable) as exc:
        return {"jsonrpc":"2.0","id":rid,"result":{"content":[{"type":"text","text":str(exc)}],"isError":True}}
    return {"jsonrpc":"2.0","id":rid,"result":result}

# Durable worker lane: separate scoped credential, no public anonymous queue.
def daemon_auth(authorization:str|None=Header(None)):
    key=os.getenv("ELLIOT_DAEMON_KEY","")
    if len(key)<24 or key in {os.getenv("ELLIOT_API_KEY"),os.getenv("ELLIOT_MCP_KEY")}:
        raise HTTPException(503,"Configure a distinct ELLIOT_DAEMON_KEY")
    if not authorization or not hmac.compare_digest(authorization.encode(),("Bearer "+key).encode()):
        raise HTTPException(401,"Invalid daemon credential")
    return True

@app.middleware("http")
async def daemon_cors(request,call_next):
    if not request.url.path.startswith("/api/daemon/"):
        return await call_next(request)
    origin=request.headers.get("origin")
    allowed={x.strip() for x in os.getenv("ELLIOT_DAEMON_ORIGINS","").split(",") if x.strip()}
    if origin and origin not in allowed:
        return JSONResponse({"detail":"Daemon origin not allowed"},status_code=403)
    if request.method=="OPTIONS" and origin:
        response=Response(status_code=204)
    else:
        response=await call_next(request)
    if origin:
        response.headers["Access-Control-Allow-Origin"]=origin
        response.headers["Access-Control-Allow-Methods"]="GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"]="Authorization, Content-Type"
        response.headers["Vary"]="Origin"
    response.headers["Cache-Control"]="no-store"
    return response

class DaemonPlan(TypedPlan):
    agent_id:str=Field(default="matdaemon",max_length=40)
    thread_id:str|None=Field(default=None,max_length=100)

class DaemonSubmit(DaemonPlan):
    approval_digest:str=Field(pattern=r"^[a-f0-9]{64}$")
    request_id:str=Field(min_length=12,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")

@app.get("/api/daemon/capabilities",dependencies=[Depends(daemon_auth)])
def daemon_capabilities():
    return {"mode":"separate persistent Python process","tools":[{"name":n,"inputSchema":daemon_queue.catalog()[n]["schema"],"description":daemon_queue.catalog()[n]["description"]} for n in sorted(daemon_queue.catalog())],**daemon_queue.status(),"senda_configured":daemon_queue.money_enabled(),"financial_execution":False,"agents":["elliot","architect","auditor","scout","matdaemon","money","trader","chain"]}

@app.post("/api/daemon/preview",dependencies=[Depends(daemon_auth)])
def daemon_preview(body:DaemonPlan):
    try:
        value=daemon_queue.preview(**body.model_dump())
        if any(s["tool"] not in daemon_queue.catalog() for s in value["steps"]):raise ValueError("Tool not currently enabled")
        return value
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.post("/api/daemon/jobs",status_code=202,dependencies=[Depends(daemon_auth)])
def daemon_submit(body:DaemonSubmit):
    try:return daemon_queue.submit(**body.model_dump())
    except ValueError as e:raise HTTPException(409,str(e)) from e

@app.get("/api/daemon/jobs",dependencies=[Depends(daemon_auth)])
def daemon_list():return daemon_queue.listing()

@app.get("/api/daemon/jobs/{jid}",dependencies=[Depends(daemon_auth)])
def daemon_get(jid:str):
    try:
        value=daemon_queue.get(jid)
        return {**value,"receipt_valid":daemon_queue.verify(jid)}
    except KeyError:raise HTTPException(404,"Job missing")

@app.post("/api/daemon/jobs/{jid}/cancel",dependencies=[Depends(daemon_auth)])
def daemon_cancel(jid:str):
    try:return daemon_queue.cancel(jid)
    except KeyError:raise HTTPException(404,"Job missing")
