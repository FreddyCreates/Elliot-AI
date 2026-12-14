"""Persistent bounded Python agent jobs. Separate worker process; no browser dependency."""
from __future__ import annotations
import hashlib
import hmac
import json
import time
import secrets
from . import store, agent, senda

TOOLS=frozenset({"calculate","summarize_numbers","sha256_text","compute_graph","matrix_multiply","attention_block","vector_rank"})
SENDA_DESCRIPTIONS={
 "senda_catalog":"SENDA capability catalog; args_json {}.",
 "senda_markets":"Liquify market research; args_json {query?,region?}.",
 "senda_quote":"Indicative routes, not fills; args_json {inputMint,outputMint,amountRaw}.",
 "senda_events":"Event research; args_json {query?,limit?}.",
 "senda_risk":"Risk research; args_json {requestId,instrument,horizon}.",
 "senda_payment_request":"Unsigned Solana-mainnet USDC request; args_json {to,cents,memo?}. Wallet signature required."
}
def money_enabled():
    import os
    return os.getenv("ELLIOT_SENDA_ENABLED")=="true" and senda.configured()

def catalog():
    items={n:agent.TOOLS[n] for n in TOOLS}
    if money_enabled():
        items.update({n:{"description":d,"schema":{"type":"object","properties":{"args_json":{"type":"string"}},"required":["args_json"]}} for n,d in SENDA_DESCRIPTIONS.items()})
    return items

FINAL=frozenset({"completed","failed","cancelled","interrupted"})
LEASE=30
MAX_ACTIVE=20

def init():
    with store.connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS daemon_jobs (
        id TEXT PRIMARY KEY, request_id TEXT UNIQUE NOT NULL, objective TEXT NOT NULL,
        agent_id TEXT NOT NULL, thread_id TEXT, steps TEXT NOT NULL, digest TEXT NOT NULL,
        state TEXT NOT NULL, results TEXT NOT NULL, receipt TEXT, lease TEXT,
        lease_until REAL, cancel_requested INTEGER NOT NULL DEFAULT 0,
        created TEXT NOT NULL, updated TEXT NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS daemon_heartbeat (worker TEXT PRIMARY KEY, seen REAL NOT NULL)")

def clean(objective,steps):
    if not isinstance(objective,str) or not 3<=len(objective)<=2500:raise ValueError("Invalid objective")
    if not isinstance(steps,list) or not 1<=len(steps)<=6:raise ValueError("Plan requires 1–6 steps")
    out=[]
    for step in steps:
        if not isinstance(step,dict) or not isinstance(step.get("tool"),str):raise ValueError("Invalid step")
        name=step["tool"]
        if name in SENDA_DESCRIPTIONS:
            args=step.get("args")
            if not isinstance(args,dict) or set(args)!={"args_json"}:raise ValueError("Invalid SENDA arguments")
            senda.validate(name,args["args_json"])
            out.append({"tool":name,"args":args,"reason":str(step.get("reason",""))[:200]})
        elif name in TOOLS:
            step=agent.normalized_plan({"steps":[step]})[0]
            if set(step["args"])!=set(agent.TOOLS[name]["schema"].get("required",[])) or any(not isinstance(v,str) for v in step["args"].values()):raise ValueError("Invalid tool arguments")
            out.append(step)
        else:raise ValueError("Tool outside worker authority")
    return out

def preview(objective,steps,agent_id,thread_id):
    steps=clean(objective,steps)
    if agent_id not in {"elliot","architect","auditor","scout","matdaemon","money","trader","chain"}:raise ValueError("Unknown Python specialist")
    if thread_id is not None and (not isinstance(thread_id,str) or len(thread_id)>100):raise ValueError("Invalid thread reference")
    body={"objective":objective,"steps":steps,"agent_id":agent_id,"thread_id":thread_id}
    return {**body,"approval_digest":agent.digest(body)}

def submit(objective,steps,agent_id,thread_id,approval_digest,request_id):
    init()
    p=preview(objective,steps,agent_id,thread_id)
    if any(x["tool"] in SENDA_DESCRIPTIONS for x in p["steps"]) and not money_enabled():raise ValueError("SENDA disabled or not configured")
    if not hmac.compare_digest(p["approval_digest"],approval_digest):raise ValueError("Plan changed; review again")
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        old=db.execute("SELECT * FROM daemon_jobs WHERE request_id=?",(request_id,)).fetchone()
        if old:
            if old["digest"]!=approval_digest:raise ValueError("Request ID already used for different work")
            return unpack(old)
        count=db.execute("SELECT COUNT(*) FROM daemon_jobs WHERE state IN ('queued','running')").fetchone()[0]
        if count>=MAX_ACTIVE:raise ValueError("Worker queue full")
        jid=store.uid("job");stamp=store.utc()
        db.execute("INSERT INTO daemon_jobs(id,request_id,objective,agent_id,thread_id,steps,digest,state,results,created,updated) VALUES(?,?,?,?,?,?,?,'queued','[]',?,?)",(jid,request_id,objective,agent_id,thread_id,json.dumps(p["steps"]),approval_digest,stamp,stamp))
        db.execute("COMMIT")
    return get(jid)

def unpack(r):
    d=dict(r);d["steps"]=json.loads(d["steps"]);d["results"]=json.loads(d["results"]);d["receipt"]=json.loads(d["receipt"]) if d["receipt"] else None
    d.pop("lease",None);d.pop("lease_until",None)
    return d

def get(jid):
    init()
    with store.connect() as db:r=db.execute("SELECT * FROM daemon_jobs WHERE id=?",(jid,)).fetchone()
    if not r:raise KeyError("Job missing")
    return unpack(r)

def listing():
    init()
    return [unpack(r) for r in store.rows("SELECT * FROM daemon_jobs ORDER BY created DESC LIMIT 100")]

def receipt(row,state,results):
    body={"schema":"elliot.daemon.receipt.v1","id":row["id"],"plan_digest":row["digest"],"result_digest":agent.digest(results),"state":state,"at":store.utc(),"attestation":"controller HMAC; trusted bounded Python process, not VM attestation"}
    body["hmac_sha256"]=hmac.new(store.receipt_key(".daemon-key"),agent.digest(body).encode(),hashlib.sha256).hexdigest()
    return body

def finish_row(db,row,state,results):
    db.execute("UPDATE daemon_jobs SET state=?,results=?,receipt=?,lease=NULL,lease_until=NULL,updated=? WHERE id=?",(state,json.dumps(results),json.dumps(receipt(row,state,results)),store.utc(),row["id"]))

def claim():
    init()
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for r in db.execute("SELECT * FROM daemon_jobs WHERE state='running' AND lease_until<?",(time.time(),)).fetchall():
            finish_row(db,r,"interrupted",json.loads(r["results"]))
        r=db.execute("SELECT * FROM daemon_jobs WHERE state='queued' ORDER BY created,id LIMIT 1").fetchone()
        if not r:db.execute("COMMIT");return None
        token=secrets.token_hex(24)
        db.execute("UPDATE daemon_jobs SET state='running',lease=?,lease_until=?,updated=? WHERE id=?",(token,time.time()+LEASE,store.utc(),r["id"]))
        db.execute("COMMIT")
        return unpack(r),token

def heartbeat(jid,token):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        r=db.execute("SELECT state,lease,lease_until,cancel_requested FROM daemon_jobs WHERE id=?",(jid,)).fetchone()
        if not r or r["state"]!="running" or r["lease"]!=token or r["lease_until"]<time.time() or r["cancel_requested"]:
            db.execute("COMMIT");return False
        db.execute("UPDATE daemon_jobs SET lease_until=?,updated=? WHERE id=?",(time.time()+LEASE,store.utc(),jid))
        db.execute("COMMIT");return True

def checkpoint(jid,token,results,final=None):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        r=db.execute("SELECT * FROM daemon_jobs WHERE id=?",(jid,)).fetchone()
        if not r or r["state"]!="running" or r["lease"]!=token or r["lease_until"]<time.time():db.execute("COMMIT");return False
        if r["cancel_requested"]:final="cancelled"
        if final:finish_row(db,r,final,results)
        else:db.execute("UPDATE daemon_jobs SET results=?,updated=? WHERE id=?",(json.dumps(results),store.utc(),jid))
        db.execute("COMMIT");return not final

def cancel(jid):
    init()
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        r=db.execute("SELECT * FROM daemon_jobs WHERE id=?",(jid,)).fetchone()
        if not r:raise KeyError("Job missing")
        if r["state"]=="queued":finish_row(db,r,"cancelled",[])
        elif r["state"]=="running":db.execute("UPDATE daemon_jobs SET cancel_requested=1,updated=? WHERE id=?",(store.utc(),jid))
        db.execute("COMMIT")
    return get(jid)

def verify(jid):
    j=get(jid);p=j["receipt"]
    if not p:return False
    body={k:v for k,v in p.items() if k!="hmac_sha256"}
    return (p["id"]==jid and p["state"]==j["state"] and p["plan_digest"]==preview(j["objective"],j["steps"],j["agent_id"],j["thread_id"])["approval_digest"]==j["digest"] and p["result_digest"]==agent.digest(j["results"]) and hmac.compare_digest(p["hmac_sha256"],hmac.new(store.receipt_key(".daemon-key"),agent.digest(body).encode(),hashlib.sha256).hexdigest()))

def pulse(worker):
    with store.connect() as db:
        db.execute("INSERT INTO daemon_heartbeat(worker,seen) VALUES(?,?) ON CONFLICT(worker) DO UPDATE SET seen=excluded.seen",(worker,time.time()))
        db.execute("DELETE FROM daemon_heartbeat WHERE seen<?",(time.time()-3600,))

def status():
    init()
    recent=store.rows("SELECT worker,seen FROM daemon_heartbeat WHERE seen>? ORDER BY seen DESC",(time.time()-LEASE,))
    return {"worker_online_verified":bool(recent),"workers_recent":len(recent),"heartbeat_max_age_seconds":LEASE}
