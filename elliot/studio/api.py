"""Local-first single-operator Studio API, also mountable alongside the original app."""
import hmac
import os
import html
import json
from pathlib import Path
from fastapi import FastAPI, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, HTMLResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, StrictFloat, StrictInt
from .runtime import Runtime, Conflict, Missing
from .provider import ProviderError
from .tools import schemas
from . import workflow, portable, usecases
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

OWNER_BEARER=HTTPBearer(auto_error=False,scheme_name='OperatorBearer',description='Private operator credential; never share it with external agents.')
MCP_BEARER=HTTPBearer(auto_error=False,scheme_name='MCPBearer',description='Distinct read-only MCP credential.')
def owner(credentials:HTTPAuthorizationCredentials|None=Depends(OWNER_BEARER)):
    check(('Bearer '+credentials.credentials) if credentials else None,'ELLIOT_API_KEY')
def mcp_auth(credentials:HTTPAuthorizationCredentials|None=Depends(MCP_BEARER)):
    check(('Bearer '+credentials.credentials) if credentials else None,'ELLIOT_MCP_KEY')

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

class UseCaseRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    values:list[StrictFloat|StrictInt]=Field(min_length=1,max_length=256,description='Current numeric observations, ordered for trend analysis.')
    baseline:list[StrictFloat|StrictInt]|None=Field(default=None,min_length=1,max_length=256,description='Comparable reference observations; required by comparison recipes.')
    limit:StrictFloat|StrictInt|None=Field(default=None,description='Upper threshold. A value equal to this limit is not an exceedance.')
    percentile:StrictFloat|StrictInt=Field(default=95,ge=0,le=100)
    goal:str|None=Field(default=None,min_length=3,max_length=2000)
    evidence:str=Field(default='',max_length=6000,description='Units, provenance and context for these observations.')

def create_app(runtime=None):
    app=FastAPI(title='Elliot Studio API',version='0.4.0',docs_url=None,redoc_url=None,openapi_url='/openapi.json',
                description='Approve an immutable plan, execute bounded Python tools or model tool calls, and export signed persistent evidence. Single operator; separate MCP credential.')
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
    @app.exception_handler(ProviderError)
    async def provider_configuration(request,e): return JSONResponse({'detail':str(e)[:250]},status_code=422)
    @app.get('/')
    def home(): return FileResponse(STATIC/'index.html')
    @app.get('/docs',response_class=HTMLResponse,include_in_schema=False)
    def api_docs():
        # A fully local API reference: no CDN, third-party scripts, or relaxed CSP.
        schema=app.openapi()
        rows=''.join('<tr><td><code>'+method.upper()+'</code></td><td><code>'+html.escape(path)+'</code></td><td>'+html.escape(operation.get('summary',''))+'</td></tr>'
                     for path,methods in schema['paths'].items() for method,operation in methods.items())
        example=json.dumps(usecases.catalog()[1]['example'],indent=2)
        return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Elliot API reference</title><link rel="stylesheet" href="assets/studio.css"></head><body><main class="api-reference"><h1>Elliot Studio API</h1><p>Turn observations into approved work and durable evidence.</p><p><a href="./">Open Studio</a> · <a href="openapi.json">Download OpenAPI 3.1</a></p><h2>Authentication</h2><p>Send <code>Authorization: Bearer &lt;ELLIOT_API_KEY&gt;</code> for operator routes. The MCP endpoint accepts the separate <code>ELLIOT_MCP_KEY</code>. Keep credentials server-side.</p><h2>Execute a use case</h2><ol><li>GET <code>api/use-cases</code> to choose an example.</li><li>POST <code>api/use-cases/latency-slo/missions</code> with the JSON below.</li><li>Review the returned <code>spec</code>, then POST <code>api/missions/{id}/approve</code> with <code>{"spec_sha256":"returned digest"}</code>.</li><li>POST <code>api/missions/{id}/advance</code> while state is <code>ready</code>. Each request commits one bounded wave or model turn.</li><li>GET <code>api/missions/{id}/proof</code> and verify against a separately trusted controller public key.</li></ol><pre>'+html.escape(example)+'</pre><p>Inputs: at most 256 finite observations, magnitude at most 1e12. Workflows: at most 12 nodes, width 4, depth 6. State changes remain explicitly driven by the client. Retrying a completed advance is rejected; reload the mission before continuing.</p><h2>Endpoints</h2><table><thead><tr><th>Method</th><th>Path</th><th>Operation</th></tr></thead><tbody>'+rows+'</tbody></table><h2>Models</h2><p>Hugging Face routed inference uses HF_TOKEN and ELLIOT_HF_MODEL. Optional local OpenAI-compatible tool calling uses ELLIOT_MODEL_PROVIDER=local, ELLIOT_LOCAL_MODEL, and ELLIOT_LOCAL_BASE_URL (default http://127.0.0.1:11434/v1). Set ELLIOT_LOCAL_API_KEY only if your local server requires it. Each model mission binds the provider endpoint and model to the approval. Model support is provider-dependent; contract-tested integration does not mean a hosted inference run was verified.</p><h2>MCP</h2><p>POST JSON-RPC to <code>mcp</code> with <code>Accept: application/json, text/event-stream</code> and <code>MCP-Protocol-Version: 2025-06-18</code>. Supported operations: initialize, tools/list, tools/call. Six deterministic tools are also available through <code>python -m elliot.studio.mcp_server</code> over stdio.</p></main></body></html>'
    @app.get('/health')
    def health():
        return {'service':'elliot-studio','status':'ok','operator_configured':len(os.getenv('ELLIOT_API_KEY',''))>=24}
    @app.get('/api/status',dependencies=[Depends(owner)])
    def status():
        r=engine()
        provider={'kind':r.provider.kind,'label':r.provider.label,'configured':r.provider.configured,'model':r.provider.model,'tool_calling':True,'live_verified':False,'completed_run':r.latest_completed_model_run()}
        return {'native_python':'available','provider':provider,'hf':{'configured':r.provider.configured and r.provider.kind=='huggingface','model':r.provider.model if r.provider.kind=='huggingface' else '', 'live_verified':False},'mcp':{'configured':len(os.getenv('ELLIOT_MCP_KEY',''))>=24 and os.getenv('ELLIOT_MCP_KEY')!=os.getenv('ELLIOT_API_KEY'),'versions':list(VERSIONS)},'tools':schemas(),'storage':'sqlite-wal','scope':'single operator'}
    @app.get('/api/use-cases',dependencies=[Depends(owner)],tags=['Use cases'])
    def list_use_cases():
        """Discover practical recipes with labelled sample inputs and expected outputs."""
        return usecases.catalog()
    def compile_use_case(case_id,body):
        try: return usecases.compose(case_id,**body.model_dump())
        except KeyError: raise HTTPException(404,'Use case not found')
    @app.post('/api/use-cases/{case_id}/compose',dependencies=[Depends(owner)],tags=['Use cases'])
    def compose_use_case(case_id:str,body:UseCaseRequest):
        """Preview the exact workflow and parallel waves without creating or executing work."""
        return compile_use_case(case_id,body)
    @app.post('/api/use-cases/{case_id}/missions',dependencies=[Depends(owner)],status_code=201,tags=['Use cases'])
    def create_use_case_mission(case_id:str,body:UseCaseRequest):
        """Create an immutable recipe mission; execution still requires explicit digest approval."""
        compiled=compile_use_case(case_id,body)
        return engine().create(compiled['goal'],'workflow',[],None,compiled['evidence'],compiled['graph'])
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

