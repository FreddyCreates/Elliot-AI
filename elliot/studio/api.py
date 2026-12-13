"""Local-first single-operator Studio API, also mountable alongside the original app."""
import hmac
import os
from pathlib import Path
from fastapi import FastAPI, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, StrictFloat, StrictInt
from .runtime import Runtime, Conflict, Missing
from .tools import schemas
from . import workflow, portable
from .mcp_server import dispatch, error, VERSIONS

STATIC=Path(__file__).parent/'static'

class Limits:
    def __init__(self,app): self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']!='http': return await self.app(scope,receive,send)
        headers=dict(scope['headers'])
        host=headers.get(b'host',b'').decode('latin1').lower()
        allowed=os.getenv('ELLIOT_STUDIO_HOSTS','localhost,127.0.0.1,[::1]').split(',')
        if not any(host==h or (host.startswith(h+':') and host[len(h)+1:].isdigit()) for h in allowed if h):
            return await JSONResponse({'detail':'Host not allowed'},status_code=421)(scope,receive,send)
        origin=headers.get(b'origin',b'').decode('latin1')
        allowed_origins={'http://'+host,'https://'+host,*filter(None,os.getenv('ELLIOT_STUDIO_ORIGINS','').split(','))}
        if origin and origin not in allowed_origins:
            return await JSONResponse({'detail':'Origin not allowed'},status_code=403)(scope,receive,send)
        if scope['method'] in ('POST','PUT','PATCH'):
            chunks=[]; total=0
            while True:
                msg=await receive()
                if msg['type']=='http.disconnect': return
                part=msg.get('body',b''); total+=len(part)
                if total>65536: return await JSONResponse({'detail':'Request too large'},status_code=413)(scope,receive,send)
                chunks.append(part)
                if not msg.get('more_body'): break
            sent=False
            async def replay():
                nonlocal sent
                if sent: return await receive()
                sent=True; return {'type':'http.request','body':b''.join(chunks),'more_body':False}
        else: replay=receive
        async def secure_send(msg):
            if msg['type']=='http.response.start':
                msg['headers'] += [(b'x-content-type-options',b'nosniff'),(b'x-frame-options',b'DENY'),(b'referrer-policy',b'no-referrer'),(b'cache-control',b'no-store'),(b'content-security-policy',b"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")]
            await send(msg)
        await self.app(scope,replay,secure_send)

def check(authorization,key_name):
    key=os.getenv(key_name,'')
    if len(key)<24 or (key_name=='ELLIOT_MCP_KEY' and key==os.getenv('ELLIOT_API_KEY')):
        raise HTTPException(503,'Configure a distinct 24+ character credential')
    if not authorization or not hmac.compare_digest(authorization.encode(),('Bearer '+key).encode()):
        raise HTTPException(401,'Invalid credential',headers={'WWW-Authenticate':'Bearer'})

def owner(authorization:str|None=Header(None)): check(authorization,'ELLIOT_API_KEY')
def mcp_auth(authorization:str|None=Header(None)): check(authorization,'ELLIOT_MCP_KEY')

class Mission(BaseModel):
    model_config=ConfigDict(extra='forbid')
    goal:str=Field(min_length=3,max_length=2000)
    mode:str=Field(pattern='^(audit|hf|workflow)$')
    values:list[StrictFloat|StrictInt]=Field(default_factory=list,max_length=256)
    limit:StrictFloat|StrictInt|None=None
    evidence:str=Field(default='',max_length=6000)
    graph:dict|None=None

class Approval(BaseModel):
    model_config=ConfigDict(extra='forbid')
    spec_sha256:str=Field(pattern='^[0-9a-f]{64}$')

class SavedWorkflow(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name:str=Field(min_length=1,max_length=100)
    graph:dict

class WorkflowRun(BaseModel):
    model_config=ConfigDict(extra='forbid')
    goal:str=Field(min_length=3,max_length=2000)
    evidence:str=Field(default='',max_length=6000)

class Comparison(BaseModel):
    model_config=ConfigDict(extra='forbid')
    baseline:list[StrictFloat|StrictInt]=Field(min_length=1,max_length=256)
    current:list[StrictFloat|StrictInt]=Field(min_length=1,max_length=256)
    limit:StrictFloat|StrictInt

def create_app(runtime=None):
    app=FastAPI(title='Elliot Studio',version='0.3.0',docs_url=None,redoc_url=None,openapi_url=None)
    app.add_middleware(Limits)
    app.mount('/assets',StaticFiles(directory=STATIC),name='studio-assets')
    def engine():
        if runtime is not None: return runtime
        # Initialize on demand (also works when mounted in existing ASGI app).
        return Runtime()
    @app.exception_handler(Conflict)
    async def conflict(request,e): return JSONResponse({'detail':str(e)},status_code=409)
    @app.exception_handler(Missing)
    async def missing(request,e): return JSONResponse({'detail':str(e)},status_code=404)
    @app.exception_handler(ValueError)
    async def invalid(request,e): return JSONResponse({'detail':str(e)[:250]},status_code=422)
    @app.get('/')
    def home(): return FileResponse(STATIC/'index.html')
    @app.get('/health')
    def health():
        return {'service':'elliot-studio','status':'ok','operator_configured':len(os.getenv('ELLIOT_API_KEY',''))>=24}
    @app.get('/api/status',dependencies=[Depends(owner)])
    def status():
        r=engine()
        return {'native_python':'available','hf':{'configured':r.provider.configured,'model':r.provider.model,'live_verified':False},'mcp':{'configured':len(os.getenv('ELLIOT_MCP_KEY',''))>=24 and os.getenv('ELLIOT_MCP_KEY')!=os.getenv('ELLIOT_API_KEY'),'versions':list(VERSIONS)},'tools':schemas(),'storage':'sqlite-wal','scope':'single operator'}
    @app.get('/api/workflows',dependencies=[Depends(owner)])
    def workflows(): return engine().list_workflows()
    @app.post('/api/workflows',dependencies=[Depends(owner)],status_code=201)
    def save_workflow(body:SavedWorkflow): return engine().save_workflow(body.name,body.graph)
    @app.post('/api/workflows/compose/comparison',dependencies=[Depends(owner)])
    def comparison(body:Comparison):
        graph=workflow.comparison(body.baseline,body.current,body.limit)
        waves=workflow.parse(graph)
        return {'graph':graph,'waves':[[n['id'] for n in w] for w in waves]}
    @app.get('/api/workflows/{wid}',dependencies=[Depends(owner)])
    def workflow_get(wid:str): return engine().get_workflow(wid)
    @app.post('/api/workflows/{wid}/missions',dependencies=[Depends(owner)],status_code=201)
    def workflow_run(wid:str,body:WorkflowRun): return engine().instantiate_workflow(wid,body.goal,body.evidence)
    @app.get('/api/proof/key',dependencies=[Depends(owner)])
    def proof_key():return {'public_key':portable.public_key(engine()),'schema':portable.SCHEMA}
    @app.get('/api/missions/{mid}/proof',dependencies=[Depends(owner)])
    def proof(mid:str):return portable.export(engine(),mid)
    @app.get('/api/missions',dependencies=[Depends(owner)])
    def list_missions(): return engine().list()
    @app.post('/api/missions',dependencies=[Depends(owner)],status_code=201)
    def create(body:Mission): return engine().create(**body.model_dump())
    @app.get('/api/missions/{mid}',dependencies=[Depends(owner)])
    def get(mid:str): return engine().get(mid)
    @app.post('/api/missions/{mid}/approve',dependencies=[Depends(owner)])
    def approve(mid:str,body:Approval): return engine().approve(mid,body.spec_sha256)
    @app.post('/api/missions/{mid}/advance',dependencies=[Depends(owner)])
    async def advance(mid:str): return await engine().advance(mid)
    @app.post('/api/missions/{mid}/recover',dependencies=[Depends(owner)])
    def recover(mid:str): return engine().recover(mid)
    @app.post('/api/missions/{mid}/resume',dependencies=[Depends(owner)])
    def resume(mid:str): return engine().resume(mid)
    @app.post('/api/missions/{mid}/cancel',dependencies=[Depends(owner)])
    def cancel(mid:str): return engine().cancel(mid)
    @app.post('/mcp',dependencies=[Depends(mcp_auth)])
    async def mcp(request:Request):
        accept=request.headers.get('accept','')
        if 'application/json' not in accept or 'text/event-stream' not in accept:
            raise HTTPException(406,'Accept application/json and text/event-stream')
        if request.headers.get('content-type','').split(';')[0].strip()!='application/json':
            raise HTTPException(415,'Use application/json')
        version=request.headers.get('mcp-protocol-version')
        if version and version not in VERSIONS: raise HTTPException(400,'Unsupported MCP protocol version')
        try: req=await request.json()
        except (ValueError,UnicodeError,RecursionError): return JSONResponse(error(None,-32700,'Parse error'),status_code=400)
        response=dispatch(req)
        if response is None: return Response(status_code=202)
        return JSONResponse(response)
    @app.get('/mcp',dependencies=[Depends(mcp_auth)])
    def mcp_get(): return Response(status_code=405,headers={'Allow':'POST'})
    @app.delete('/mcp',dependencies=[Depends(mcp_auth)])
    def mcp_delete(): return Response(status_code=405,headers={'Allow':'POST'})
    return app

app=create_app()
