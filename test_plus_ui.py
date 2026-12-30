#!/usr/bin/env python3
"""Browser smoke test for the Plus flow, using a local catalogue."""
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from playwright.sync_api import sync_playwright, expect

HERE = pathlib.Path(__file__).parent

with tempfile.TemporaryDirectory() as td:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    env = dict(os.environ, DB_TYPE="sqlite", SQLITE_PATH=td+"/test.db", PORT=str(port),
               WINE_CELLAR_PLUS="1", AUTO_IMAGES="0", AUTO_PRICES="0", OPENAI_LOOKUP_KEY="")
    proc = subprocess.Popen([sys.executable, str(HERE/"wine_cellar/app/server.py")], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for i in range(100):
            try:
                urllib.request.urlopen(url+"api/config",timeout=1).close()
                break
            except OSError:
                time.sleep(.1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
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
            page.get_by_role("button",name="Add to cellar",exact=True).click()
            page.wait_for_selector("dialog[open]",state="hidden")
            wines=page.request.get(url+"api/wines").json()["wines"]
            assert len(wines)==1 and wines[0]["vintage"]==2020 and wines[0]["size"]=="750 ml"
            assert wines[0]["img"] is None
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
