"""First-party, deterministic Python tools. No filesystem, network or exec."""
import hashlib
import json
import math
import statistics


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def numbers(values):
    if not isinstance(values, list) or not 1 <= len(values) <= 256:
        raise ValueError('Provide 1-256 numbers')
    if any(type(v) not in (int, float) or abs(v) > 1e12 or not math.isfinite(v) for v in values):
        raise ValueError('Values must be finite numbers within +/-1e12')
    return values


def summarize(values):
    v = numbers(values)
    return dict(count=len(v), sum=math.fsum(v), mean=statistics.mean(v), median=statistics.median(v), minimum=min(v), maximum=max(v), population_stdev=statistics.pstdev(v))


def threshold(values, limit):
    v = numbers(values)
    numbers([limit])
    hits = [{'index': i, 'value': x} for i, x in enumerate(v) if x > limit]
    return dict(limit=limit, count=len(v), exceedances=hits, exceedance_count=len(hits), exceedance_fraction=len(hits)/len(v))


def fingerprint(text):
    if not isinstance(text, str) or len(text) > 12000:
        raise ValueError('Text must be at most 12000 characters')
    raw = text.encode('utf-8')
    return dict(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))


def audit_input(values, limit, evidence):
    return fingerprint(canonical({'values': values, 'limit': limit, 'evidence': evidence}))


NUMBERS = {'type':'array','items':{'type':'number'},'minItems':1,'maxItems':256}
TOOL_REGISTRY = {
    'elliot_summarize': ('Compute descriptive statistics for numeric observations.', {'values':NUMBERS}, summarize),
    'elliot_threshold': ('Find observations strictly above a specified limit; indices are zero-based.', {'values':NUMBERS,'limit':{'type':'number'}}, threshold),
    'elliot_fingerprint': ('Return SHA-256 and UTF-8 byte count of supplied text.', {'text':{'type':'string','maxLength':12000}}, fingerprint),
}


def schemas():
    return [{'name': name,'description': desc,'inputSchema': {'type':'object','properties':props,'required':list(props),'additionalProperties':False},'annotations':{'readOnlyHint':True,'destructiveHint':False,'idempotentHint':True,'openWorldHint':False}} for name,(desc,props,_) in sorted(TOOL_REGISTRY.items())]


def invoke(name, arguments):
    if not isinstance(name, str) or name not in TOOL_REGISTRY:
        raise ValueError('Unknown or unauthorized tool')
    _, props, fn = TOOL_REGISTRY[name]
    if not isinstance(arguments, dict) or set(arguments) != set(props):
        raise ValueError('Invalid arguments')
    if len(canonical(arguments)) > 18000:
        raise ValueError('Argument budget exceeded')
    result=fn(**arguments)
    if len(canonical(result))>40000: raise ValueError('Tool output exceeds budget')
    return result


def delta(baseline, current):
    numbers([baseline, current])
    change=current-baseline
    relative=None if baseline==0 else 100*change/abs(baseline)
    if relative is not None and not math.isfinite(relative): raise ValueError('Relative change outside numeric range')
    return {'baseline':baseline,'current':current,'difference':change,'percent_change':relative}


def trend(values):
    v=numbers(values)
    if len(v)<2: raise ValueError('Trend requires at least two observations')
    x=list(range(len(v))); fit=statistics.linear_regression(x,v)
    return {'count':len(v),'slope_per_observation':fit.slope,'intercept':fit.intercept,
            'r_squared':None if min(v)==max(v) else statistics.correlation(x,v)**2,
            'first':v[0],'last':v[-1]}


def percentile(values, percentile):
    v=sorted(numbers(values)); numbers([percentile])
    if not 0<=percentile<=100: raise ValueError('Percentile must be between 0 and 100')
    p=(len(v)-1)*percentile/100; lo=math.floor(p); hi=math.ceil(p)
    return {'count':len(v),'percentile':percentile,'value':v[lo]+(v[hi]-v[lo])*(p-lo),'method':'linear interpolation (type 7)'}


# Keep the v0.2 model capability scope fixed; the expanded native catalog is
# available to explicitly approved workflows and read-only MCP clients.
HF_TOOL_NAMES=frozenset(TOOL_REGISTRY)
TOOL_REGISTRY.update({
    'elliot_delta':('Compare two scalars, including absolute and relative change.',{'baseline':{'type':'number'},'current':{'type':'number'}},delta),
    'elliot_trend':('Fit an ordinary least squares trend over observation index.',{'values':NUMBERS},trend),
    'elliot_percentile':('Compute a linearly interpolated sample percentile.',{'values':NUMBERS,'percentile':{'type':'number'}},percentile),
})
