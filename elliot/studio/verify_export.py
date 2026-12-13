"""Offline independent replay of exported pure tools; HMAC optional with signing key.
A digest match alone is not authentication or proof of provider inference.
"""
import argparse
import hashlib
import hmac
import json
from pathlib import Path
from .tools import invoke,canonical
from .workflow import verify_trace

def digest(obj): return hashlib.sha256(canonical(obj).encode()).hexdigest()

def verify(doc,key=None):
    r=doc['receipt']; events=doc['events']; spec=doc['spec']
    checks={'version':r['version']=='elliot.studio.receipt.v1','mission':r['mission_id']==doc['id'],'spec':r['spec_sha256']==digest(spec),'events':r['events_sha256']==digest(events),'final':r['final_sha256']==digest(doc['final']),'state':r['state']==doc['state'],'turns':r['turns']==doc['turns']}
    count=0
    for ev in events:
        if ev['kind']=='tool.result':
            count+=1; p=ev['payload']
            try: checks['tool_'+str(ev['seq'])]=canonical(invoke(p['name'],p['arguments']))==canonical(p['output'])
            except (ValueError,TypeError,KeyError): checks['tool_'+str(ev['seq'])]=False
    if spec.get('mode')=='workflow':
        checks['approved_workflow_trace']=verify_trace(spec['graph'],events,doc['state']=='completed',doc['final'])
    signature=None
    if key is not None:
        body={k:v for k,v in r.items() if k!='hmac_sha256'}
        signature=hmac.compare_digest(hmac.new(key,canonical(body).encode(),hashlib.sha256).hexdigest(),r['hmac_sha256'])
    return {'all_consistent':all(checks.values()),'checks':checks,'tools_replayed':count,'signature_verified':signature,'limitation':'Pure-tool replay and digest consistency; no independent provider or hardware attestation.'}

def main():
    p=argparse.ArgumentParser();p.add_argument('export',type=Path);p.add_argument('--receipt-key',type=Path);a=p.parse_args()
    result=verify(json.loads(a.export.read_text()),a.receipt_key.read_bytes() if a.receipt_key else None)
    print(json.dumps(result,indent=2));raise SystemExit(0 if result['all_consistent'] and result['signature_verified'] is not False else 1)
if __name__=='__main__':main()
