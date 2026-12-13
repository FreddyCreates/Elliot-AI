"""Real local TCP acceptance, process restart and MCP round trip. No model requests."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import httpx

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from elliot.studio.verify_export import verify

OUT=ROOT/'evidence'
OUT.mkdir(exist_ok=True)

def main():
    with tempfile.TemporaryDirectory() as td:
        db=Path(td)/'studio.sqlite3'
        key=secrets.token_urlsafe(32);mcp=secrets.token_urlsafe(32)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        url=f'http://127.0.0.1:{port}'
        env={**os.environ,'ELLIOT_API_KEY':key,'ELLIOT_MCP_KEY':mcp,'ELLIOT_STUDIO_DB':str(db),'ELLIOT_STUDIO_HOSTS':'127.0.0.1,localhost','HF_TOKEN':'','ELLIOT_HF_MODEL':''}
        auth={'Authorization':'Bearer '+key};mcp_headers={'Authorization':'Bearer '+mcp,'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-06-18'}
        evidence=[]
        with httpx.Client(base_url=url,trust_env=False,timeout=8) as c, (OUT/'http-server.log').open('w') as log:
            def start():
                p=subprocess.Popen([sys.executable,'-m','uvicorn','elliot.studio.api:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                for _ in range(100):
                    try:
                        if c.get('/health').status_code==200:return p
                    except httpx.HTTPError:pass
                    if p.poll() is not None:break
                    time.sleep(.1)
                p.terminate();p.wait(timeout=5);raise RuntimeError('Server failed to start')
            def stop(p):
                p.terminate()
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait()
            def req(method,path,expected,**kwargs):
                r=c.request(method,path,**kwargs)
                evidence.append({'method':method,'path':path,'status':r.status_code,'expected':expected})
                assert r.status_code==expected,(path,r.status_code,r.text[:300]);return r
            p=start()
            try:
                assert 'Mission control' in req('GET','/',200).text
                assert 'runReady' in req('GET','/assets/studio.js',200).text
                req('GET','/assets/studio.css',200)
                req('GET','/api/missions',401)
                status=req('GET','/api/status',200,headers=auth).json();assert not status['hf']['configured']
                m=req('POST','/api/missions',201,headers=auth,json={'goal':'Audit API response times against a 250 ms target','mode':'audit','values':[120,240,310,180],'limit':250,'evidence':'Sample test measurements, ms; not live telemetry.'}).json()
                path='/api/missions/'+m['id']
                req('POST',path+'/advance',409,headers=auth)
                req('POST',path+'/approve',200,headers=auth,json={'spec_sha256':m['spec_sha256']})
                req('POST',path+'/approve',409,headers=auth,json={'spec_sha256':m['spec_sha256']})
                m=req('POST',path+'/advance',200,headers=auth).json();assert m['turns']==1
            finally:stop(p)
            # Restart the actual server between turns; no mocked persistence.
            p=start()
            try:
                m=req('GET',path,200,headers=auth).json();assert m['turns']==1 and m['state']=='ready'
                for _ in range(2):m=req('POST',path+'/advance',200,headers=auth).json()
                assert m['state']=='completed' and m['receipt_valid'] and m['turns']==3
                proof=verify(m,db.with_name(db.name+'.receipt-key').read_bytes());assert proof['all_consistent'] and proof['signature_verified']
                (OUT/'native-audit-receipt.json').write_text(json.dumps(m,indent=2)+'\n')
                (OUT/'native-audit-verification.json').write_text(json.dumps(proof,indent=2)+'\n')
                def rpc(method,params=None,rid=1,expected=200,headers=mcp_headers):
                    body={'jsonrpc':'2.0','method':method,'params':params or {}}
                    if rid is not None:body['id']=rid
                    return req('POST','/mcp',expected,headers=headers,json=body)
                init=rpc('initialize',{'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':'elliot-http-acceptance','version':'1'}}).json()
                rpc('notifications/initialized',rid=None,expected=202)
                listing=rpc('tools/list').json()
                result=rpc('tools/call',{'name':'elliot_threshold','arguments':{'values':[120,240,310,180],'limit':250}}).json()
                denied=rpc('tools/call',{'name':'save_memory','arguments':{}}).json()
                assert json.loads(result['result']['content'][0]['text'])['exceedance_count']==1 and denied['result']['isError']
                rpc('tools/list',headers={**mcp_headers,'Authorization':'Bearer '+key},expected=401)
                req('GET','/api/missions',401,headers={'Authorization':'Bearer '+mcp})
                (OUT/'mcp-http-receipt.json').write_text(json.dumps({'initialize':init,'list':listing,'call':result,'denied':denied},indent=2)+'\n')
            finally:stop(p)
        (OUT/'http-requests.json').write_text(json.dumps(evidence,indent=2)+'\n')
        print(f'PASS: {len(evidence)} real TCP HTTP requests; actual Uvicorn restart between turns; native audit receipt verified; actual MCP initialize/list/call and scope denial. No live provider calls.')
if __name__=='__main__':main()
