"""Opt-in live certification against a locally running Studio instance.
May consume Hugging Face provider credits. Never executed during offline review.
"""
import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
import httpx


def main():
    p=argparse.ArgumentParser();p.add_argument('--base-url',default='http://127.0.0.1:8000');p.add_argument('--approve-provider-use',action='store_true');p.add_argument('--output',type=Path,default=Path('evidence/live-hf-receipt.json'));a=p.parse_args()
    u=urlsplit(a.base_url)
    if u.scheme!='http' or u.hostname not in ('localhost','127.0.0.1','::1') or u.username or u.password: p.error('Use a local Studio instance')
    if not a.approve_provider_use: p.error('Explicitly approve possible provider charges with --approve-provider-use')
    key=os.environ.get('ELLIOT_API_KEY','')
    if len(key)<24:p.error('Set ELLIOT_API_KEY')
    with httpx.Client(base_url=a.base_url.rstrip('/')+'/',headers={'Authorization':'Bearer '+key},timeout=55,trust_env=False,follow_redirects=False) as c:
        def req(method,path,**kwargs):
            r=c.request(method,path,**kwargs);r.raise_for_status();return r.json()
        status=req('GET','api/status')
        if not status['hf']['configured']:raise SystemExit('Configure HF_TOKEN and ELLIOT_HF_MODEL on the server first')
        m=req('POST','api/missions',json={'goal':'Use the numeric summary and threshold tools to audit the four latency measurements, then summarize observed results and limitations.','mode':'hf','values':[120,240,310,180],'limit':250,'evidence':'Synthetic acceptance input in milliseconds; not production telemetry.'})
        root='api/missions/'+m['id']
        m=req('POST',root+'/approve',json={'spec_sha256':m['spec_sha256']})
        while m['state']=='ready':m=req('POST',root+'/advance')
        a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(m,indent=2)+'\n')
        tool_results=[e for e in m['events'] if e['kind']=='tool.result']
        reported_models=[e['payload']['meta']['reported_model'] for e in m['events'] if e['kind'] in ('model.exchange','model.final')]
        print(json.dumps({'state':m['state'],'receipt_valid':m['receipt_valid'],'tools':[e['payload']['name'] for e in tool_results],'models':reported_models,'receipt':str(a.output)},indent=2))
        raise SystemExit(0 if m['state']=='completed' and m['receipt_valid'] and len(tool_results)>=2 else 1)
if __name__=='__main__':main()
