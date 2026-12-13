import asyncio
import json
import os
import subprocess
import sys
import time
import hashlib
import hmac
import httpx
import pytest
from fastapi.testclient import TestClient
from elliot.studio.api import create_app
from elliot.studio.runtime import Runtime, Conflict
from elliot.studio.tools import invoke, canonical
from elliot.studio.provider import HuggingFace

OWNER='test-owner-credential-1234567890'
MCP='test-mcp-credential-123456789012'
AUTH={'Authorization':'Bearer '+OWNER}
MCP_AUTH={'Authorization':'Bearer '+MCP,'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-06-18'}

@pytest.fixture
def rt(tmp_path,monkeypatch):
    monkeypatch.setenv('ELLIOT_API_KEY',OWNER);monkeypatch.setenv('ELLIOT_MCP_KEY',MCP)
    monkeypatch.setenv('ELLIOT_STUDIO_HOSTS','testserver,127.0.0.1,localhost')
    monkeypatch.delenv('HF_TOKEN',raising=False);monkeypatch.delenv('ELLIOT_HF_MODEL',raising=False)
    return Runtime(tmp_path/'studio.db')

@pytest.fixture
def client(rt): return TestClient(create_app(rt))

def create(client,mode='audit',values=None):
    res=client.post('/api/missions',headers=AUTH,json={'goal':'Audit measured response times','mode':mode,'values':values if values is not None else [120,240,310,180],'limit':250,'evidence':'milliseconds'})
    assert res.status_code==201,res.text
    return res.json()

def approve(client,m):
    return client.post('/api/missions/'+m['id']+'/approve',headers=AUTH,json={'spec_sha256':m['spec_sha256']})

def advance(client,m): return client.post('/api/missions/'+m['id']+'/advance',headers=AUTH)

def rpc(client,method,params=None,rid=1,headers=MCP_AUTH):
    body={'jsonrpc':'2.0','method':method,'params':params or {}}
    if rid is not None: body['id']=rid
    return client.post('/mcp',headers=headers,json=body)

def test_real_native_audit_and_restart(rt,client):
    m=create(client);assert m['state']=='awaiting_approval';assert advance(client,m).status_code==409
    assert approve(client,m).status_code==200;assert approve(client,m).status_code==409
    for _ in range(3):
        response=advance(client,m);assert response.status_code==200,response.text;m=response.json()
    assert m['state']=='completed' and m['receipt_valid'] and m['turns']==3
    outputs=[e['payload']['output'] for e in m['events'] if e['kind']=='tool.result']
    assert outputs[0]['mean']==212.5 and outputs[1]['exceedance_count']==1 and outputs[1]['exceedances']==[{'index':2,'value':310}]
    body={k:v for k,v in m['receipt'].items() if k!='hmac_sha256'}
    assert hmac.new(rt.receipt_key,canonical(body).encode(),hashlib.sha256).hexdigest()==m['receipt']['hmac_sha256']
    restarted=Runtime(rt.path); assert restarted.get(m['id'])==m
    assert advance(client,m).status_code==409
    with rt.db() as c:c.execute("UPDATE studio_missions SET final='modified' WHERE id=?",(m['id'],))
    assert not restarted.get(m['id'])['receipt_valid']

def test_auth_and_request_limits(client):
    assert client.get('/api/missions').status_code==401
    assert client.get('/api/missions',headers={'Authorization':'Bearer '+MCP}).status_code==401
    assert rpc(client,'tools/list',headers={'Authorization':'Bearer '+OWNER}).status_code==401
    assert client.get('/health',headers={'host':'evil.test'}).status_code==421
    assert client.get('/api/status',headers={**AUTH,'origin':'https://evil.test'}).status_code==403
    assert client.post('/api/missions',headers=AUTH,content='x'*70000).status_code==413
    assert client.get('/').headers['content-security-policy'].startswith("default-src 'self'")
    assert client.get('/api/status',headers=AUTH).json()['hf']['live_verified'] is False

def test_validation_and_stale_approval(client):
    for values in [[True],['1'],[1e15]]:
        assert client.post('/api/missions',headers=AUTH,json={'goal':'Audit','mode':'audit','values':values,'limit':2}).status_code==422
    m=create(client)
    assert client.post('/api/missions/'+m['id']+'/approve',headers=AUTH,json={'spec_sha256':'a'*64}).status_code==409
    assert client.post('/api/missions/'+m['id']+'/cancel',headers=AUTH).json()['receipt_valid']

def test_expired_lease_recovery(rt,client):
    m=create(client);approve(client,m);m=advance(client,m).json()
    with rt.db() as c:c.execute("UPDATE studio_missions SET state='running', turns=2,lease='dead',lease_until=? WHERE id=?",(time.time()-1,m['id']))
    assert client.get('/api/missions/'+m['id'],headers=AUTH).json()['lease_expired']
    assert client.post('/api/missions/'+m['id']+'/recover',headers=AUTH).json()['state']=='interrupted'
    assert client.post('/api/missions/'+m['id']+'/resume',headers=AUTH).json()['state']=='ready'
    m=advance(client,m).json();m=advance(client,m).json()
    assert m['state']=='completed' and m['turns']==4
    assert len([e for e in m['events'] if e['kind']=='tool.result'])==3

def test_mcp_http_real_tools(client):
    r=rpc(client,'initialize',{'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':'tests','version':'1'}})
    assert r.json()['result']['protocolVersion']=='2025-06-18'
    assert rpc(client,'notifications/initialized',rid=None).status_code==202
    assert len(rpc(client,'tools/list').json()['result']['tools'])==6
    r=rpc(client,'tools/call',{'name':'elliot_threshold','arguments':{'values':[1,5,8],'limit':5}}).json()['result']
    assert not r['isError'] and json.loads(r['content'][0]['text'])['exceedance_count']==1
    assert rpc(client,'tools/call',{'name':'save_memory','arguments':{}}).json()['result']['isError']
    assert rpc(client,'tools/call',{'name':'elliot_summarize','arguments':{'values':[True]}}).json()['result']['isError']
    assert rpc(client,'unknown').json()['error']['code']==-32601
    assert client.get('/mcp',headers=MCP_AUTH).status_code==405
    assert rpc(client,'tools/list',headers={**MCP_AUTH,'MCP-Protocol-Version':'invalid'}).status_code==400

def test_mcp_stdio_subprocess():
    requests=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':'test','version':'1'}}},{'jsonrpc':'2.0','method':'notifications/initialized'},{'jsonrpc':'2.0','id':2,'method':'tools/list'},{'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'elliot_fingerprint','arguments':{'text':'Elliot'}}}]
    p=subprocess.run([sys.executable,'-m','elliot.studio.mcp_server'],input='\n'.join(map(json.dumps,requests))+'\n',text=True,capture_output=True,timeout=5,check=True)
    rows=[json.loads(s) for s in p.stdout.splitlines()];assert len(rows)==3
    assert rows[0]['result']['serverInfo']['name']=='elliot-native-audit'
    assert len(rows[1]['result']['tools'])==6
    assert json.loads(rows[2]['result']['content'][0]['text'])['sha256']==hashlib.sha256(b'Elliot').hexdigest()

def test_hf_unconfigured(client):
    m=create(client,'hf');assert approve(client,m).status_code==409
    assert advance(client,m).status_code==409

@pytest.fixture
def hf_env(monkeypatch):
    monkeypatch.setenv('HF_TOKEN','contract-test-token');monkeypatch.setenv('ELLIOT_HF_MODEL','org/model:provider')

def test_hf_contract_and_iterative_tools(rt,hf_env):
    calls=[]
    def handler(req):
        assert str(req.url)=='https://router.huggingface.co/v1/chat/completions'
        assert req.headers['authorization']=='Bearer contract-test-token'
        data=json.loads(req.content);calls.append(data)
        assert data['model']=='org/model:provider' and data['max_tokens']==800
        assert len(data['tools'])==3
        if len(calls)==1:
            msg={'role':'assistant','content':None,'tool_calls':[{'id':'call_1','type':'function','function':{'name':'elliot_summarize','arguments':'{"values":[120,240,310,180]}'}}]}
        elif len(calls)==2:
            assert data['messages'][-1]['role']=='tool' and json.loads(data['messages'][-1]['content'])['mean']==212.5
            msg={'role':'assistant','content':None,'tool_calls':[{'id':'call_2','type':'function','function':{'name':'elliot_threshold','arguments':'{"values":[120,240,310,180],"limit":250}'}}]}
        else:
            assert json.loads(data['messages'][-1]['content'])['exceedance_count']==1
            msg={'role':'assistant','content':'Contract-test final: one observation exceeds the limit.'}
        return httpx.Response(200,json={'id':'contract-'+str(len(calls)),'model':'org/model:provider','choices':[{'message':msg,'finish_reason':'stop'}],'usage':{'total_tokens':42}})
    rt.provider=HuggingFace(httpx.MockTransport(handler));client=TestClient(create_app(rt))
    m=create(client,'hf');assert approve(client,m).status_code==200
    for _ in range(3):m=advance(client,m).json()
    assert m['state']=='completed' and m['receipt_valid'] and len(calls)==3
    assert len([e for e in m['events'] if e['kind']=='tool.result'])==2
    assert all('contract-test-token' not in json.dumps(e) for e in m['events'])

def test_hf_denies_unknown_tool_and_provider_failure(rt,hf_env):
    def handler(req): return httpx.Response(200,json={'choices':[{'message':{'tool_calls':[{'type':'function','id':'bad','function':{'name':'shell','arguments':'{}'}}]}}]})
    rt.provider=HuggingFace(httpx.MockTransport(handler));client=TestClient(create_app(rt));m=create(client,'hf');approve(client,m);m=advance(client,m).json()
    assert m['state']=='failed' and not any(e['kind']=='tool.result' for e in m['events']) and m['receipt_valid']
    rt.provider=HuggingFace(httpx.MockTransport(lambda req:httpx.Response(503,text='bad')));m=create(client,'hf');approve(client,m);m=advance(client,m).json()
    assert m['state']=='failed' and 'no answer fabricated' in m['final']

def test_concurrent_claim(rt,hf_env):
    async def run():
        started=asyncio.Event();release=asyncio.Event()
        async def handler(req):
            started.set();await release.wait();return httpx.Response(503)
        rt.provider=HuggingFace(httpx.MockTransport(handler))
        m=rt.create('Audit','hf',[1],2,'');rt.approve(m['id'],m['spec_sha256'])
        first=asyncio.create_task(rt.advance(m['id']));await started.wait()
        with pytest.raises(Conflict): await rt.advance(m['id'])
        release.set();result=await first;assert result['turns']==1 and result['state']=='failed'
    asyncio.run(run())

def test_model_budget_and_unsubstantiated_final(rt,hf_env):
    def handler(req):return httpx.Response(200,json={'choices':[{'message':{'content':'Unsupported final'}}]})
    rt.provider=HuggingFace(httpx.MockTransport(handler));client=TestClient(create_app(rt));m=create(client,'hf');approve(client,m);m=advance(client,m).json();assert m['state']=='failed' and 'without tool evidence' in m['final']
    def endless(req):return httpx.Response(200,json={'choices':[{'message':{'tool_calls':[{'id':'id','type':'function','function':{'name':'elliot_fingerprint','arguments':'{"text":"x"}'}}]}}]})
    rt.provider=HuggingFace(httpx.MockTransport(endless));m=create(client,'hf');approve(client,m)
    for _ in range(6):m=advance(client,m).json()
    assert m['state']=='failed' and m['turns']==6 and m['receipt_valid']

def test_same_mcp_key_rejected(client,monkeypatch):
    monkeypatch.setenv('ELLIOT_MCP_KEY',OWNER)
    assert rpc(client,'tools/list',headers={**MCP_AUTH,'Authorization':'Bearer '+OWNER}).status_code==503


def test_mount_preserves_parent_routes(rt):
    from fastapi import FastAPI
    parent=FastAPI()
    @parent.get('/')
    def root():return {'legacy':'untouched'}
    parent.mount('/studio',create_app(rt))
    c=TestClient(parent)
    assert c.get('/').json()=={'legacy':'untouched'}
    assert 'Mission control' in c.get('/studio/').text
    assert c.get('/studio/assets/studio.js').status_code==200
    assert c.get('/studio/api/status',headers=AUTH).status_code==200


def test_receipt_key_persists_operator_rotation(rt,client,monkeypatch):
    m=create(client);approve(client,m)
    for _ in range(3):m=advance(client,m).json()
    monkeypatch.setenv('ELLIOT_API_KEY','another-operator-key-123456789')
    new=Runtime(rt.path)
    assert new.get(m['id'])['receipt_valid']
    assert new.receipt_key==rt.receipt_key
    assert (rt.path.with_name(rt.path.name+'.receipt-key').stat().st_mode & 0o777)==0o600


def test_hf_scope_cannot_change_approved_dataset(rt,hf_env):
    def handler(req):return httpx.Response(200,json={'choices':[{'message':{'tool_calls':[{'type':'function','id':'changed','function':{'name':'elliot_summarize','arguments':'{"values":[999]}'}}]}}]})
    rt.provider=HuggingFace(httpx.MockTransport(handler));c=TestClient(create_app(rt));m=create(c,'hf');approve(c,m);m=advance(c,m).json()
    assert m['state']=='failed' and 'differ from approved' in m['final']
    assert not any(e['kind']=='tool.result' for e in m['events'])


def test_export_replay(rt,client):
    from elliot.studio.verify_export import verify
    m=create(client);approve(client,m)
    for _ in range(3):m=advance(client,m).json()
    check=verify(m,rt.receipt_key);assert check['all_consistent'] and check['signature_verified'] and check['tools_replayed']==3
    assert verify(m)['signature_verified'] is None
    m['events'][3]['payload']['output']['mean']=0
    check=verify(m,rt.receipt_key);assert not check['all_consistent']
