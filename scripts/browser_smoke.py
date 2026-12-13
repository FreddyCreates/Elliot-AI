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
        env={**os.environ,'ELLIOT_API_KEY':key,'ELLIOT_MCP_KEY':secrets.token_urlsafe(32),'ELLIOT_DB':str(Path(td)/'original.sqlite3'),'ELLIOT_STUDIO_DB':str(Path(td)/'browser.sqlite3'),'ELLIOT_STUDIO_HOSTS':'127.0.0.1,localhost','HF_TOKEN':'','ELLIOT_HF_MODEL':'','ELLIOT_MODEL_PROVIDER':'huggingface'}
        url=f'http://127.0.0.1:{port}/studio/'
        with (OUT/'browser-server.log').open('w') as log:
            proc=subprocess.Popen([sys.executable,'-m','uvicorn','elliot.studio.mount:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(100):
                    try:
                        urllib.request.urlopen(url+'health',timeout=0.5).close();break
                    except Exception:time.sleep(.1)
                else:raise RuntimeError('Local server did not start')
                with sync_playwright() as p:
                    browser=p.chromium.launch(executable_path=os.getenv('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or None,headless=True)
                    page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
                    errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
                    page.goto(url);expect(page.get_by_role('heading',name='Unlock workspace')).to_be_visible()
                    page.locator('#key').fill('wrong-credential-'+'x'*20);page.get_by_role('button',name='Connect',exact=True).click();expect(page.locator('#notice')).to_contain_text('Invalid credential')
                    page.locator('#key').fill(key);page.get_by_role('button',name='Connect',exact=True).click();expect(page.get_by_role('heading',name='Define a mission')).to_be_visible()
                    expect(page.locator('#hf-state')).to_have_text('Not set')
                    expect(page.locator('.recipe-card')).to_have_count(6)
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
                    # Run the practical API-backed recipe, including edit validation.
                    page.locator('#new').click()
                    page.locator('[data-recipe="budget-variance"]').click()
                    expect(page.locator('#recipe-preview .graph-node')).to_have_count(3)
                    page.locator('#recipe-values').fill('[1300,820,470]')
                    page.get_by_role('button',name='Create reviewable mission').click()
                    expect(page.locator('#notice')).to_contain_text('matching planned and actual')
                    page.locator('#recipe-values').fill('[1300,820,470,310]')
                    page.get_by_role('button',name='Create reviewable mission').click()
                    expect(page.locator('#mission-state')).to_have_text('AWAITING APPROVAL')
                    page.get_by_role('button',name='Approve & run',exact=True).click()
                    expect(page.locator('#mission-state')).to_have_text('COMPLETED')
                    expect(page.locator('#result-cards')).to_contain_text('5.4545%')
                    expect(page.locator('#final-text')).to_contain_text('Completed 3 Python tools')
                    page.locator('#workflow-output-details summary').click()
                    expect(page.locator('#workflow-output')).to_contain_text('2750')
                    page.locator('#workflow-output-details summary').click()
                    expect(page.locator('#mission-graph .graph-node.done')).to_have_count(3)
                    page.screenshot(path=str(OUT/'studio-usecase-completed.png'),full_page=True)
                    with page.expect_download() as dl:page.locator('#download-proof').click()
                    dl.value.save_as(str(OUT/'browser-usecase-proof.json'))
                    # Local API reference works under the combined /studio mount.
                    docs=browser.new_page(viewport={'width':1200,'height':900})
                    docs.goto(url+'docs');expect(docs.get_by_role('heading',name='Elliot Studio API')).to_be_visible()
                    assert docs.locator('table tbody tr').count()>=20
                    docs.screenshot(path=str(OUT/'studio-api-reference.png'),full_page=True);docs.close()
                    # Verify mobile layout and restored mission in a second browser context.
                    mobile=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,device_scale_factor=1)
                    mobile.goto(url);mobile.locator('#key').fill(key);mobile.get_by_role('button',name='Connect',exact=True).click();expect(mobile.get_by_role('heading',name='Define a mission')).to_be_visible()
                    assert mobile.evaluate('document.documentElement.scrollWidth === window.innerWidth')
                    mobile.screenshot(path=str(OUT/'studio-mobile.png'),full_page=True)
                    mobile.locator('#history button').first.click();expect(mobile.locator('#receipt-status')).to_have_text('HMAC VERIFIED')
                    assert mobile.evaluate('document.documentElement.scrollWidth === window.innerWidth')
                    assert not errors,errors
                    # Record a real, reproducible product walkthrough with sample observations.
                    # Small pauses make the actual UI actions readable in the exported video.
                    demo_context=browser.new_context(viewport={'width':1440,'height':1000},record_video_dir=str(OUT/'video'),record_video_size={'width':1440,'height':1000},accept_downloads=True)
                    demo=demo_context.new_page();demo.goto(url)
                    demo.locator('#key').fill(key);demo.get_by_role('button',name='Connect',exact=True).click()
                    expect(demo.locator('.recipe-card')).to_have_count(6)
                    demo.wait_for_timeout(1800)
                    demo.locator('[data-recipe="latency-slo"]').click()
                    expect(demo.locator('#recipe-preview .graph-node')).to_have_count(5)
                    demo.wait_for_timeout(1800)
                    demo.get_by_role('button',name='Create reviewable mission').click()
                    expect(demo.locator('#mission-state')).to_have_text('AWAITING APPROVAL')
                    demo.wait_for_timeout(1800)
                    demo.get_by_role('button',name='Approve & run',exact=True).click()
                    expect(demo.locator('#mission-state')).to_have_text('COMPLETED')
                    demo.locator('#result-cards').scroll_into_view_if_needed();demo.wait_for_timeout(2200)
                    demo.screenshot(path=str(OUT/'studio-demo-results.png'),full_page=True)
                    with demo.expect_download() as dl:demo.locator('#download-proof').click()
                    dl.value.save_as(str(OUT/'demo-proof.json'))
                    demo.wait_for_timeout(1800)
                    demo.locator('#new').click();demo.evaluate('window.scrollTo(0,0)');demo.wait_for_timeout(1800)
                    demo.screenshot(path=str(OUT/'studio-home.png'))
                    video=demo.video;demo_context.close();video.save_as(str(OUT/'elliot-studio-demo.webm'))
                    if shutil.which('ffmpeg'):
                        subprocess.run(['ffmpeg','-y','-i',str(OUT/'elliot-studio-demo.webm'),'-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',str(OUT/'elliot-studio-demo.mp4')],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    browser.close()
                print('PASS: actual Chromium + local Uvicorn + real SQLite; rejected invalid key, created mission, approved and ran 3 Python tools, exported verified receipt, restored mission after reload, five-node workflow, editable budget use case, local API docs, signed proof exports, mobile layout without horizontal overflow and real demo video. Tested combined /studio/ mount. No provider call.')
            finally:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=='__main__':main()

