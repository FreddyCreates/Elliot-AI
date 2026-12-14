"""SENDA scoped gateway client; research and unsigned preparation only.
Source contract: ItsNotAILABS/Senda c8ca4db1b5a1f717cf5a68f8f6c97366812e6557.
Never signs, broadcasts or treats a quote as settlement.
"""
import json
import os
import re
from urllib.parse import urlsplit
import httpx

SOURCE="c8ca4db1b5a1f717cf5a68f8f6c97366812e6557"
ACTIONS={
 "senda_catalog":("catalog.list",set(),set()),
 "senda_markets":("liquify.markets",{"query","region"},set()),
 "senda_quote":("liquify.compare",{"inputMint","outputMint","amountRaw"},{"inputMint","outputMint","amountRaw"}),
 "senda_events":("events.markets",{"query","limit"},set()),
 "senda_risk":("parralax.research",{"requestId","instrument","horizon"},{"requestId","instrument","horizon"}),
 "senda_payment_request":("payments.usdc.request",{"to","cents","memo"},{"to","cents"}),
}
BASE58="123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
def address(value):
    if not isinstance(value,str) or not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}",value):raise ValueError("Invalid Solana address")
    n=0
    for ch in value:n=n*58+BASE58.index(ch)
    raw=b"\0"*(len(value)-len(value.lstrip("1")))+n.to_bytes((n.bit_length()+7)//8,"big")
    if len(raw)!=32:raise ValueError("Solana address must decode to 32 bytes")
    return value

def config():
    origin=os.getenv("SENDA_SERVICE_ORIGIN","")
    token=os.getenv("SENDA_SERVICE_TOKEN","")
    u=urlsplit(origin)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("","/") or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}",token):
        raise ValueError("SENDA private gateway is not configured")
    return origin.rstrip("/")+"/api/services",token

def configured():
    try:config();return True
    except ValueError:return False

def validate(name,raw):
    if name not in ACTIONS or not isinstance(raw,str) or len(raw)>2000:raise ValueError("Invalid SENDA tool request")
    args=json.loads(raw)
    action,allowed,required=ACTIONS[name]
    if not isinstance(args,dict) or set(args)-allowed or required-set(args):raise ValueError("Invalid SENDA action arguments")
    if "query" in args and (not isinstance(args["query"],str) or len(args["query"])>80):raise ValueError("Invalid search")
    if "region" in args and (not isinstance(args["region"],str) or len(args["region"])>50):raise ValueError("Invalid region")
    if "limit" in args and (type(args["limit"]) is not int or not 1<=args["limit"]<=50):raise ValueError("Invalid limit")
    if name=="senda_payment_request":
        address(args["to"])
        if type(args["cents"]) is not int or not 1<=args["cents"]<=1000000:raise ValueError("Use integer USDC cents, 1–1000000")
        if "memo" in args and (not isinstance(args["memo"],str) or len(args["memo"])>80):raise ValueError("Invalid memo")
    if name=="senda_quote":
        address(args["inputMint"]);address(args["outputMint"])
        if args["inputMint"]==args["outputMint"] or not isinstance(args["amountRaw"],str) or not re.fullmatch(r"[1-9][0-9]{0,12}",args["amountRaw"]) or int(args["amountRaw"])>10**12:raise ValueError("Invalid quote amount or pair")
    if name=="senda_risk":
        if not isinstance(args["requestId"],str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}",args["requestId"]) or not isinstance(args["instrument"],str) or not re.fullmatch(r"[A-Za-z0-9._:-]{2,32}",args["instrument"]) or args["horizon"] not in ["1h","1d","7d","30d"]:raise ValueError("Invalid risk research arguments")
    return action,args

async def execute(name,raw,transport=None):
    action,args=validate(name,raw)
    endpoint,token=config()
    async with httpx.AsyncClient(timeout=15,follow_redirects=False,transport=transport) as client:
        try:
            async with client.stream("POST",endpoint,headers={"Authorization":"Bearer "+token,"Accept":"application/json"},json={"action":action,"args":args}) as response:
                if response.status_code!=200:raise ValueError("SENDA gateway rejected request: HTTP "+str(response.status_code))
                data=bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data)>80000:raise ValueError("SENDA response exceeds delivery budget")
                payload=json.loads(data)
        except httpx.HTTPError:raise ValueError("SENDA gateway unavailable") from None
    if not isinstance(payload,dict) or payload.get("ok") is not True or payload.get("schema")!="senda.services.response.v1" or payload.get("action")!=action or payload.get("financialExecution") is not False or "data" not in payload:raise ValueError("SENDA response contract mismatch")
    value=payload["data"]
    if name=="senda_payment_request":
        if not isinstance(value,dict) or value.get("kind")!="unsigned-payment-request" or value.get("asset")!="USDC" or value.get("network")!="solana-mainnet" or value.get("recipient")!=args["to"] or value.get("cents")!=args["cents"] or any(value.get(k) is not False for k in ("signed","submitted","settled")):raise ValueError("Unexpected payment request")
        # Do not expose arbitrary provider URLs as clickable payment actions.
        uri=value.get("uri","")
        from urllib.parse import parse_qs
        u=urlsplit(uri)
        fields=parse_qs(u.query,strict_parsing=True)
        from decimal import Decimal
        if u.scheme!="solana" or u.netloc or u.path!=args["to"] or u.fragment or set(fields)-{"amount","spl-token","memo"} or fields.get("spl-token")!=["EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"] or len(fields.get("amount",[]))!=1 or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?",fields["amount"][0]) or Decimal(fields["amount"][0])*100!=args["cents"]:raise ValueError("Unsigned URI does not match reviewed payment")
        if fields.get("memo",[""])!=[args.get("memo","")]:raise ValueError("Payment memo mismatch")
    return {"provider":"SENDA","source_commit":SOURCE,"action":action,"financial_execution":False,"data":value}
