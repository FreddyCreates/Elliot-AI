"""Real Chromium Web Locks acceptance: no model generation or physical iPhone claim."""
import functools
import http.server
import os
import tempfile
import shutil
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

source=Path(__file__).resolve().parents[1]/'public/assets/mobile-runtime.js'
tmp=tempfile.TemporaryDirectory(); root=Path(tmp.name)
(root/'assets').mkdir(); shutil.copyfile(source,root/'assets/mobile-runtime.js'); (root/'index.html').write_text('<!doctype html><title>Elliot locks test</title>')
server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(root)))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f'http://127.0.0.1:{server.server_port}'
try:
    with sync_playwright() as p:
        executable=os.getenv('CHROMIUM_PATH') or None
        browser=p.chromium.launch(executable_path=executable,args=['--no-sandbox'])
        ctx=browser.new_context(user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)',viewport={'width':390,'height':844},has_touch=True,is_mobile=True)
        a,b=ctx.new_page(),ctx.new_page()
        for page in (a,b):
            page.goto(base+'/');page.on('dialog',lambda d:d.accept());page.add_script_tag(url=base+'/assets/mobile-runtime.js')
            assert page.evaluate('ElliotMobileRuntime.mobile && !!navigator.locks')
        # Native browser lock shared between two pages; keep a warm lease.
        assert a.evaluate('ElliotMobileRuntime.guard(async()=>42,()=>true)')==42
        assert b.evaluate("ElliotMobileRuntime.guard(async()=>99).then(()=>false,e=>e.message.includes('Another local agent'))")
        assert a.evaluate("async()=>{let done;const pending=ElliotMobileRuntime.guard(()=>new Promise(r=>done=r),()=>true);const rejected=await ElliotMobileRuntime.guard(async()=>99).then(()=>false,e=>e.message.includes('Another local inference'));ElliotMobileRuntime.release();done(7);return rejected && await pending===7}")
        b.wait_for_function("async()=>await navigator.locks.request('elliot.local.subagent.v1',{ifAvailable:true},l=>!!l)")
        assert b.evaluate('ElliotMobileRuntime.guard(async()=>13)')==13
        a.evaluate("()=>{localStorage.setItem('elliot.model.v1','qwen05');ElliotMobileRuntime.begin('qwen15','job');ElliotMobileRuntime.end('chat')}")
        assert a.evaluate("sessionStorage.getItem('elliot.inference.active.v1')")=='qwen15'
        a.reload();a.add_script_tag(url=base+'/assets/mobile-runtime.js')
        assert a.evaluate("ElliotMobileRuntime.recovered && ElliotMobileRuntime.interruptedModel==='qwen15' && localStorage.getItem('elliot.model.v1')==='qwen05'")
        browser.close()
        print('REAL_CHROMIUM: cross-tab exclusion, warm overlap rejection, deferred release, marker isolation and reload recovery passed')
finally:
    server.shutdown();server.server_close();tmp.cleanup()
