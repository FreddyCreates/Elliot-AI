"""Release acceptance: practical recipes, API contract, and model boundaries.

All model responses below are explicitly injected contract fixtures. These tests
do not make hosted inference calls or establish live model quality.
"""
import asyncio
import copy
import json
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from elliot.studio.api import create_app
from elliot.studio.runtime import Runtime, Conflict
from elliot.studio.provider import HuggingFace, LocalModel, ProviderError, configured_provider
from elliot.studio import portable, usecases


KEY='release-test-operator-credential-123456'
AUTH={'Authorization':'Bearer '+KEY}


@pytest.fixture
def runtime(tmp_path,monkeypatch):
    monkeypatch.setenv('ELLIOT_API_KEY',KEY)
    monkeypatch.setenv('ELLIOT_STUDIO_HOSTS','testserver')
    monkeypatch.delenv('ELLIOT_MODEL_PROVIDER',raising=False)
    monkeypatch.delenv('HF_TOKEN',raising=False)
    monkeypatch.delenv('ELLIOT_HF_MODEL',raising=False)
    return Runtime(tmp_path/'release.sqlite3')


@pytest.mark.parametrize('case',usecases.catalog(),ids=lambda c:c['id'])
def test_use_case_real_execution_persistence_and_proof(runtime,case):
    client=TestClient(create_app(runtime))
    preview=client.post('/api/use-cases/'+case['id']+'/compose',headers=AUTH,json=case['example'])
    assert preview.status_code==200,preview.text
    assert runtime.list()==[]
    response=client.post('/api/use-cases/'+case['id']+'/missions',headers=AUTH,json=case['example'])
    assert response.status_code==201,response.text
    m=response.json()
    assert m['spec']['graph']==preview.json()['graph'] and m['state']=='awaiting_approval'
    assert client.post('/api/missions/'+m['id']+'/advance',headers=AUTH).status_code==409
    approved=client.post('/api/missions/'+m['id']+'/approve',headers=AUTH,json={'spec_sha256':m['spec_sha256']})
    assert approved.status_code==200
    for _ in preview.json()['waves']:
        m=client.post('/api/missions/'+m['id']+'/advance',headers=AUTH).json()
    assert m['state']=='completed' and m['receipt_valid']
    out=json.loads(m['final'])['outputs']
    assert out['current']['sum']==sum(case['example']['values'])
    if case['id']=='budget-variance':
        assert out['change']['difference']==150 and out['change']['percent_change']==pytest.approx(100*150/2750)
    elif case['id']=='latency-slo':
        assert out['threshold']['exceedance_count']==1 and out['percentile']['value']==299.5
    elif case['id']=='sales-trend':
        assert out['trend']['slope_per_observation']>0
    elif case['id']=='quality-control':
        assert out['threshold']['exceedances']==[{'index':3,'value':0.7},{'index':5,'value':0.6}]
    else:
        assert out['change']['difference']>0
    assert Runtime(runtime.path).get(m['id'])==m
    bundle=client.get('/api/missions/'+m['id']+'/proof',headers=AUTH).json()
    assert portable.check(bundle,portable.public_key(runtime))['valid']
    bundle=copy.deepcopy(bundle);bundle['mission']['spec']['goal']='unapproved replacement'
    assert not portable.check(bundle,portable.public_key(runtime))['valid']


def test_catalog_docs_openapi_and_mounted_paths(runtime):
    app=create_app(runtime);client=TestClient(app)
    assert client.get('/api/use-cases').status_code==401
    catalog=client.get('/api/use-cases',headers=AUTH).json()
    assert len(catalog)==6 and all(c['mode']=='workflow' for c in catalog)
    schema=client.get('/openapi.json').json()
    assert schema['info']['version']=='0.4.0'
    assert schema['components']['securitySchemes']['OperatorBearer']['scheme']=='bearer'
    assert schema['paths']['/api/use-cases']['get']['security']==[{'OperatorBearer':[]}]
    assert schema['paths']['/mcp']['post']['security']==[{'MCPBearer':[]}]
    assert schema['components']['schemas']['UseCaseRequest']['properties']['values']['maxItems']==256
    docs=client.get('/docs')
    assert docs.status_code==200 and 'Download OpenAPI' in docs.text
    assert '<script' not in docs.text
    parent=FastAPI();parent.mount('/studio',app);mounted=TestClient(parent)
    assert mounted.get('/studio/docs').status_code==200
    assert mounted.get('/studio/openapi.json').status_code==200
    assert mounted.get('/studio/api/use-cases',headers=AUTH).status_code==200


@pytest.mark.parametrize('case_id,body',[
    ('budget-variance',{'values':[1,2],'baseline':[1]}),
    ('budget-variance',{'values':[1,2]}),
    ('latency-slo',{'values':[1,2],'baseline':[1,2]}),
    ('quality-control',{'values':[1],'limit':True}),
    ('sales-trend',{'values':[1]}),
    ('sales-trend',{'values':[1,2],'baseline':[1,2]}),
    ('sales-trend',{'values':[1,2],'limit':3}),
    ('sales-trend',{'values':[1,2],'percentile':101}),
    ('sales-trend',{'values':['1',2]}),
    ('sales-trend',{'values':[1e13,2]}),
    ('campaign-lift',{'values':[1,2],'baseline':[1,2],'run_now':True}),
])
def test_invalid_use_cases_do_not_create_missions(runtime,case_id,body):
    client=TestClient(create_app(runtime))
    response=client.post('/api/use-cases/'+case_id+'/missions',headers=AUTH,json=body)
    assert response.status_code==422,response.text
    assert runtime.list()==[]


def test_unknown_use_case_is_404(runtime):
    client=TestClient(create_app(runtime))
    assert client.post('/api/use-cases/unknown/missions',headers=AUTH,json={'values':[1]}).status_code==404


def test_local_provider_roundtrip_and_approval_binding(runtime,monkeypatch):
    monkeypatch.setenv('ELLIOT_LOCAL_MODEL','local-tool-model')
    monkeypatch.setenv('ELLIOT_LOCAL_BASE_URL','http://127.0.0.1:11434/v1')
    monkeypatch.setenv('ELLIOT_LOCAL_API_KEY','local-contract-key')
    requests=[]
    def handler(request):
        requests.append(json.loads(request.content))
        assert str(request.url)=='http://127.0.0.1:11434/v1/chat/completions'
        assert request.headers['Authorization']=='Bearer local-contract-key'
        assert 'tool_choice' not in requests[-1]
        if len(requests)==1:
            message={'tool_calls':[{'id':'summary','type':'function','function':{'name':'elliot_summarize','arguments':'{"values":[10,20,30]}'}}]}
        else:
            assert json.loads(requests[-1]['messages'][-1]['content'])['mean']==20
            message={'content':'Contract fixture: the mean of supplied observations is 20.'}
        return httpx.Response(200,json={'choices':[{'message':message,'finish_reason':'stop'}],'model':'local-tool-model','usage':{'total_tokens':60}})
    runtime.provider=LocalModel(httpx.MockTransport(handler))
    m=runtime.create('Summarize supplied observations','hf',[10,20,30],None,'Contract test only')
    assert m['spec']['provider']['kind']=='local'
    runtime.approve(m['id'],m['spec_sha256'])
    m=asyncio.run(runtime.advance(m['id']));assert m['state']=='ready'
    m=asyncio.run(runtime.advance(m['id']));assert m['state']=='completed' and m['receipt_valid']
    assert len(requests)==2
    recorded=runtime.latest_completed_model_run()
    assert recorded['id']==m['id'] and recorded['tool_results']==1 and recorded['verification']=='controller_receipt'
    assert TestClient(create_app(runtime)).get('/api/status',headers=AUTH).json()['provider']['completed_run']==recorded
    assert 'local-contract-key' not in json.dumps(m)
    assert portable.check(portable.export(runtime,m['id']),portable.public_key(runtime))['valid']
    m=runtime.create('Summarize again','hf',[10,20,30],None,'')
    monkeypatch.setenv('ELLIOT_LOCAL_BASE_URL','http://127.0.0.1:8080/v1')
    with pytest.raises(Conflict): runtime.approve(m['id'],m['spec_sha256'])
    monkeypatch.setenv('ELLIOT_LOCAL_BASE_URL','http://127.0.0.1:11434/v1')
    runtime.approve(m['id'],m['spec_sha256'])
    monkeypatch.setenv('ELLIOT_LOCAL_MODEL','changed-model')
    assert runtime.latest_completed_model_run() is None
    m=asyncio.run(runtime.advance(m['id']))
    assert m['state']=='failed' and 'provider changed' in m['final'] and len(requests)==2


def test_completed_run_requires_valid_receipt(runtime,monkeypatch):
    monkeypatch.setenv('ELLIOT_HF_MODEL','contract/model');monkeypatch.setenv('HF_TOKEN','contract-token')
    calls=[]
    def handler(req):
        calls.append(req)
        message=({'tool_calls':[{'id':'stats','type':'function','function':{'name':'elliot_summarize','arguments':'{"values":[1,2,3]}'}}]}
                 if len(calls)==1 else {'content':'Contract fixture final.'})
        return httpx.Response(200,json={'choices':[{'message':message}]})
    runtime.provider=HuggingFace(httpx.MockTransport(handler))
    m=runtime.create('Summarize observations','hf',[1,2,3],None,'')
    assert runtime.latest_completed_model_run() is None
    runtime.approve(m['id'],m['spec_sha256'])
    asyncio.run(runtime.advance(m['id']));assert runtime.latest_completed_model_run() is None
    m=asyncio.run(runtime.advance(m['id']));assert runtime.latest_completed_model_run()['id']==m['id']
    with runtime.db() as db:db.execute('UPDATE studio_missions SET final=? WHERE id=?',('tampered',m['id']))
    assert runtime.latest_completed_model_run() is None


@pytest.mark.parametrize('url',[
    'https://example.com/v1','http://169.254.169.254/v1','http://127.0.0.1:11434/private',
    'http://user:password@localhost:11434/v1','http://localhost:11434/v1?token=secret',
    'http://localhost:11434/v1#fragment','file:///v1','http://localhost:99999/v1',
])
def test_local_endpoint_policy(monkeypatch,url):
    monkeypatch.setenv('ELLIOT_LOCAL_MODEL','model')
    monkeypatch.setenv('ELLIOT_LOCAL_BASE_URL',url)
    provider=LocalModel()
    assert not provider.configured
    with pytest.raises(ProviderError): asyncio.run(provider.turn([], 'model'))


@pytest.mark.parametrize('payload',[
    [],{}, {'choices':[]},{'choices':[None]},
    {'choices':[{'message':'not an object'}]},
    {'choices':[{'message':{'content':'incomplete'},'finish_reason':'length'}]},
])
def test_provider_rejects_invalid_envelopes(monkeypatch,payload):
    monkeypatch.setenv('ELLIOT_HF_MODEL','contract/model')
    monkeypatch.setenv('HF_TOKEN','private-contract-token')
    provider=HuggingFace(httpx.MockTransport(lambda req:httpx.Response(200,json=payload)))
    with pytest.raises(ProviderError): asyncio.run(provider.turn([], 'contract/model'))


def test_provider_timeout_and_redirect_no_fallback(monkeypatch):
    monkeypatch.setenv('ELLIOT_HF_MODEL','contract/model');monkeypatch.setenv('HF_TOKEN','private-contract-token')
    def timeout(req): raise httpx.ReadTimeout('private upstream message',request=req)
    for handler in [timeout,lambda req:httpx.Response(307,headers={'Location':'https://untrusted.example/'})]:
        provider=HuggingFace(httpx.MockTransport(handler))
        with pytest.raises(ProviderError) as error: asyncio.run(provider.turn([], 'contract/model'))
        assert 'no answer fabricated' in str(error.value) and 'private upstream' not in str(error.value)


def test_provider_selection_and_status(runtime,monkeypatch):
    monkeypatch.setenv('ELLIOT_MODEL_PROVIDER','local')
    monkeypatch.setenv('ELLIOT_LOCAL_MODEL','local-contract-model')
    assert isinstance(configured_provider(),LocalModel)
    runtime.provider=configured_provider()
    status=TestClient(create_app(runtime)).get('/api/status',headers=AUTH).json()
    assert status['provider']['kind']=='local' and status['provider']['configured']
    assert status['provider']['live_verified'] is False and status['hf']['configured'] is False
    monkeypatch.setenv('ELLIOT_MODEL_PROVIDER','unknown')
    with pytest.raises(ValueError):configured_provider()
