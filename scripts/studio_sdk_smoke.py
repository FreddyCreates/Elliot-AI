"""Real TCP SDK acceptance and official MCP Python SDK interoperability.

Creates isolated temporary databases and credentials, executes all six native
recipes, verifies portable proofs, and calls the actual MCP server over HTTP
and stdio. No hosted model requests or provider credentials are used.
"""
import asyncio
from importlib.metadata import version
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
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from elliot.studio.client import ElliotClient
from elliot.studio.portable import check


async def inspect_mcp(session):
    initialized=await session.initialize()
    listing=await session.list_tools()
    assert len(listing.tools)==6
    result=await session.call_tool('elliot_threshold',{'values':[120,240,310,180],'limit':250})
    assert not result.isError
    output=json.loads(result.content[0].text)
    assert output['exceedance_count']==1 and output['exceedances']==[{'index':2,'value':310}]
    denied=await session.call_tool('shell',{})
    assert denied.isError
    return {'protocol':initialized.protocolVersion,'tools':sorted(t.name for t in listing.tools),'result':output,'unknown_tool_denied':denied.isError}


async def mcp_checks(url,key,env):
    async with httpx.AsyncClient(headers={'Authorization':'Bearer '+key},trust_env=False,timeout=10) as http:
        async with streamable_http_client(url+'studio/mcp',http_client=http,terminate_on_close=False) as (read,write,_):
            async with ClientSession(read,write) as session:
                http_result=await inspect_mcp(session)
    params=StdioServerParameters(command=sys.executable,args=['-m','elliot.studio.mcp_server'],cwd=str(ROOT),env=env)
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            stdio_result=await inspect_mcp(session)
    return {'http':http_result,'stdio':stdio_result,'official_sdk_version':version('mcp')}


def main():
    out=ROOT/'evidence';out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='elliot-sdk-') as td:
        key=secrets.token_urlsafe(32);mcp_key=secrets.token_urlsafe(32)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        url=f'http://127.0.0.1:{port}/'
        env={**os.environ,'ELLIOT_API_KEY':key,'ELLIOT_MCP_KEY':mcp_key,
             'ELLIOT_DB':str(Path(td)/'legacy.sqlite3'),'ELLIOT_STUDIO_DB':str(Path(td)/'studio.sqlite3'),
             'ELLIOT_STUDIO_HOSTS':'127.0.0.1','ELLIOT_MODEL_PROVIDER':'huggingface','HF_TOKEN':'','ELLIOT_HF_MODEL':''}
        with (out/'sdk-server.log').open('w') as log:
            proc=subprocess.Popen([sys.executable,'-m','uvicorn','elliot.studio.mount:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                with httpx.Client(trust_env=False,timeout=2) as health:
                    for _ in range(100):
                        try:
                            if health.get(url+'studio/health').status_code==200:break
                        except httpx.HTTPError:pass
                        if proc.poll() is not None:raise RuntimeError('Server exited before readiness')
                        time.sleep(.1)
                    else:raise RuntimeError('Server did not become ready')
                recipes=[]
                with ElliotClient(url+'studio/',key) as client:
                    assert not client.status()['provider']['configured']
                    catalog=client.use_cases();assert len(catalog)==6
                    pin=client.public_key()['public_key']
                    for case in catalog:
                        mission=client.create_use_case(case['id'],**case['example'])
                        # The SDK may drive approved work, but cannot approve by itself.
                        assert client.run_approved(mission['id'])['state']=='awaiting_approval'
                        assert mission['spec']['goal']==case['example']['goal']
                        client.approve(mission['id'],mission['spec_sha256'])
                        mission=client.run_approved(mission['id'])
                        assert mission['state']=='completed' and mission['receipt_valid']
                        proof=client.proof(mission['id']);assert check(proof,pin)['valid']
                        outputs=json.loads(mission['final'])['outputs']
                        assert outputs['current']['sum']==sum(case['example']['values'])
                        recipes.append({'id':case['id'],'state':mission['state'],'turns':mission['turns'],'proof_valid':True,'outputs':outputs})
                mcp=asyncio.run(mcp_checks(url,mcp_key,env))
                evidence={'transport':'actual loopback TCP and subprocess stdio','sdk_recipes':recipes,'mcp':mcp,'hosted_inference_calls':0}
                (out/'sdk-acceptance.json').write_text(json.dumps(evidence,indent=2)+'\n')
                print('PASS: ElliotClient executed all six recipes over actual TCP at /studio/; every signed proof verified. Official MCP Python SDK '+version('mcp')+' initialized, listed six tools, called threshold, and denied shell over HTTP and stdio. No hosted inference calls.')
            finally:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()


if __name__=='__main__':main()
