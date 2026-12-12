"""Bounded native numeric DAG. Local threads, not isolated autonomous agents.

No code execution or external side effects. Edges are explicit numeric values
or references. Exact rational computation; separate replay checks the graph.
"""
from __future__ import annotations
import asyncio
import json
import re
from fractions import Fraction

OPS={"sum","count","min","max","mean","add","subtract","multiply","divide"}
LIMIT=10**15

def parse(raw):
    if not isinstance(raw,str) or len(raw)>4500: raise ValueError("Graph exceeds input budget")
    def bounded_decimal(s):
        if len(s)>32: raise ValueError("Numeric token too long")
        exp=re.search(r"[eE]([+-]?\d+)$",s)
        if exp and abs(int(exp.group(1)))>18: raise ValueError("Numeric exponent too large")
        return Fraction(s)
    def bounded_int(s):
        if len(s)>15: raise ValueError("Numeric token too long")
        return int(s)
    def reject_constant(s): raise ValueError("Nonfinite number")
    try: obj=json.loads(raw,parse_float=bounded_decimal,parse_int=bounded_int,parse_constant=reject_constant)
    except (ValueError,TypeError,OverflowError) as exc: raise ValueError("Invalid graph JSON") from exc
    if not isinstance(obj,dict) or set(obj)!={"nodes"}: raise ValueError("Expected nodes object")
    nodes=obj["nodes"]
    if not isinstance(nodes,list) or not 1<=len(nodes)<=12: raise ValueError("Graph needs 1-12 nodes")
    ids=set(); clean=[]
    for n in nodes:
        if not isinstance(n,dict) or set(n)!={"id","op","inputs"}: raise ValueError("Invalid node shape")
        ident,op,inputs=n["id"],n["op"],n["inputs"]
        if not isinstance(ident,str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}",ident) or ident in ids:
            raise ValueError("Invalid or duplicate node identity")
        if not isinstance(op,str) or op not in OPS or not isinstance(inputs,list) or not 1<=len(inputs)<=64:
            raise ValueError("Invalid operation or input count")
        if op in {"add","subtract","multiply","divide"} and len(inputs)!=2: raise ValueError("Binary operation needs two inputs")
        values=[]
        for v in inputs:
            if isinstance(v,dict):
                if set(v)!={"ref"} or not isinstance(v["ref"],str): raise ValueError("Invalid reference")
                values.append(v)
            elif type(v) is int or isinstance(v,Fraction):
                x=Fraction(v)
                if abs(x)>10**12 or x.denominator>10**9: raise ValueError("Input outside numeric budget")
                values.append(x)
            else: raise ValueError("Only finite numbers and explicit references allowed")
        ids.add(ident); clean.append({"id":ident,"op":op,"inputs":values})
    if any(v["ref"] not in ids for n in clean for v in n["inputs"] if isinstance(v,dict)): raise ValueError("Unknown dependency")
    levels=[]; done=set()
    while len(done)<len(clean):
        ready=[n for n in clean if n["id"] not in done and all(not isinstance(v,dict) or v["ref"] in done for v in n["inputs"])]
        if not ready: raise ValueError("Cyclic dependency")
        if len(ready)>4 or len(levels)>=6: raise ValueError("Graph width/depth budget exceeded")
        levels.append(ready); done.update(n["id"] for n in ready)
    return clean,levels

def checked(x):
    if abs(x)>LIMIT or x.denominator>LIMIT: raise ValueError("Result outside numeric budget")
    return x

def evaluate(op,values):
    if op=="count": return Fraction(len(values))
    if op=="sum": return checked(sum(values,Fraction(0)))
    if op=="mean": return checked(sum(values,Fraction(0))/len(values))
    if op=="min": return min(values)
    if op=="max": return max(values)
    a,b=values
    if op=="add": return checked(a+b)
    if op=="subtract": return checked(a-b)
    if op=="multiply": return checked(a*b)
    if op=="divide":
        if not b: raise ValueError("Division by zero")
        return checked(a/b)
    raise ValueError("Unknown operation")

def verify_node(op,inputs,actual):
    # Algebraic postconditions, distinct from the primary evaluation path.
    if op=="count": return actual.denominator==1 and actual.numerator==len(inputs)
    if op=="sum":
        remainder=actual
        for v in inputs: remainder-=v
        return remainder==0
    if op=="mean": return verify_node("sum",inputs,actual*len(inputs))
    if op=="min": return actual in inputs and all(actual<=v for v in inputs)
    if op=="max": return actual in inputs and all(actual>=v for v in inputs)
    a,b=inputs
    if op=="add": return actual-a==b
    if op=="subtract": return actual+b==a
    if op=="multiply": return actual==0 if b==0 else actual/b==a
    if op=="divide": return b!=0 and actual*b==a
    return False

async def execute(raw):
    nodes,levels=parse(raw)
    outputs={}; receipts=[]
    for level,ready in enumerate(levels):
        prepared=[(n,[outputs[v["ref"]] if isinstance(v,dict) else v for v in n["inputs"]]) for n in ready]
        async def leaf(n,values):
            result=await asyncio.to_thread(evaluate,n["op"],values)
            if not verify_node(n["op"],values,result): raise ValueError("Numeric verifier rejected node "+n["id"])
            return n,result
        completed=await asyncio.gather(*(leaf(n,values) for n,values in prepared))
        for n,result in completed:
            outputs[n["id"]]=result
            receipts.append({"id":n["id"],"op":n["op"],"level":level,"depends_on":[v["ref"] for v in n["inputs"] if isinstance(v,dict)],"exact":str(result),"approx":float(result),"postcondition_verified":True})
    return {"execution":"local bounded numeric DAG; no VM or model inference","levels":len(levels),"node_count":len(nodes),"nodes":receipts,"verified":True}
