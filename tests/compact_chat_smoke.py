"""Mobile geometry and existing controls on real Chromium, no model download."""
import subprocess,sys,time
import httpx
from playwright.sync_api import sync_playwright,expect
base="http://127.0.0.1:8891"
proc=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port","8891"])
try:
    for _ in range(100):
        try:
            if httpx.get(base+"/health",timeout=1).status_code==200:break
        except httpx.HTTPError:pass
        time.sleep(.2)
    else:raise RuntimeError("server unavailable")
    with sync_playwright() as p:
        b=p.chromium.launch()
        for width,height in [(390,650),(320,568),(430,780)]:
            page=b.new_page(viewport={"width":width,"height":height},is_mobile=True,has_touch=True)
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(base)
            expect(page.locator("#conn-caption")).to_have_text("Device workspace · local storage")
            assert page.locator(".bottom-tabs button").count()==5
            expect(page.locator("#local-model")).not_to_be_visible()
            composer=page.locator("#composer").bounding_box()
            nav=page.locator(".bottom-tabs").bounding_box()
            scroll=page.locator("#chat-scroll").bounding_box()
            assert scroll["y"]+scroll["height"]<=composer["y"]+1
            assert composer["y"]+composer["height"]<=nav["y"]+1
            assert nav["y"]+nav["height"]<=height+1
            assert scroll["height"]>=180
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.screenshot(path=f"elliot-compact-{width}.png")
            page.locator("#open-model-picker").click()
            expect(page.locator("#model-sheet")).to_be_visible()
            assert page.locator("#local-model option").count()>=4
            page.locator("#local-model").select_option("qwen05")
            page.locator("#close-model-picker").click()
            expect(page.locator("#model-pill")).to_contain_text("Qwen")
            page.locator("#open-subagents").click()
            expect(page.locator("#subagent-sheet")).to_be_visible()
            page.locator("#close-subagents").click()
            page.locator("#open-model-picker").click()
            page.locator("#browse-model-studio").click()
            expect(page.locator("[data-screen=research]")).to_be_visible()
            assert not errors,errors
            page.close()
        b.close()
    print("COMPACT_CHAT: three mobile viewports, nonoverlapping composer/navigation, model picker and subagent access")
finally:
    proc.terminate()
    proc.wait(timeout=10)
