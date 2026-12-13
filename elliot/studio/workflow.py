"""Versioned, pure-tool DAGs. One wave per durable runtime turn.
References are explicit whole-argument bindings, never expressions or code.
"""
import asyncio
import re
from .tools import canonical, invoke, TOOL_REGISTRY, numbers

VERSION='elliot.workflow.v1'
MAX_NODES=12
MAX_WIDTH=4
MAX_DEPTH=6
IDENT=re.compile(r'^[a-z][a-z0-9_]{0,31}$')
OUTPUTS={
 'elliot_summarize':{'count','sum','mean','median','minimum','maximum','population_stdev'},
 'elliot_threshold':{'limit','count','exceedances','exceedance_count','exceedance_fraction'},
 'elliot_fingerprint':{'sha256','bytes'},
 'elliot_delta':{'baseline','current','difference','percent_change'},
 'elliot_trend':{'count','slope_per_observation','intercept','r_squared','first','last'},
 'elliot_percentile':{'count','percentile','value','method'},
}

def ref(value):
    if not isinstance(value,dict): return None
    if set(value)!={'$ref'} or not isinstance(value['$ref'],str): raise ValueError('Expected an explicit output reference')
    parts=value['$ref'].split('.')
    if len(parts)!=2 or not all(IDENT.fullmatch(x) for x in parts): raise ValueError('Reference must be node.field')
    return tuple(parts)


def validate_literal(value,schema):
    t=schema['type']
    if t=='number': numbers([value])
    elif t=='array': numbers(value)
    elif t=='string':
        if not isinstance(value,str) or len(value)>schema.get('maxLength',12000): raise ValueError('Invalid text argument')
    else: raise ValueError('Unsupported argument schema')


def parse(graph):
    if not isinstance(graph,dict) or set(graph)!={'version','nodes'} or graph['version']!=VERSION: raise ValueError('Invalid workflow version or shape')
    if len(canonical(graph).encode())>32000: raise ValueError('Workflow exceeds input budget')
    nodes=graph['nodes']
    if not isinstance(nodes,list) or not 1<=len(nodes)<=MAX_NODES: raise ValueError('Workflow needs 1-12 nodes')
    by_id={}; deps={}
    for node in nodes:
        if not isinstance(node,dict) or set(node)!={'id','tool','arguments'}: raise ValueError('Invalid node shape')
        i,t,a=node['id'],node['tool'],node['arguments']
        if not isinstance(i,str) or not IDENT.fullmatch(i) or i in by_id: raise ValueError('Invalid or duplicate node ID')
        if not isinstance(t,str) or t not in TOOL_REGISTRY: raise ValueError('Unknown workflow tool')
        props=TOOL_REGISTRY[t][1]
        if not isinstance(a,dict) or set(a)!=set(props): raise ValueError('Invalid node arguments')
        deps[i]=set(); by_id[i]=node
        for k,v in a.items():
            binding=ref(v)
            if binding: deps[i].add(binding[0])
            else: validate_literal(v,props[k])
    for i,n in by_id.items():
        for k,v in n['arguments'].items():
            binding=ref(v)
            if binding:
                source,field=binding
                if source not in by_id or field not in OUTPUTS[by_id[source]['tool']]: raise ValueError('Unknown referenced output')
                if field in {'percent_change','r_squared','exceedances'}: raise ValueError('Nullable or structured field cannot be bound')
                kind='string' if field in {'sha256','method'} else 'number'
                if TOOL_REGISTRY[n['tool']][1][k]['type']!=kind: raise ValueError('Reference type does not match argument')
    waves=[]; done=set()
    while len(done)<len(nodes):
        ready=[n for n in nodes if n['id'] not in done and deps[n['id']]<=done]
        if not ready: raise ValueError('Cyclic workflow')
        if len(ready)>MAX_WIDTH or len(waves)>=MAX_DEPTH: raise ValueError('Workflow width or depth limit exceeded')
        waves.append(ready); done.update(n['id'] for n in ready)
    return waves


def resolve(node,outputs):
    args={}
    for k,v in node['arguments'].items():
        binding=ref(v)
        args[k]=outputs[binding[0]][binding[1]] if binding else v
    return args


def committed_outputs(events):
    result={}
    for ev in events:
        if ev['kind']=='tool.result' and 'node_id' in ev['payload']:
            p=ev['payload']; i=p['node_id']
            if i in result: raise ValueError('Duplicate workflow result')
            result[i]=p['output']
    return result


async def advance_wave(graph,events):
    waves=parse(graph); outputs=committed_outputs(events)
    for level,wave in enumerate(waves):
        ids={n['id'] for n in wave}
        if ids<=outputs.keys(): continue
        if ids & outputs.keys(): raise ValueError('Incomplete committed wave')
        async def run(node):
            a=resolve(node,outputs)
            value=await asyncio.to_thread(invoke,node['tool'],a)
            return {'node_id':node['id'],'wave':level,'name':node['tool'],'arguments':a,'output':value}
        # All tools are pure. A failed sibling discards the whole wave.
        results=await asyncio.gather(*(run(n) for n in wave),return_exceptions=True)
        for result in results:
            if isinstance(result,BaseException): raise result
        updated={**outputs,**{p['node_id']:p['output'] for p in results}}
        final=canonical({'completed_nodes':len(updated),'outputs':updated}) if level==len(waves)-1 else None
        return [('tool.result',p) for p in results],final
    raise ValueError('No pending workflow wave')


def verify_trace(graph,events,completed,final):
    """Reconstruct exact approved argument bindings, wave order and completeness."""
    try:
        waves=parse(graph); outputs={}; results=[e['payload'] for e in events if e['kind']=='tool.result']; offset=0
        for level,wave in enumerate(waves):
            if offset==len(results): break
            if len(results)-offset<len(wave): return False
            new={}
            for n,p in zip(wave,results[offset:offset+len(wave)]):
                args=resolve(n,outputs)
                if p['node_id']!=n['id'] or p['wave']!=level or p['name']!=n['tool'] or canonical(p['arguments'])!=canonical(args):return False
                if canonical(p['output'])!=canonical(invoke(n['tool'],args)):return False
                new[n['id']]=p['output']
            outputs.update(new); offset+=len(wave)
        if offset!=len(results): return False
        if completed:
            return offset==sum(map(len,waves)) and final==canonical({'completed_nodes':len(outputs),'outputs':outputs})
        return True
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,RecursionError):return False


def comparison(baseline,current,limit):
    return {'version':VERSION,'nodes':[
        {'id':'baseline','tool':'elliot_summarize','arguments':{'values':baseline}},
        {'id':'current','tool':'elliot_summarize','arguments':{'values':current}},
        {'id':'p95','tool':'elliot_percentile','arguments':{'values':current,'percentile':95}},
        {'id':'threshold','tool':'elliot_threshold','arguments':{'values':current,'limit':limit}},
        {'id':'change','tool':'elliot_delta','arguments':{'baseline':{'$ref':'baseline.mean'},'current':{'$ref':'current.mean'}}},
    ]}
