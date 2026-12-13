"""Bounded MatDaemon SDK adapter. No remote jobs, GPU claims or model kernel replacement."""
import json
import math
import time
import numpy as np
import matdaemon as md

SOURCE="deefe2aa5e2d75087e121560cea3d5571b8e03f5"
NAMES=frozenset({"matrix_multiply","attention_block","vector_rank"})
def matrix(value,rank):
    def validate(x,depth):
        if depth==0:
            if type(x) not in (int,float) or abs(x)>1e4 or not math.isfinite(x):raise ValueError("Expected bounded finite real numbers")
        else:
            if not isinstance(x,list) or not 1<=len(x)<=32:raise ValueError("Axis must contain 1–32 entries")
            for child in x:validate(child,depth-1)
    validate(value,rank)
    out=np.asarray(value,dtype=np.float64)
    if out.ndim!=rank or out.size>2048:raise ValueError("Tensor exceeds budget")
    return out

def reference_mm(a,b):
    return np.array([[math.fsum(float(a[i,k])*float(b[k,j]) for k in range(a.shape[1])) for j in range(b.shape[1])] for i in range(a.shape[0])])

def execute(name,raw):
    if name not in NAMES or not isinstance(raw,str) or len(raw)>4500:raise ValueError("Invalid compute request")
    d=json.loads(raw)
    if not isinstance(d,dict):raise ValueError("Expected object")
    if name=="matrix_multiply":
        if set(d)!={"a","b"}:raise ValueError("Expected a,b")
        a,b=matrix(d["a"],2),matrix(d["b"],2)
        if a.shape[1]!=b.shape[0]:raise ValueError("Incompatible matrix shapes")
        fn=lambda:md.matmul(a,b,backend="numpy")
        ref=lambda:reference_mm(a,b)
    elif name=="attention_block":
        if set(d)!={"q","k","v"}:raise ValueError("Expected q,k,v")
        q,k,v=(matrix(d[x],3) for x in ("q","k","v"))
        if not q.shape==k.shape==v.shape:raise ValueError("Attention tensors must have equal shapes")
        fn=lambda:md.attention_block(q,k,v,backend="numpy")
        def ref():
            blocks=[]
            for a,b,c in zip(q,k,v):
                scores=reference_mm(a,b.T)/math.sqrt(a.shape[-1])
                weights=np.array([[math.exp(float(x)-float(max(row))) for x in row] for row in scores])
                weights/=weights.sum(axis=1,keepdims=True)
                blocks.append(reference_mm(weights,c))
            return np.array(blocks)
    else:
        if set(d)!={"queries","candidates","k"}:raise ValueError("Expected queries,candidates,k")
        q,c=matrix(d["queries"],2),matrix(d["candidates"],2)
        count=d["k"]
        if q.shape[1]!=c.shape[1] or type(count) is not int or not 1<=count<=min(10,len(c)):raise ValueError("Invalid ranking dimensions or k")
        # Match upstream float32 normalization, including its documented epsilon.
        start=time.perf_counter()
        result=md.similarity_top_k(q,c,k=count,backend="numpy")
        elapsed=time.perf_counter()-start
        scores=np.array([[math.fsum(float(x)*float(y) for x,y in zip(a,b))/((math.sqrt(math.fsum(float(x)**2 for x in a))+1e-8)*(math.sqrt(math.fsum(float(y)**2 for y in b))+1e-8)) for b in c] for a in q])
        actual=np.asarray(result["top_scores"])
        indices=np.asarray(result["top_k"])
        expected=np.sort(scores,axis=1)[:,::-1][:,:count]
        if not np.allclose(actual,expected,atol=2e-6,rtol=2e-6) or not np.allclose(actual,np.take_along_axis(scores,indices,axis=1),atol=2e-6,rtol=2e-6) or any(len(set(row))!=count for row in indices):
            raise ValueError("Ranking reference check failed")
        return {"engine":"MatDaemon","source_commit":SOURCE,"backend":"numpy","operation":name,"duration_seconds":elapsed,"reference_verified":True,**{x:result[x] for x in ("top_k","top_scores","scores_shape")}}
    start=time.perf_counter()
    out=fn()
    elapsed=time.perf_counter()-start
    expected=ref()
    if not np.isfinite(out).all() or not np.allclose(out,expected,rtol=1e-9,atol=1e-8):raise ValueError("Numerical reference check failed")
    return {"engine":"MatDaemon","source_commit":SOURCE,"backend":"numpy","operation":name,"duration_seconds":elapsed,"shape":list(out.shape),"result":out.tolist(),"max_abs_error":float(np.max(np.abs(out-expected))),"reference_verified":True}
