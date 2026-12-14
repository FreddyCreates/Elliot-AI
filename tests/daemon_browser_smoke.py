"""Two real HTTP processes and a worker; close the browser before execution."""
import os,sys,time,subprocess,tempfile
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright,expect
WEB="http://127.0.0.1:8879"
HOST="http://127.0.0.1:8880"
KEY="daemon-browser-test-only-123456789"
with tempfile.TemporaryDirectory() as tmp:
    env={**os.environ,"ELLIOT_DB":str(Path(tmp)/"db.sqlite3"),"ELLIOT_API_KEY":"owner-browser-test-only-123456789","ELLIOT_DAEMON_KEY":KEY,"ELLIOT_DAEMON_ORIGINS":WEB}
    processes=[]
    try:
        for module,port in [("app:app","8879"),("elliot.main:app","8880")]:
            processes.append(subprocess.Popen([sys.executable,"-m","uvicorn",module,"--host","127.0.0.1","--port",port],env=env))
        for base in [WEB,HOST]:
            for _ in range(100):
                try:
                    if httpx.get(base+"/health",timeout=1).status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(.2)
            else:raise RuntimeError("Server failed to start")
        with sync_playwright() as p:
            browser=p.chromium.launch()
            ctx=browser.new_context(viewport={"width":390,"height":844})
            page=ctx.new_page()
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(WEB)
            expect(page.locator("#conn-caption")).to_have_text("Device workspace · local storage")
            page.locator("#open-subagents").click()
            page.locator(".daemon-panel summary").click()
            def pair():
                page.locator("#daemon-url").fill(HOST)
                page.locator("#daemon-key").fill(KEY)
                page.locator("#daemon-connect button").click()
                expect(page.locator("#daemon-message")).to_contain_text("Paired")
            pair()
            page.locator("#daemon-objective").fill("Calculate 18*7+4")
            page.locator("#daemon-plan button").click()
            page.get_by_role("button",name="Authorize background execution").click()
            expect(page.locator("#daemon-message")).to_contain_text("queued on host")
            assert not errors,errors
            page.close()
            # No page or browser worker exists while this subprocess performs actual computation.
            subprocess.run([sys.executable,"-m","elliot.daemon_worker","--once"],env=env,check=True,timeout=60)
            h={"Authorization":"Bearer "+KEY}
            j=httpx.get(HOST+"/api/daemon/jobs",headers=h).json()[0]
            assert j["state"]=="completed" and j["results"][0]["output"]["result"]==130,j
            page=ctx.new_page()
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(WEB)
            page.locator("#open-subagents").click()
            page.locator(".daemon-panel summary").click()
            pair()
            page.get_by_role("button",name="Import verified delivery").click()
            expect(page.locator("#daemon-message")).to_contain_text("imported")
            assert page.evaluate("JSON.parse(localStorage.getItem('elliot.device.v1')).threads.some(t=>t.messages.some(m=>m.content.includes('130')))") 
            assert not errors,errors
            page.screenshot(path="elliot-daemon-delivery.png")
            print("DAEMON_ACCEPTANCE: real Python calculation 130 with browser closed; receipt imported after reconnect")
            browser.close()
    finally:
        for proc in processes:proc.terminate()
        for proc in processes:proc.wait(timeout=10)
