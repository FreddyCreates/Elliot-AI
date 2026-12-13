"""Public-key signed Studio evidence, verified with a separately pinned key.
The signature authenticates the controller record, not the physical world.
"""
import argparse
import json
import re
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from cryptography.exceptions import InvalidSignature
from .tools import canonical
from .verify_export import verify

SCHEMA='elliot.studio.portable.v1'

def signing_key(rt):return Ed25519PrivateKey.from_private_bytes(rt._load_receipt_key('.proof-key'))
def public_key(rt):return signing_key(rt).public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()

def export(rt,mid):
    doc=rt.get(mid)
    if not doc['receipt_valid'] or doc['state'] not in ('completed','failed','cancelled') or not verify(doc)['all_consistent']:
        raise ValueError('A consistent terminal receipt is required')
    key=signing_key(rt)
    body={'schema':SCHEMA,'public_key':key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex(),'mission':doc}
    return {**body,'signature':key.sign(canonical(body).encode()).hex()}


def check(bundle,pinned_key):
    invalid={'valid':False,'reason':'Signature, trusted key, receipt or execution trace is invalid'}
    try:
        if not isinstance(pinned_key,str) or not re.fullmatch(r'[a-f0-9]{64}',pinned_key):return invalid
        if not isinstance(bundle,dict) or set(bundle)!={'schema','public_key','mission','signature'} or bundle['schema']!=SCHEMA or bundle['public_key']!=pinned_key:return invalid
        if not isinstance(bundle['signature'],str) or not re.fullmatch(r'[a-f0-9]{128}',bundle['signature']):return invalid
        body={k:v for k,v in bundle.items() if k!='signature'}
        raw=canonical(body).encode()
        if len(raw)>2000000:return invalid
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(pinned_key)).verify(bytes.fromhex(bundle['signature']),raw)
        doc=bundle['mission']
        if doc['state'] not in ('completed','failed','cancelled'):return invalid
        result=verify(doc)
        if not result['all_consistent']:return invalid
        return {'valid':True,'signature_verified':True,'tools_replayed':result['tools_replayed'],'workflow_trace_verified':result['checks'].get('approved_workflow_trace'), 'state':doc['state'],'limitation':'Controller signature and deterministic replay, not independent model or hardware attestation.'}
    except (InvalidSignature,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,RecursionError):return invalid


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('bundle',type=Path);p.add_argument('--public-key',required=True);a=p.parse_args()
    try:
        if a.bundle.stat().st_size>2000000:raise ValueError('Bundle too large')
        result=check(json.loads(a.bundle.read_text()),a.public_key)
    except (OSError,ValueError,RecursionError):result={'valid':False,'reason':'Cannot read bounded evidence bundle'}
    print(json.dumps(result,indent=2));raise SystemExit(0 if result['valid'] else 1)
if __name__=='__main__':main()
