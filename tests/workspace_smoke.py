"""Local workspace acceptance: real browser UI, persistence, scoping and SDK."""
import subprocess,sys,time
import httpx
from playwright.sync_api import sync_playwright,expect
base="http://127.0.0.1:8878"
proc=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port","8878"])
try:
    for _ in range(100):
        try:
            if httpx.get(base+"/health",timeout=1).status_code==200:break
        except httpx.HTTPError:pass
        time.sleep(.2)
    else:raise RuntimeError("Server unavailable")
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(base)
        expect(page.locator("#conn-caption")).to_have_text("Device workspace · local storage")
        def nav(name):
            tab=page.locator(".bottom-tabs [data-view="+name+"]")
            if tab.count():tab.click()
            else:
                page.locator("#open-drawer").click()
                page.locator(".sidebar [data-view="+name+"]").click()
        def create(name,brief,role=None):
            page.locator("#workspace-name").fill(name)
            page.locator("#workspace-brief").fill(brief)
            if role:page.locator("#workspace-role").fill(role)
            page.locator("#workspace-form button[type=submit]").click()
            expect(page.locator("#workspace-dialog")).not_to_be_visible()
        nav("agents")
        page.locator("#new-agent").click()
        create("Numerical analyst","Analyze actual evidence.","Research")
        card=page.locator("#agents-list article").filter(has_text="Numerical analyst")
        expect(card).to_be_visible()
        card.get_by_role("button",name="Chat",exact=True).click()
        expect(page.locator("#chat-context")).to_be_visible()
        assert page.evaluate("ElliotWorkspace.context().agent_id").startswith("agent_")
        nav("rooms")
        page.locator("#new-room").click()
        create("Precision research","Model compression experiments")
        page.locator("#room-detail").get_by_role("button",name="Memory",exact=True).click()
        page.locator("#room-detail").get_by_role("button",name="+ Add room note").click()
        create("Private room note","Holdout result 42")
        expect(page.locator("#room-detail")).to_contain_text("Holdout result 42")
        nav("memory")
        expect(page.locator("#memories")).not_to_contain_text("Holdout result 42")
        page.locator("#add-memory").click()
        create("Personal fact","Research protocol")
        page.locator("#memory-search").fill("protocol")
        expect(page.locator("#memories")).to_contain_text("Research protocol")
        page.locator("#memories").get_by_role("button",name="Edit").click()
        create("Personal fact","Revised protocol")
        expect(page.locator("#memories")).to_contain_text("Revised protocol")
        page.screenshot(path="elliot-vault-mobile.png")
        page.reload()
        nav("memory")
        expect(page.locator("#memories")).to_contain_text("Revised protocol")
        page.on("dialog",lambda d:d.accept())
        page.locator("#memories").get_by_role("button",name="Forget").click()
        expect(page.locator("#memories")).not_to_contain_text("Revised protocol")
        nav("connect")
        mcp=page.locator("#integrations article").filter(has_text="Elliot MCP")
        mcp.get_by_role("button",name="Test connection").click()
        expect(mcp).to_contain_text("real tools listed",timeout=20000)
        page.screenshot(path="elliot-connections-mobile.png")
        nav("work")
        expect(page.locator("#new-mission")).to_be_visible()
        assert page.locator(".workspace-disclosure").get_attribute("open") is None
        page.screenshot(path="elliot-work-mobile.png")
        assert not errors,errors
        print("WORKSPACE_ACCEPTANCE: local agents, room-scoped memory, edit/delete/reload, MCP probe, compact work")
        browser.close()
finally:
    proc.terminate()
    proc.wait(timeout=10)
