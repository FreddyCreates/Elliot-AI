"""Hosted device workspace. Private persistent controller: elliot.main."""
from pathlib import Path
import json
import os
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from elliot import agent, integrations, proof
from elliot import preview_service

ROOT=Path(__file__).resolve().parent
app=FastAPI(title="Elliot Intelligence Studio",version="0.2.0")
app.include_router(preview_service.router)
if (ROOT/"public"/"assets").is_dir():
    app.mount("/assets",StaticFiles(directory=ROOT/"public"/"assets"),name="assets")
TOOLS={"calculate","summarize_numbers","sha256_text","compute_graph","matrix_multiply","attention_block","vector_rank"}

@app.middleware("http")
async def headers(request, call_next):
    size=request.headers.get("content-length")
    limit=300000 if request.url.path=="/api/public/forge/preview" else 32768
    if size and (not size.isdigit() or int(size)>limit):return JSONResponse({"detail":"Request too large"},status_code=413)
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Frame-Options"]="DENY"
    if request.url.path.startswith(("/api/","/mcp")):response.headers["Cache-Control"]="no-store"
    return response

@app.get("/")
def home():return FileResponse(ROOT/"public"/"index.html")

@app.get("/recover.html")
def recovery():
    return FileResponse(ROOT/"public"/"recover.html",headers={"Cache-Control":"no-store"})

@app.get("/sw.js")
def service_worker():
    return FileResponse(ROOT/"public"/"sw.js",media_type="application/javascript",headers={"Cache-Control":"no-cache","Service-Worker-Allowed":"/"})

@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(ROOT/"public"/"manifest.webmanifest",media_type="application/manifest+json")

@app.get("/api/public/storage-config")
def storage_config():
    # Google OAuth web client ID is public configuration; never expose a client secret.
    client_id=os.getenv("ELLIOT_GOOGLE_DRIVE_CLIENT_ID","")
    return {"google_drive_client_id":client_id if client_id.endswith(".apps.googleusercontent.com") else "",
            "drive_scope":"https://www.googleapis.com/auth/drive.file","storage":"device/browser with opt-in user Drive"}

@app.get("/health")
def health():return {"service":"elliot","status":"ok","edition":"browser-workspace","model":"selectable local ONNX","model_catalog":["SmolLM2 135M","SmolLM2 360M","Qwen2.5 0.5B","Qwen2.5 1.5B"],"model_configured":True,"model_live_verified":False,"storage":"browser-local; no cloud database","tools":sorted(TOOLS)}

class Plan(BaseModel):
    objective:str=Field(min_length=3,max_length=2500)
    steps:list[dict]=Field(min_length=1,max_length=6)

class Execute(Plan):
    approval_digest:str=Field(pattern=r"^[0-9a-f]{64}$")

def normalize(body):
    try:
        steps=agent.normalized_plan({"steps":body.steps})
        if any(s["tool"] not in TOOLS for s in steps):raise ValueError("Hosted edition permits only deterministic tools")
        return steps
    except (TypeError,ValueError) as exc:raise HTTPException(422,str(exc)) from exc

def tool_catalog():
    return [{"name":"elliot_"+n,"description":agent.TOOLS[n]["description"],"inputSchema":agent.TOOLS[n]["schema"]} for n in sorted(TOOLS)]

@app.get("/api/public/capabilities")
def capabilities():
    return {"name":"Elliot AI","version":"0.3.0","tools":tool_catalog(),"mcp":"/mcp","execution":"/api/public/execute","approval":"Exact plan digest; browser user review","storage":"device-local","remote_workers":False,"features":["Conversation","Reviewed Python computations","Numeric dependency graphs","MatDaemon matrix multiplication, attention and vector ranking","Vault notes","Model discovery","Agent discovery"]}

@app.post("/api/public/plan")
def plan(body:Plan):
    steps=normalize(body)
    return {"objective":body.objective,"steps":steps,"approval_digest":agent.approval_digest(body.objective,steps),"state":"awaiting_approval"}

@app.post("/api/public/execute")
async def execute(body:Execute):
    steps=normalize(body)
    digest=agent.approval_digest(body.objective,steps)
    if digest!=body.approval_digest:raise HTTPException(409,"Plan changed; review again")
    results=[]; state="completed"
    for index,step in enumerate(steps):
        try:
            value=await agent.tool(step["tool"],step["args"])
            if step["tool"]=="compute_graph" and not proof.check_graph(step["args"]["graph_json"],value):raise ValueError("Graph postconditions failed")
            results.append({"index":index,"tool":step["tool"],"status":"completed","output":value})
        except Exception as exc:
            results.append({"index":index,"tool":step["tool"],"status":"failed","error":str(exc)[:180]})
            state="failed";break
    return {"state":state,"results":results,"receipt":{"schema":"elliot.public-compute.v1","plan_digest":digest,"result_digest":agent.digest(results),"attestation":"unsigned; mathematical graph checks on server"},"receipt_valid":False,"graph_verified":state=="completed" and any(s["tool"]=="compute_graph" for s in steps)}

@app.get("/api/public/models")
async def models(q:str=Query(min_length=1,max_length=100)):
    try:return await integrations.hf_models(q)
    except integrations.IntegrationUnavailable as exc:raise HTTPException(502,str(exc)) from exc

@app.get("/api/public/discover")
async def discover(q:str=Query(min_length=3,max_length=180)):
    try:return await integrations.search_agents(q)
    except integrations.IntegrationUnavailable as exc:raise HTTPException(502,str(exc)) from exc

@app.post("/mcp")
async def mcp(request:Request):
    origin=request.headers.get("origin")
    if origin and origin!=str(request.base_url).rstrip("/"):raise HTTPException(403,"Origin not allowed")
    raw=await request.body()
    if len(raw)>32768:raise HTTPException(413,"Request too large")
    try:data=json.loads(raw)
    except ValueError:return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Parse error"}},status_code=400)
    if not isinstance(data,dict) or data.get("jsonrpc")!="2.0" or not isinstance(data.get("method"),str) or not isinstance(data.get("params",{}),dict):
        return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Invalid request"}},status_code=400)
    if "id" not in data:return Response(status_code=202)
    rid,method,params=data["id"],data["method"],data.get("params",{})
    if method=="initialize":result={"protocolVersion":"2025-03-26","capabilities":{"tools":{"listChanged":False}},"serverInfo":{"name":"elliot-public-compute","version":"0.2.0"}}
    elif method=="ping":result={}
    elif method=="tools/list":result={"tools":tool_catalog()}
    elif method=="tools/call":
        name=params.get("name","")
        try:
            if not isinstance(name,str) or not name.startswith("elliot_") or name[7:] not in TOOLS:raise ValueError("Tool unavailable in public scope")
            value=await agent.tool(name[7:],params.get("arguments",{}))
            result={"content":[{"type":"text","text":json.dumps(value)}],"isError":False}
        except Exception as exc:result={"content":[{"type":"text","text":str(exc)[:180]}],"isError":True}
    else:return {"jsonrpc":"2.0","id":rid,"error":{"code":-32601,"message":"Method not found"}}
    return {"jsonrpc":"2.0","id":rid,"result":result}
