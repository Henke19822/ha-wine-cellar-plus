#!/usr/bin/env python3
"""Browser smoke test for the Plus flow, using a local catalogue."""
import os
import json
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = pathlib.Path(__file__).parent

with tempfile.TemporaryDirectory() as td:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    env = dict(os.environ, DB_TYPE="sqlite", SQLITE_PATH=td+"/test.db", PORT=str(port),
               WINE_CELLAR_PLUS="1", AUTO_IMAGES="0", AUTO_PRICES="0", OPENAI_LOOKUP_KEY="")
    # Stub only the online provider. The real HTTP server, background worker,
    # registry, review import and UI run without API keys or charges.
    env["PYTHONPATH"] = str(HERE/"wine_cellar/app")
    stub = """
import server as s
import time
def web_search(q,year,size,assessment=False):
    assert assessment
    time.sleep(0.7)
    return [s.plus_lookup.normalize({
        "producer":"Test Estate","name":"Reserve","vintage":year,"volume":size,"color":"Red",
        "sourceUrl":"https://example.com/reserve","drinkWindow":{
            "from":2024,"until":2032,"sourceUrl":"https://example.com/reserve",
            "vintage":year,"windowText":"2024–2032"},
        "criticScores":[{"source":"Example Critic","score":92,"scale":100,"scoreText":"92/100",
                         "vintage":year,"url":"https://example.com/reserve"}]
    },"web",{"https://example.com/reserve"})]
s.plus_lookup.web_available = lambda: True
s.plus_lookup.web_search = web_search
s.main()
"""
    proc = subprocess.Popen([sys.executable, "-c", stub], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for i in range(100):
            try:
                urllib.request.urlopen(url+"api/config",timeout=1).close()
                break
            except OSError:
                time.sleep(.1)
        if "--http-only" in sys.argv:
            def request(path, data=None, method=None):
                req=urllib.request.Request(url+path, data=json.dumps(data).encode() if data is not None else None,
                                            headers={"Content-Type":"application/json"},method=method)
                with urllib.request.urlopen(req,timeout=10) as res:
                    return json.load(res)
            body={"producer":"Test Estate","wine":"Reserve","vintage":2020,"size":"750 ml","color":"Red",
                  "quantity":2,"autoAssessment":True,"autoEstimate":True}
            wine=request("api/wines",body)
            assert wine["quantity"]==2 and wine["criticScore"] is None
            token=wine["assessmentJob"]
            path=f"api/wines/{wine['id']}/assessment/status?token={token}"
            for _ in range(100):
                job=request(path)
                if job["state"]!="pending":break
                time.sleep(.1)
            assert job["state"]=="done",job
            found=job["wine"]
            assert found["criticScore"]["score"]==92 and found["end"]==2032 and found["quantity"]==2
            assert found["windowSource"]=="https://example.com/reserve" and not found["windowEstimate"]
            assert request(f"api/wines/{wine['id']}/reviews")["reviews"][0]["score"]==92
            out=request(f"api/wines/{wine['id']}/adjust",{"delta":1,"kind":"add"})
            assert out["quantity"]==3 and "assessmentJob" not in out
            assert request("api/wines",dict(body,autoAssessment=False))["criticScore"] is None
            print("Plus automatic assessment HTTP integration test passed")
            sys.exit(0)
        from playwright.sync_api import sync_playwright, expect
        with sync_playwright() as pw:
            executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
            browser = pw.chromium.launch(**({"executable_path": executable, "args":["--no-sandbox"]} if executable else {}))
            page = browser.new_page(locale="en-US", viewport={"width":390,"height":844})
            errors=[]
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(url)
            cat = {"authorized":True,"products":[{"producer":"Test Estate","name":"Reserve","vintage":y,"volume":750,"varietal":"Syrah","color":"Red"} for y in (2019,2020)]}
            assert page.request.post(url+"api/plus/catalog",data=cat).ok
            page.wait_for_selector("#addBtn")
            page.click("#addBtn")
            page.get_by_role("searchbox",name="Find wine").fill("Test Estate Reserve")
            page.get_by_role("button",name="Find wine",exact=True).click()
            expect(page.get_by_role("button",name="Use this wine")).to_have_count(2)
            card=page.locator("dialog[open] .card").filter(has_text="2020").filter(has=page.get_by_role("button",name="Use this wine")).last
            card.get_by_role("button",name="Use this wine").click()
            expect(page.locator("#f_vintage")).to_have_value("2020")
            expect(page.locator("#f_size")).to_have_value("750")
            assert page.evaluate("!!(document.querySelector('#f_place').compareDocumentPosition(document.querySelector('#f_price')) & Node.DOCUMENT_POSITION_FOLLOWING)")
            page.locator("#f_place").select_option(label="Displayhylla")
            expect(page.locator("#f_assess_after_add")).to_be_checked()
            page.locator("#f_image_after_add").uncheck()
            page.get_by_role("button",name="Add to cellar",exact=True).click()
            page.wait_for_selector("dialog[open]",state="hidden")
            wines=page.request.get(url+"api/wines").json()["wines"]
            assert len(wines)==1 and wines[0]["vintage"]==2020 and wines[0]["size"]=="750 ml"
            assert wines[0]["img"] is None
            # The registration dialog closed without a second confirmation.
            # The card updates itself after the asynchronous job.
            expect(page.get_by_text("92/100",exact=False).first).to_be_visible(timeout=15000)
            wines=page.request.get(url+"api/wines").json()["wines"]
            assert wines[0]["criticScore"]["score"]==92
            assert wines[0]["begin"]==2024 and wines[0]["end"]==2032
            assert wines[0]["windowEstimate"] is None
            assert wines[0]["windowSource"]=="https://example.com/reserve"
            page.click("#dkStats")
            expect(page.locator("#stats")).to_contain_text("By colour")
            expect(page.locator("#stats")).to_contain_text("By grape")
            page.locator("#stats").get_by_role("button", name="Close", exact=True).click()
            page.click("#dkDrink")
            page.get_by_role("button", name="Open a bottle of 2020 Test Estate · Reserve").click()
            page.get_by_role("button",name="Log it",exact=True).click()
            page.wait_for_selector("dialog[open]",state="hidden")
            wines=page.request.get(url+"api/wines").json()["wines"]
            assert wines[0]["quantity"]==0 and not wines[0]["stock"]
            assert not errors, errors
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
print("Plus browser smoke test passed")
