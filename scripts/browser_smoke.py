"""Actual Chromium/HTTP/SQLite acceptance. Requires playwright and Chromium.
No provider calls, no deployment, no repository writes.
"""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'evidence'
OUT.mkdir(exist_ok=True)

def main():
    key=secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory() as td, socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close()
        env={**os.environ,'ELLIOT_API_KEY':key,'ELLIOT_MCP_KEY':secrets.token_urlsafe(32),'ELLIOT_STUDIO_DB':str(Path(td)/'browser.sqlite3'),'ELLIOT_STUDIO_HOSTS':'127.0.0.1,localhost','HF_TOKEN':'','ELLIOT_HF_MODEL':''}
        url=f'http://127.0.0.1:{port}/'
        with (OUT/'browser-server.log').open('w') as log:
            proc=subprocess.Popen([sys.executable,'-m','uvicorn','elliot.studio.api:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(100):
                    try:
                        urllib.request.urlopen(url+'health',timeout=0.5).close();break
                    except Exception:time.sleep(.1)
                else:raise RuntimeError('Local server did not start')
                with sync_playwright() as p:
                    browser=p.chromium.launch(executable_path=shutil.which('chromium') or shutil.which('google-chrome'),headless=True,args=['--no-sandbox'])
                    page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
                    errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
                    page.goto(url);expect(page.get_by_role('heading',name='Unlock workspace')).to_be_visible()
                    page.locator('#key').fill('wrong-credential-'+'x'*20);page.get_by_role('button',name='Connect',exact=True).click();expect(page.locator('#notice')).to_contain_text('Invalid credential')
                    page.locator('#key').fill(key);page.get_by_role('button',name='Connect',exact=True).click();expect(page.get_by_role('heading',name='Define a mission')).to_be_visible()
                    expect(page.locator('#hf-state')).to_have_text('Not set')
                    page.screenshot(path=str(OUT/'studio-desktop.png'),full_page=True)
                    page.locator('#goal').fill('Audit API response times against a 250 ms target')
                    page.locator('#values').fill('[120, 240, 310, 180]');page.locator('#limit').fill('250');page.locator('#evidence').fill('Sample latency measurements (ms); browser acceptance input.')
                    page.get_by_role('button',name='Create reviewable mission').click();expect(page.locator('#mission-state')).to_have_text('AWAITING APPROVAL')
                    page.get_by_role('button',name='Approve & run',exact=True).click();expect(page.locator('#mission-state')).to_have_text('COMPLETED',timeout=15000)
                    expect(page.locator('#final-text')).to_contain_text('Mean 212.5');expect(page.locator('#receipt-status')).to_have_text('HMAC VERIFIED')
                    with page.expect_download() as dl:page.get_by_role('button',name='Export evidence JSON').click()
                    download=dl.value;download.save_as(str(OUT/'native-audit-receipt.json'))
                    receipt=json.loads((OUT/'native-audit-receipt.json').read_text());assert receipt['receipt_valid'] and receipt['state']=='completed'
                    page.screenshot(path=str(OUT/'studio-completed.png'),full_page=True)
                    page.reload();expect(page.get_by_role('heading',name='Unlock workspace')).to_be_visible();assert page.locator('#key').input_value()==''
                    page.locator('#key').fill(key);page.get_by_role('button',name='Connect',exact=True).click();page.locator('#history button').first.click();expect(page.locator('#mission-state')).to_have_text('COMPLETED')
                    # Exercise the new workflow builder, library, graph trace and proof export.
                    page.locator('#new').click();page.locator('#goal').fill('Latency comparison')
                    page.locator('#mode').select_option('workflow');page.locator('#baseline-values').fill('[180,200,240,220]');page.locator('#current-values').fill('[120,240,310,180]');page.locator('#workflow-limit').fill('250')
                    page.locator('#compose-workflow').click();expect(page.locator('#graph-preview .graph-node')).to_have_count(5)
                    page.locator('#save-workflow').click();expect(page.locator('#notice')).to_contain_text('definition saved')
                    page.locator('#load-workflow').click();expect(page.locator('#notice')).to_contain_text('Definition loaded')
                    page.get_by_role('button',name='Create reviewable mission').click();expect(page.locator('#mission-state')).to_have_text('AWAITING APPROVAL')
                    page.get_by_role('button',name='Approve & run',exact=True).click();expect(page.locator('#mission-state')).to_have_text('COMPLETED',timeout=15000)
                    expect(page.locator('#mission-graph .graph-node.done')).to_have_count(5)
                    with page.expect_download() as dl:page.locator('#download-proof').click()
                    dl.value.save_as(str(OUT/'browser-workflow-proof.json'))
                    page.screenshot(path=str(OUT/'studio-workflow-completed.png'),full_page=True)
                    # Verify mobile layout and restored mission in a second browser context.
                    mobile=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,device_scale_factor=1)
                    mobile.goto(url);mobile.locator('#key').fill(key);mobile.get_by_role('button',name='Connect',exact=True).click();expect(mobile.get_by_role('heading',name='Define a mission')).to_be_visible()
                    assert mobile.evaluate('document.documentElement.scrollWidth === window.innerWidth')
                    mobile.screenshot(path=str(OUT/'studio-mobile.png'),full_page=True)
                    mobile.locator('#history button').first.click();expect(mobile.locator('#receipt-status')).to_have_text('HMAC VERIFIED')
                    assert mobile.evaluate('document.documentElement.scrollWidth === window.innerWidth')
                    assert not errors,errors
                    browser.close()
                print('PASS: actual Chromium + local Uvicorn + real SQLite; rejected invalid key, created mission, approved and ran 3 Python tools, exported verified receipt, restored mission after reload, mobile layout without horizontal overflow. No provider call.')
            finally:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=='__main__':main()
