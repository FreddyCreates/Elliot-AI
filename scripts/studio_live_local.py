"""Reproduce Elliot's real local Qwen3 tool-use acceptance with supplied files.

Downloads nothing, starts llama.cpp on loopback with an ephemeral credential,
uses a temporary database and signing keys, and preserves only public proof and
sample results. Never run as an automatic CI prerequisite. See docs/MODELS.md.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager
import hashlib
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

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from elliot.studio.runtime import Runtime
from elliot.studio.portable import export, public_key, check

MODEL_REPOSITORY='Qwen/Qwen3-0.6B-GGUF'
MODEL_REVISION='23749fefcc72300e3a2ad315e1317431b06b590a'
MODEL_SHA256='9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031'
GOAL=('Call elliot_summarize once with the supplied values. After the tool result, '
      'output only the mean as a number. No explanation and no further tool calls.')


def sha256_file(path):
    digest=hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda:source.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def configuration(values):
    previous={name:os.environ.get(name) for name in values}
    os.environ.update(values)
    try:yield
    finally:
        for name,value in previous.items():
            if value is None:os.environ.pop(name,None)
            else:os.environ[name]=value


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server-executable',type=Path,required=True,help='Existing llama-server executable; the recorded check used build b13159')
    parser.add_argument('--model-file',type=Path,required=True,help='Official Qwen3-0.6B-Q8_0.gguf; checked against the pinned public SHA-256')
    parser.add_argument('--threads',type=int,default=1,choices=range(1,17))
    parser.add_argument('--output',type=Path,default=Path('evidence/local-model-validation.json'))
    args=parser.parse_args()
    binary=args.server_executable.resolve(strict=True);model=args.model_file.resolve(strict=True)
    if not binary.is_file() or not os.access(binary,os.X_OK):parser.error('server-executable must be an executable regular file')
    if not model.is_file() or sha256_file(model)!=MODEL_SHA256:parser.error('model-file does not match the pinned official Qwen3-0.6B Q8_0 weights')
    server_env={name:value for name,value in os.environ.items()
                if not name.startswith('LLAMA_') and name not in ('HF_TOKEN','HUGGINGFACE_HUB_TOKEN')}
    version=subprocess.run([str(binary),'--version'],capture_output=True,text=True,check=True,timeout=10,env=server_env)
    server_version=(version.stdout+'\n'+version.stderr).strip()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    log_path=args.output.with_suffix('.server.log')
    with tempfile.TemporaryDirectory(prefix='elliot-live-local-') as temporary:
        directory=Path(temporary);key=secrets.token_urlsafe(32)
        key_path=directory/'model-api-key';key_path.write_text(key+'\n');key_path.chmod(0o600)
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        base_url=f'http://127.0.0.1:{port}'
        alias='qwen3-0.6b-local'
        server_args=[str(binary),'--model',str(model),'--host','127.0.0.1','--port',str(port),
                     '--alias',alias,'--threads',str(args.threads),'--ctx-size','4096','--parallel','1',
                     '--n-gpu-layers','0','--jinja','--reasoning','off','--reasoning-budget','0',
                     '--api-key-file',str(key_path)]
        with log_path.open('w') as log:
            process=subprocess.Popen(server_args,stdout=log,stderr=subprocess.STDOUT,env=server_env)
            try:
                with httpx.Client(trust_env=False,timeout=1,headers={'Authorization':'Bearer '+key}) as health:
                    for _ in range(300):
                        if process.poll() is not None:raise RuntimeError('llama-server exited; inspect the server log')
                        try:
                            if health.get(base_url+'/health').status_code==200:break
                        except httpx.HTTPError:pass
                        time.sleep(.1)
                    else:raise RuntimeError('Local model did not become ready within the startup budget')
                with configuration({'ELLIOT_MODEL_PROVIDER':'local','ELLIOT_LOCAL_MODEL':alias,
                                    'ELLIOT_LOCAL_BASE_URL':base_url+'/v1','ELLIOT_LOCAL_API_KEY':key}):
                    runtime=Runtime(directory/'local-validation.sqlite3')
                    mission=runtime.create(GOAL,'hf',[10,20,30],None,'Local CPU test. /no_think')
                    mission=runtime.approve(mission['id'],mission['spec_sha256'])
                    started=time.monotonic();latencies=[]
                    while mission['state']=='ready':
                        turn_started=time.monotonic()
                        mission=asyncio.run(runtime.advance(mission['id']))
                        latencies.append(round(time.monotonic()-turn_started,4))
                        print('Turn',mission['turns'],mission['state'],str(latencies[-1])+'s',flush=True)
                    elapsed=round(time.monotonic()-started,4)
                    proof=export(runtime,mission['id']);pin=public_key(runtime);verified=check(proof,pin)
                    tool_results=[event['payload'] for event in mission['events'] if event['kind']=='tool.result']
                    arithmetic=any(item['name']=='elliot_summarize' and item['arguments']=={'values':[10,20,30]}
                                   and item['output']['count']==3 and item['output']['mean']==20 for item in tool_results)
                    passed=mission['state']=='completed' and mission['receipt_valid'] and verified['valid'] and arithmetic
                    report={'kind':'actual_local_cpu_inference','passed':passed,'model_repository':MODEL_REPOSITORY,
                            'model_revision':MODEL_REVISION,'model_file':model.name,'model_sha256':MODEL_SHA256,
                            'server_executable':binary.name,'server_executable_sha256':sha256_file(binary),'server_version':server_version,
                            'cpu_threads':args.threads,'context_size':4096,'turn_seconds':latencies,'total_seconds':elapsed,
                            'state':mission['state'],'completed_at':mission['updated'],'receipt_valid':mission['receipt_valid'],
                            'portable_verification':verified,'tool_results':tool_results,'final':mission['final'],
                            'provider_completed_run':runtime.latest_completed_model_run(),'controller_public_key':pin,'proof':proof,
                            'hosted_inference_calls':0,'limits_unchanged':True,
                            'scope':'One sample data-summary mission on pinned local weights. Final prose is a model output; the proof verifies controller records and deterministic Python outputs, not model or hardware attestation.'}
                    args.output.write_text(json.dumps(report,indent=2)+'\n')
                    print(json.dumps({'passed':passed,'state':mission['state'],'seconds':elapsed,'proof_valid':verified['valid'],'output':str(args.output)},indent=2))
                    return 0 if passed else 1
            finally:
                process.terminate()
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:process.kill();process.wait()


if __name__=='__main__':raise SystemExit(main())
