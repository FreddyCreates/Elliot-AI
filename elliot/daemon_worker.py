"""Long-lived trusted computation worker. Run separately from the HTTP process."""
from __future__ import annotations
import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
import uuid
import threading
from . import daemon_queue as q, agent, store, senda

def leaf():
    data=json.loads(sys.stdin.read(24000))
    name=data["tool"]
    if name in q.SENDA_DESCRIPTIONS and q.money_enabled():result=asyncio.run(senda.execute(name,data["args"]["args_json"]))
    elif name in q.TOOLS:result=asyncio.run(agent.tool(name,data["args"]))
    else:raise ValueError("Tool outside worker authority or disabled")
    raw=json.dumps(result,allow_nan=False)
    if len(raw)>100000:raise ValueError("Result exceeds delivery budget")
    print(raw)

def run_step(job_id,token,step,timeout=90):
    env={**os.environ,"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"}
    # Child needs no provider credentials. Inherit only runtime essentials.
    env={k:v for k,v in env.items() if k in {"PATH","PYTHONPATH","HOME","LANG","LC_ALL","SYSTEMROOT","OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS"}}
    if step['tool'] in q.SENDA_DESCRIPTIONS:
        if not q.money_enabled():raise ValueError('SENDA integration disabled')
        for k in ('ELLIOT_SENDA_ENABLED','SENDA_SERVICE_ORIGIN','SENDA_SERVICE_TOKEN'):env[k]=os.environ[k]
    child=subprocess.Popen([sys.executable,"-m","elliot.daemon_worker","--leaf"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
    deadline=time.monotonic()+timeout
    first=True
    try:
        while True:
            if not q.heartbeat(job_id,token):raise InterruptedError("Lease lost or cancellation requested")
            if time.monotonic()>=deadline:raise TimeoutError("Step deadline exceeded")
            try:
                out,err=child.communicate(input=json.dumps(step) if first else None,timeout=min(1,max(.01,deadline-time.monotonic())))
                if child.returncode:raise ValueError("Computation process failed")
                if len(out)>100001:raise ValueError("Result exceeds delivery budget")
                return json.loads(out)
            except subprocess.TimeoutExpired:
                first=False
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate()

def run_once():
    claimed=q.claim()
    if not claimed:return False
    j,token=claimed
    results=[]
    for i,step in enumerate(j["steps"]):
        try:
            value=run_step(j["id"],token,step)
            results.append({"index":i,"tool":step["tool"],"status":"completed","output":value})
        except InterruptedError:
            q.checkpoint(j["id"],token,results,"interrupted")
            return True
        except Exception as exc:
            results.append({"index":i,"tool":step["tool"],"status":"failed","error":type(exc).__name__+": "+str(exc)[:200]})
            q.checkpoint(j["id"],token,results,"failed")
            return True
        if not q.checkpoint(j["id"],token,results):return True
    q.checkpoint(j["id"],token,results,"completed")
    return True

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--once",action="store_true")
    parser.add_argument("--leaf",action="store_true")
    args=parser.parse_args()
    if args.leaf:leaf();return
    store.init()
    store.receipt_key(".daemon-key")
    q.init()
    worker=uuid.uuid4().hex
    q.pulse(worker)
    if args.once:run_once();return
    def pulse_loop():
        while True:
            q.pulse(worker)
            time.sleep(5)
    threading.Thread(target=pulse_loop,daemon=True).start()
    while True:
        if not run_once():time.sleep(.5)

if __name__=="__main__":main()
