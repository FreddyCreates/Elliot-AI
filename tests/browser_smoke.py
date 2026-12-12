"""Real Chromium against a loopback Uvicorn process on the isolated CI runner."""
import os
import sys
import subprocess
import tempfile
import time
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright

key="browser-ci-only-not-a-secret-1234567"
with tempfile.TemporaryDirectory() as tmp:
    env={**os.environ,"ELLIOT_API_KEY":key,"ELLIOT_DB":str(Path(tmp)/"db.sqlite3")}
    proc=subprocess.Popen([sys.executable,"-m","uvicorn","elliot.main:app","--host","127.0.0.1","--port","8765"],env=env)
    try:
        for _ in range(60):
            try:
                if httpx.get("http://127.0.0.1:8765/health",timeout=1).status_code==200:break
            except httpx.HTTPError:time.sleep(.25)
        else: raise AssertionError("Server did not start")
        with sync_playwright() as p:
            browser=p.chromium.launch()
            for name,viewport in [("mobile",{"width":390,"height":844}),("desktop",{"width":1440,"height":900})]:
                page=browser.new_page(viewport=viewport,is_mobile=name=="mobile",has_touch=name=="mobile")
                errors=[]
                page.on("pageerror",lambda err:errors.append(str(err)))
                page.on("dialog",lambda dialog:dialog.accept())
                page.goto("http://127.0.0.1:8765/")
                assert "Elliot" in page.title()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                page.screenshot(path=f"elliot-{name}.png")
                page.locator("#top-connect").click()
                page.locator("#secret").fill(key)
                page.locator("#auth-form button[type=submit]").click()
                page.wait_for_function("document.getElementById('conn-caption').textContent.startsWith('Connected')")
                page.locator((".bottom-tabs" if name=="mobile" else ".sidebar")+" [data-view=work]").click()
                page.locator("#graph-values").fill("12,8,24,16")
                page.locator("#graph-form button").click()
                page.get_by_text("Authorize and execute exact steps").click()
                page.get_by_text("Mission · completed",exact=True).wait_for()
                page.get_by_text("✓ Receipt digest and controller HMAC verified").wait_for()
                assert '"exact": "15"' in page.locator("#task-detail").inner_text()
                page.screenshot(path=f"elliot-{name}-proof.png")
                assert not errors,errors
                page.close()
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
