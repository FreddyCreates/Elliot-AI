"""Actual cold-worker offline inference; no mocked model output."""
import os
import subprocess
import sys
import time
import json
import httpx
from playwright.sync_api import sync_playwright

base="http://127.0.0.1:8877"
proc=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port","8877"])
try:
    for _ in range(80):
        try:
            if httpx.get(base+"/health",timeout=1).status_code==200: break
        except httpx.HTTPError: pass
        time.sleep(.25)
    else: raise RuntimeError("Local server did not start")
    with sync_playwright() as p:
        browser=p.chromium.launch()
        ctx=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        page=ctx.new_page()
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(base,wait_until="domcontentloaded")
        page.wait_for_function("Boolean(window.ElliotSDK && navigator.serviceWorker.controller)",timeout=60000)
        assert page.locator("#hub-search").count()==1
        assert page.locator("#library-model option").count()>=4
        page.locator(".bottom-tabs [data-view=research]").click()
        page.locator("#hub-query").fill("SmolLM2-135M-Instruct")
        page.locator("#hub-search button").click()
        candidate=page.locator("#hub-results button").filter(has_text="onnx-community/SmolLM2-135M-Instruct-ONNX-MHA").first
        candidate.wait_for(timeout=45000)
        candidate.click()
        page.locator("#hub-results").get_by_text("Add Q8",exact=False).first.wait_for(timeout=45000)
        print("LIVE_HUB_DISCOVERY_EVIDENCE",page.locator("#hub-results").inner_text()[:1000])
        page.evaluate("window.ElliotSDK.select('smol135')")
        online=page.evaluate("window.ElliotSDK.generate('What is the capital of France?')")
        assert isinstance(online,str) and online.strip(),online
        ctx.set_offline(True)
        page.reload(wait_until="domcontentloaded",timeout=30000)
        page.wait_for_function("Boolean(window.ElliotSDK && !navigator.onLine)",timeout=30000)
        result=page.evaluate("window.ElliotSDK.offlineProbe()")
        assert result["network_online"] is False and result["model_files_local_only"] and result["text"].strip(),result
        assert not errors,errors
        print("OFFLINE_GENERATION_EVIDENCE",json.dumps(result))
        # New research path: actual worker using the same cached shell, offline.
        layer=page.evaluate("""async()=>await ElliotSDK.layerResearch(Array.from({length:512},(_,i)=>((i%15)-7)*.125),64,.025)""")
        assert layer["result"]["passed"] and layer["result"]["candidate_holdout"]["packed_bytes"]<layer["result"]["baseline_holdout"]["packed_bytes"],layer
        print("LAYER_OUTPUT_EVIDENCE",json.dumps(layer["result"]))
        suite=page.evaluate("ElliotSDK.benchmarkSuite()")
        assert suite["completed"]==suite["total"]==5,suite
        assert all(isinstance(x["actual"],str) and x["actual"].strip() and x["generation_ms"]>0 for x in suite["cases"]),suite
        print("FROZEN_MODEL_EVIDENCE",json.dumps(suite))
        os.makedirs("evidence",exist_ok=True)
        with open("evidence/layer-and-model-research.json","w") as out:json.dump({"layer":layer,"suite":suite,"offline":result},out,indent=2)
        assert not errors,errors
        page.screenshot(path="elliot-offline.png")
        browser.close()
finally:
    proc.terminate()
    proc.wait(timeout=10)
