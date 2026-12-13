"""Real loopback Uvicorn acceptance of saved DAGs, restart and signed proof."""
import json, os, secrets, socket, subprocess, sys, tempfile, time
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from elliot.studio.portable import check
OUT=ROOT/'evidence';OUT.mkdir(exist_ok=True)
def main():
    with tempfile.TemporaryDirectory() as td, socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close()
        db=Path(td)/'workflow.sqlite3'; key=secrets.token_urlsafe(32);mcp=secrets.token_urlsafe(32)
        env={**os.environ,'ELLIOT_API_KEY':key,'ELLIOT_MCP_KEY':mcp,'ELLIOT_STUDIO_DB':str(db),'ELLIOT_STUDIO_HOSTS':'127.0.0.1','HF_TOKEN':'','ELLIOT_HF_MODEL':''}
        auth={'Authorization':'Bearer '+key}; mh={'Authorization':'Bearer '+mcp,'Accept':'application/json, text/event-stream'}; requests=[]
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,timeout=10) as c,(OUT/'workflow-server.log').open('w') as log:
            def req(method,path,status,headers=auth,**kwargs):
                t=time.perf_counter();r=c.request(method,path,headers=headers,**kwargs)
                requests.append({'method':method,'path':path,'status':r.status_code,'expected':status,'elapsed_ms':round((time.perf_counter()-t)*1000,2)})
                assert r.status_code==status,(path,r.status_code,r.text[:300]);return r
            def start():
                p=subprocess.Popen([sys.executable,'-m','uvicorn','elliot.studio.api:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                for _ in range(80):
                    try:
                        if c.get('/health').status_code==200:return p
                    except httpx.HTTPError:pass
                    if p.poll() is not None:break
                    time.sleep(.1)
                stop(p);raise RuntimeError('Local server failed to start')
            def stop(p):
                if p.poll() is None:p.terminate()
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait()
            p=start()
            try:
                assert 'Workflow library' in req('GET','/',200).text
                assert 'compose-workflow' in req('GET','/assets/studio.js',200).text
                req('GET','/api/workflows',401,headers={})
                g=req('POST','/api/workflows/compose/comparison',200,json={'baseline':[180,200,240,220],'current':[120,240,310,180],'limit':250}).json()
                assert len(g['waves'])==2
                w=req('POST','/api/workflows',201,json={'name':'Latency comparison acceptance','graph':g['graph']}).json()
                wp='/api/workflows/'+w['id']
                assert req('GET',wp,200).json()==w
                m=req('POST',wp+'/missions',201,json={'goal':'Compare two latency samples','evidence':'Synthetic test data; not production telemetry.'}).json();path='/api/missions/'+m['id']
                req('POST',path+'/advance',409)
                req('POST',path+'/approve',409,json={'spec_sha256':'0'*64})
                req('POST',path+'/approve',200,json={'spec_sha256':m['spec_sha256']})
                req('GET',path+'/proof',422)
                m=req('POST',path+'/advance',200).json();assert m['state']=='ready' and len([e for e in m['events'] if e['kind']=='tool.result'])==4
                pin=req('GET','/api/proof/key',200).json()['public_key']
            finally:stop(p)
            p=start()
            try:
                assert req('GET',wp,200).json()==w
                assert req('GET',path,200).json()==m
                m=req('POST',path+'/advance',200).json();assert m['state']=='completed' and m['receipt_valid'] and m['turns']==2
                assert req('GET','/api/proof/key',200).json()['public_key']==pin
                b=req('GET',path+'/proof',200).json();checked=check(b,pin);assert checked['valid'] and checked['workflow_trace_verified'] and checked['tools_replayed']==5
                output=json.loads(m['final'])['outputs'];assert output['change']['difference']==2.5 and output['p95']['value']==299.5
                req('GET',path+'/proof',401,headers=mh)
                tools=req('POST','/mcp',200,headers=mh,json={'jsonrpc':'2.0','id':1,'method':'tools/list'}).json();assert len(tools['result']['tools'])==6
                trend=req('POST','/mcp',200,headers=mh,json={'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'elliot_trend','arguments':{'values':[1,3,5,7]}}}).json();assert json.loads(trend['result']['content'][0]['text'])['slope_per_observation']==2
                req('POST',path+'/advance',409)
                for name,value in [('workflow-proof.json',b),('workflow-public-key.json',{'public_key':pin}),('workflow-verification.json',checked),('workflow-requests.json',requests),('workflow-output.json',output)]:
                    (OUT/name).write_text(json.dumps(value,indent=2)+'\n')
            finally:stop(p)
        print(f'PASS: {len(requests)} real TCP HTTP requests; actual server restart; saved immutable workflow; 5 committed native tools in 2 waves; Ed25519 signature and exact dependency replay verified; MCP 6-tool catalog and real OLS calculation. No provider calls.')
if __name__=='__main__':main()
