"""Optional UI integration check; starts a temporary app and a mock loopback model.
Install playwright and its Chromium browser, build frontend, then run:
    python tests/browser_smoke.py
Set CHROMIUM_EXECUTABLE for an existing compatible Chromium.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply({'models':[{'name':'qwen-smoke'}]})
    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert payload['model']=='qwen-smoke'
        assert 'TaskStore' in payload['messages'][1]['content']
        self.reply({'message':{'content':'TaskStore stores tasks. [1]'}})
    def reply(self,obj):
        b=json.dumps(obj).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(b)))
        self.end_headers();self.wfile.write(b)

def smoke(port):
    with sync_playwright() as p:
        opts={}
        if os.environ.get('CHROMIUM_EXECUTABLE'): opts['executable_path']=os.environ['CHROMIUM_EXECUTABLE']
        browser=p.chromium.launch(**opts)
        page=browser.new_page(viewport={'width':1440,'height':900})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://127.0.0.1:8765')
        page.get_by_role('button',name='Try sample project').click()
        page.get_by_role('heading',name='Demo · TaskFlow').wait_for()
        page.get_by_role('button',name='Overview').click()
        page.get_by_text('Mutable default argument can retain state').click()
        page.get_by_text('indexed snapshot').wait_for()
        page.get_by_role('button',name='Close source').click()
        page.get_by_role('button',name='Chat',exact=True).click()
        page.get_by_role('button',name='Model settings').first.click()
        page.get_by_label('Server URL').fill(f'http://127.0.0.1:{port}')
        page.get_by_role('button',name='Test connection & list models').click()
        page.get_by_text('Connected · 1 model(s)').wait_for()
        page.get_by_label('Model ID').fill('qwen-smoke')
        page.get_by_role('button',name='Done').click()
        page.get_by_role('textbox',name='Ask about your code').fill('How does TaskStore store tasks?')
        page.get_by_role('button',name='Send',exact=True).click()
        page.get_by_text('TaskStore stores tasks. [1]',exact=True).wait_for()
        page.locator('.sources button').first.click()
        page.get_by_text('indexed snapshot').wait_for()
        page.get_by_role('button',name='Light theme').click()
        assert page.locator('html').get_attribute('data-theme')=='light'
        page.get_by_role('button',name='Close source').click()
        page.get_by_role('button',name='Documentation',exact=True).click()
        page.get_by_role('textbox',name='Ask about your code').fill('Document TaskStore')
        page.get_by_role('button',name='Send',exact=True).click()
        page.get_by_role('button',name='Export Markdown').wait_for()
        with page.expect_download() as download:
            page.get_by_role('button',name='Export Markdown').click()
        assert download.value.suggested_filename=='repolens-documentation.md'
        page.get_by_role('button',name='Remove index').click()
        page.get_by_role('button',name='Remove',exact=True).click()
        page.get_by_role('heading',name='See your code in a new light.').wait_for()
        assert not errors,errors
        print('Browser smoke test passed')
        browser.close()

def main():
    root=Path(__file__).resolve().parents[1]
    model=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=model.serve_forever,daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as temp:
            config={**os.environ,'REPOLENS_DB':str(Path(temp)/'index.sqlite3')}
            with httpx.Client(timeout=1,trust_env=False) as client:
                try: client.get('http://127.0.0.1:8765/api/health')
                except httpx.ConnectError: pass
                else: raise RuntimeError('Stop an existing RepoLens server before running the browser test.')
                app=subprocess.Popen([sys.executable,'-m','repolens'],cwd=root,env=config)
                try:
                    for _ in range(60):
                        try:
                            if client.get('http://127.0.0.1:8765/api/health').is_success: break
                        except httpx.HTTPError: pass
                        time.sleep(.25)
                    else: raise RuntimeError('Test server did not start.')
                    smoke(model.server_port)
                finally:
                    app.terminate();app.wait(timeout=10)
    finally:
        model.shutdown();model.server_close()

if __name__=='__main__': main()
