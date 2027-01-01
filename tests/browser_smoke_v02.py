"""Optional end-to-end UI test with a mock Ollama chat and embedding server.
Run after building the frontend: python tests/browser_smoke_v02.py
This is protocol/UI verification, not real model inference or answer accuracy.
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
    embed_calls=0
    chat_calls=[]
    def do_GET(self):
        self.reply({'models':[{'name':'qwen-smoke'},{'name':'embed-smoke'}]})
    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path=='/api/embed':
            Handler.embed_calls+=1
            vectors=[]
            for text in payload['input']:
                v=[1.0,0.2,0.1] if 'Task' in text or 'task' in text else [0.1,1.0,0.2]
                vectors.append(v)
            self.reply({'embeddings':vectors})
        elif self.path=='/api/chat':
            Handler.chat_calls.append(payload)
            self.reply({'message':{'content':'Mock answer [1]. Unsupported citation [999].'},'done':True})
        else:
            self.send_error(404)
    def reply(self,obj):
        b=json.dumps(obj).encode()
        self.send_response(200);self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    def log_message(self,*args): pass

def smoke(port,fixture):
    with sync_playwright() as p:
        opts={}
        if os.environ.get('CHROMIUM_EXECUTABLE'):opts['executable_path']=os.environ['CHROMIUM_EXECUTABLE']
        browser=p.chromium.launch(**opts)
        page=browser.new_page(viewport={'width':1440,'height':900})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://127.0.0.1:8765')
        page.get_by_role('button',name='Import repository',exact=True).last.click()
        page.get_by_label('Absolute folder path').fill(str(fixture))
        page.get_by_role('button',name='Preview files & exclusions').click()
        page.locator('.preview-files summary').wait_for()
        assert 'synthetic-not-a-real-credential' not in page.locator('body').inner_text()
        assert page.get_by_text('private_config.json',exact=True).count()>0
        assert Handler.embed_calls==0 and not Handler.chat_calls
        page.get_by_role('button',name='Confirm & index').click()
        page.get_by_role('heading',name=fixture.name).wait_for()
        page.get_by_role('button',name='Search',exact=True).click()
        page.get_by_role('textbox',name='Search indexed code').fill('TaskStore')
        page.get_by_role('button',name='Search code',exact=True).click()
        page.get_by_text('Inspect the source before sharing context').wait_for()
        assert Handler.embed_calls==0
        page.locator('.evidence-path').first.click()
        page.get_by_text('indexed snapshot',exact=False).wait_for()
        page.get_by_role('button',name='Close source').click()
        page.get_by_role('button',name='Set up semantic search').click()
        page.get_by_label('Embedding endpoint').fill(f'http://127.0.0.1:{port}')
        page.get_by_label('Embedding model name').fill('embed-smoke')
        assert Handler.embed_calls==0
        page.get_by_role('button',name='Build semantic index',exact=True).click()
        page.get_by_role('button',name='Build semantic index again',exact=True).wait_for(timeout=30000)
        assert Handler.embed_calls>0
        page.get_by_role('button',name='Done',exact=True).click()
        page.get_by_role('textbox',name='Search indexed code').fill('Где хранятся задачи?')
        page.get_by_role('button',name='Search code',exact=True).click()
        page.get_by_text('Semantic search',exact=True).wait_for()
        page.get_by_role('button',name='Use selected in chat',exact=False).click()
        page.get_by_role('textbox',name='Ask about your code').wait_for()
        page.locator('.context-preview summary strong').wait_for()
        page.get_by_role('button',name='Clear',exact=True).last.click()
        page.get_by_role('checkbox',name='Include',exact=False).first.check()
        page.get_by_role('button',name='Model settings',exact=True).first.click()
        page.get_by_label('Server URL').fill(f'http://127.0.0.1:{port}')
        page.get_by_label('Model ID').fill('qwen-smoke')
        page.get_by_role('button',name='Done',exact=True).click()
        page.get_by_role('button',name='Send',exact=True).click()
        page.get_by_text('Mock answer [1]. Unsupported citation [999].',exact=True).wait_for()
        page.get_by_text('Invalid citations',exact=True).wait_for()
        assert Handler.chat_calls
        sent=json.dumps(Handler.chat_calls[-1],ensure_ascii=False)
        assert 'synthetic-not-a-real-credential' not in sent
        if os.environ.get('REPOLENS_SCREENSHOT'):
            page.screenshot(path=os.environ['REPOLENS_SCREENSHOT'])
        page.get_by_role('button',name='Light theme').click()
        assert page.locator('html').get_attribute('data-theme')=='light'
        assert not errors,errors
        print('v0.2 UI integration passed: preflight, text search without inference, explicit semantic indexing, Russian query, selected context, streamed reply, invalid citation, theme')
        browser.close()

def main():
    root=Path(__file__).resolve().parents[1]
    model=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=model.serve_forever,daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp);fixture=path/'BrowserTestRepo';fixture.mkdir()
            (fixture/'.gitignore').write_text('private_config.json\n')
            (fixture/'private_config.json').write_text('{"api_key":"synthetic-not-a-real-credential"}')
            (fixture/'store.py').write_text('class TaskStore:\n    def add(self, task):\n        self.tasks.append(task)\n')
            (fixture/'service.py').write_text('def create_task(store, task):\n    return store.add(task)\n')
            env={**os.environ,'REPOLENS_DB':str(path/'index.sqlite3')}
            with httpx.Client(timeout=1,trust_env=False) as client:
                try:client.get('http://127.0.0.1:8765/api/health')
                except httpx.ConnectError:pass
                else:raise RuntimeError('Stop an existing RepoLens server before running UI tests.')
                app=subprocess.Popen([sys.executable,'-m','repolens'],cwd=root,env=env)
                try:
                    for _ in range(60):
                        try:
                            if client.get('http://127.0.0.1:8765/api/health').is_success:break
                        except httpx.HTTPError:pass
                        time.sleep(.25)
                    else:raise RuntimeError('Test server did not start.')
                    smoke(model.server_port,fixture)
                finally:
                    app.terminate();app.wait(timeout=10)
    finally:
        model.shutdown();model.server_close()
if __name__=='__main__':main()
