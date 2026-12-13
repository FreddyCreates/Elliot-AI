import asyncio
import copy
import hashlib
import json
import threading
import time
import pytest
from fastapi.testclient import TestClient
from elliot.studio.api import create_app
from elliot.studio.runtime import Runtime,Conflict,digest
from elliot.studio import workflow,portable
from elliot.studio.tools import invoke,canonical
from elliot.studio.verify_export import verify

KEY='test-workflow-owner-credential-123456'
AUTH={'Authorization':'Bearer '+KEY}
MCP={'Authorization':'Bearer test-workflow-mcp-credential-123456','Accept':'application/json, text/event-stream'}

@pytest.fixture
def runtime(tmp_path,monkeypatch):
    monkeypatch.setenv('ELLIOT_API_KEY',KEY)
    monkeypatch.setenv('ELLIOT_MCP_KEY','test-workflow-mcp-credential-123456')
    monkeypatch.setenv('ELLIOT_STUDIO_HOSTS','testserver')
    return Runtime(tmp_path/'workspace.sqlite3')

def graph():return workflow.comparison([180,200,240,220],[120,240,310,180],250)
def create(rt,g=None):return rt.create('Compare latency','workflow',[],None,'synthetic test inputs',g or graph())
def advance(rt,m):return asyncio.run(rt.advance(m['id']))
def approve(rt,m):return rt.approve(m['id'],m['spec_sha256'])

def test_comparison_real_wave_parallelism_and_dependencies(runtime,monkeypatch):
    barrier=threading.Barrier(4,timeout=4);threads=set();original=workflow.invoke
    def guarded(name,args):
        if name!='elliot_delta':threads.add(threading.get_ident());barrier.wait()
        return original(name,args)
    monkeypatch.setattr(workflow,'invoke',guarded)
    m=create(runtime);approve(runtime,m);m=advance(runtime,m)
    assert len(threads)==4 and m['state']=='ready'
    assert len([e for e in m['events'] if e['kind']=='tool.result'])==4
    monkeypatch.setattr(workflow,'invoke',original)
    m=advance(runtime,m);assert m['state']=='completed' and m['receipt_valid'] and m['turns']==2
    out=json.loads(m['final'])['outputs'];assert out['change']['baseline']==210 and out['change']['current']==212.5
    assert out['change']['difference']==2.5 and out['p95']['value']==299.5 and out['threshold']['exceedance_count']==1
    assert verify(m)['checks']['approved_workflow_trace']


def test_library_api_and_persistence(runtime):
    c=TestClient(create_app(runtime));assert c.get('/api/workflows').status_code==401
    r=c.post('/api/workflows/compose/comparison',headers=AUTH,json={'baseline':[180,200,240,220],'current':[120,240,310,180],'limit':250});assert r.status_code==200
    assert r.json()['waves']==[['baseline','current','p95','threshold'],['change']]
    saved=c.post('/api/workflows',headers=AUTH,json={'name':'Latency comparison','graph':r.json()['graph']});assert saved.status_code==201
    w=saved.json();new=Runtime(runtime.path);assert new.get_workflow(w['id'])==w
    assert new.list_workflows()[0]['graph_digest']==digest(graph())
    c=TestClient(create_app(new));m=c.post('/api/workflows/'+w['id']+'/missions',headers=AUTH,json={'goal':'Audit new run'}).json()
    assert m['spec']['graph']==graph() and m['state']=='awaiting_approval'
    assert c.post('/api/missions/'+m['id']+'/advance',headers=AUTH).status_code==409
    assert c.post('/api/missions/'+m['id']+'/approve',headers=AUTH,json={'spec_sha256':'0'*64}).status_code==409
    approve(new,m);m=advance(new,m);m=advance(new,m);assert m['state']=='completed'
    assert c.get('/api/missions/'+m['id']+'/proof',headers=MCP).status_code==401
    r=c.get('/api/missions/'+m['id']+'/proof',headers=AUTH);assert r.status_code==200
    pin=c.get('/api/proof/key',headers=AUTH).json()['public_key'];assert portable.check(r.json(),pin)['valid']
    assert Runtime(runtime.path).get(m['id'])==m


@pytest.mark.parametrize('mutation',[
 lambda g:g['nodes'][0].update(tool='shell'),
 lambda g:g['nodes'][1].update(id='baseline'),
 lambda g:g['nodes'][-1]['arguments'].update(baseline={'$ref':'missing.mean'}),
 lambda g:g['nodes'][-1]['arguments'].update(baseline={'$ref':'change.difference'}),
 lambda g:g['nodes'][-1]['arguments'].update(baseline={'$ref':'p95.method'}),
 lambda g:g['nodes'][0]['arguments'].update(values=[True]),
 lambda g:g['nodes'].append({'id':'extra','tool':'elliot_trend','arguments':{'values':[1,2]}}),
])
def test_graph_policy_denials(runtime,mutation):
    g=graph();mutation(g)
    with pytest.raises(ValueError):create(runtime,g)
    assert runtime.list()==[]


def test_atomic_wave_failure(runtime):
    g={'version':workflow.VERSION,'nodes':[{'id':'valid','tool':'elliot_trend','arguments':{'values':[1,2,3]}},{'id':'invalid','tool':'elliot_percentile','arguments':{'values':[1,2,3],'percentile':101}}]}
    m=create(runtime,g);approve(runtime,m);m=advance(runtime,m)
    assert m['state']=='failed' and m['receipt_valid'] and not [e for e in m['events'] if e['kind']=='tool.result']
    assert verify(m)['all_consistent']


def test_workflow_recovery_no_committed_node_replay(runtime):
    m=create(runtime);approve(runtime,m);m=advance(runtime,m)
    with runtime.db() as c:c.execute("UPDATE studio_missions SET state='running',turns=2,lease='crashed',lease_until=? WHERE id=?",(time.time()-1,m['id']))
    runtime=Runtime(runtime.path);runtime.recover(m['id']);runtime.resume(m['id']);m=advance(runtime,m)
    assert m['state']=='completed' and m['turns']==3
    assert [e['payload']['node_id'] for e in m['events'] if e['kind']=='tool.result']==['baseline','current','p95','threshold','change']
    assert verify(m)['all_consistent']


def test_signature_and_semantic_tamper(runtime):
    m=create(runtime);approve(runtime,m);m=advance(runtime,m);m=advance(runtime,m)
    bundle=portable.export(runtime,m['id']);pin=portable.public_key(runtime)
    assert portable.check(bundle,pin)['workflow_trace_verified']
    assert not portable.check(bundle,'0'*64)['valid']
    changed=copy.deepcopy(bundle);changed['mission']['spec']['goal']='not approved'
    assert not portable.check(changed,pin)['valid']
    # Even if the controller re-signs a numerically correct but unauthorized
    # alternate argument, exact DAG provenance must reject the trace.
    changed=copy.deepcopy(bundle);doc=changed['mission'];event=next(e for e in doc['events'] if e['kind']=='tool.result' and e['payload']['node_id']=='change')
    event['payload']['arguments']['baseline']=200
    event['payload']['output']=invoke('elliot_delta',event['payload']['arguments'])
    doc['receipt']['events_sha256']=digest(doc['events'])
    body={k:v for k,v in changed.items() if k!='signature'}
    changed['signature']=portable.signing_key(runtime).sign(canonical(body).encode()).hex()
    assert not portable.check(changed,pin)['valid']
    assert portable.public_key(Runtime(runtime.path))==pin
    assert runtime.path.with_name(runtime.path.name+'.proof-key').stat().st_mode&0o777==0o600


def test_extended_tools_mcp(runtime):
    c=TestClient(create_app(runtime));r=c.post('/mcp',headers=MCP,json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'elliot_trend','arguments':{'values':[1,3,5,7]}}})
    result=r.json()['result'];assert not result['isError'];out=json.loads(result['content'][0]['text']);assert out['slope_per_observation']==2 and out['r_squared']==1
    assert invoke('elliot_delta',{'baseline':0,'current':5})['percent_change'] is None
    assert invoke('elliot_percentile',{'values':[1,2,3,4],'percentile':50})['value']==2.5
    with pytest.raises(ValueError):invoke('elliot_delta',{'baseline':1e-320,'current':1e12})
