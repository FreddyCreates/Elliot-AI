"""First-party MCP 2025-06-18 / 2025-03-26 JSON-RPC tool server.
Stdio and stateless Streamable HTTP JSON responses; no server push or OAuth.
"""
import json
import sys
from .tools import schemas, invoke, canonical

VERSIONS=('2025-06-18','2025-03-26')


def error(rid,code,message):
    return {'jsonrpc':'2.0','id':rid,'error':{'code':code,'message':message}}


def dispatch(req):
    if not isinstance(req,dict) or req.get('jsonrpc')!='2.0' or not isinstance(req.get('method'),str):
        return error(None,-32600,'Invalid Request')
    rid=req.get('id'); method=req['method']; params=req.get('params',{})
    if ('id' in req and type(rid) not in (int,str)) or not isinstance(params,dict):
        return error(None,-32600,'Invalid Request')
    if 'id' not in req: return None  # notifications never execute tools
    if method=='initialize':
        if not isinstance(params.get('protocolVersion'),str) or not isinstance(params.get('capabilities'),dict) or not isinstance(params.get('clientInfo'),dict):
            return error(rid,-32602,'Invalid initialize parameters')
        version=params['protocolVersion'] if params['protocolVersion'] in VERSIONS else VERSIONS[0]
        result={'protocolVersion':version,'capabilities':{'tools':{'listChanged':False}},'serverInfo':{'name':'elliot-native-audit','version':'0.3.0'}}
    elif method=='ping': result={}
    elif method=='tools/list': result={'tools':schemas()}
    elif method=='tools/call':
        try:
            output=invoke(params.get('name'),params.get('arguments',{}))
            result={'content':[{'type':'text','text':canonical(output)}],'isError':False}
        except (ValueError,TypeError,OverflowError,RecursionError) as e:
            result={'content':[{'type':'text','text':str(e)[:200]}],'isError':True}
    else: return error(rid,-32601,'Method not found')
    return {'jsonrpc':'2.0','id':rid,'result':result}


def main():
    # No bearer secret required for the local subprocess: only pure supplied-input tools.
    initialized=False
    while True:
        raw=sys.stdin.buffer.readline(65537)
        if not raw: break
        if len(raw)>65536:
            print(canonical(error(None,-32600,'Message too large')),flush=True)
            if not raw.endswith(b'\n'): break
            continue
        try: req=json.loads(raw)
        except (ValueError,UnicodeError,RecursionError): response=error(None,-32700,'Parse error')
        else:
            method=req.get('method') if isinstance(req,dict) else None
            if method=='notifications/initialized' and 'id' not in req and initialized:
                response=None
            elif method in ('tools/list','tools/call') and not initialized:
                response=error(req.get('id'),-32002,'Initialize first') if 'id' in req else None
            else:
                response=dispatch(req)
                if method=='initialize' and response and 'result' in response: initialized=True
        if response is not None: print(canonical(response),flush=True)

if __name__=='__main__': main()
