"""Evidence-first UX integration, using an actual HTTP fixture, not an AI model.

Run on a clean local test machine with ports 8765 and 11434 free. No external
network is accessed by the application during this test.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
from playwright.sync_api import sync_playwright


class Handler(BaseHTTPRequestHandler):
    get_calls = []
    chat_calls = []

    def reply(self, value):
        raw = json.dumps(value).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        Handler.get_calls.append(self.path)
        if self.path == '/api/tags':
            self.reply({'models': [{'name': 'qwen-ux-fixture'}, {'name': 'qwen:cloud'}]})
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != '/api/chat':
            self.send_error(404)
            return
        payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        Handler.chat_calls.append(payload)
        self.reply({'message': {'content': 'Fixture answer [1], invalid [999].'}, 'done': True})

    def log_message(self, *_):
        pass


def smoke(fixture):
    base = 'http://127.0.0.1:8765'
    with sync_playwright() as p:
        opts = {'executable_path':os.environ['CHROMIUM_EXECUTABLE']} if os.environ.get('CHROMIUM_EXECUTABLE') else {}
        browser = p.chromium.launch(**opts)
        context = browser.new_context(viewport={'width':1440,'height':900})
        context.grant_permissions(['clipboard-read','clipboard-write'], origin=base)
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(base)
        # One click produces actual indexed text evidence, second click opens it.
        began = time.monotonic()
        page.get_by_role('button', name='Try sample project').click()
        first = page.locator('.evidence-path').first
        first.wait_for()
        elapsed = time.monotonic() - began
        assert page.get_by_role('textbox', name='Search indexed code').input_value() == 'TaskStore.add'
        assert not Handler.get_calls and not Handler.chat_calls
        assert page.get_by_text('Text search', exact=True).count() == 1
        first.click()
        page.locator('.source-content .highlight').first.wait_for()
        assert 'TaskStore' in page.locator('.source-content').inner_text()
        expected = '\n'.join(page.locator('.source-content .highlight code').all_text_contents())
        page.get_by_role('button', name='Copy range').click()
        page.get_by_text('Copied', exact=True).wait_for()
        assert page.evaluate('navigator.clipboard.readText()') == expected
        if os.environ.get('REPOLENS_UX_SCREENSHOT'):
            page.screenshot(path=os.environ['REPOLENS_UX_SCREENSHOT'])
        page.get_by_role('button', name='Close source').click()
        with page.expect_download() as downloaded:
            page.get_by_role('button',name='Export references',exact=True).click()
        evidence=Path(downloaded.value.path()).read_text(encoding='utf-8')
        assert 'store.py:13' in evidence and 'def add' not in evidence and 'TaskStore.add' not in evidence
        assert downloaded.value.suggested_filename=='repolens-evidence.md'
        page.get_by_role('button',name='Overview',exact=True).click()
        with page.expect_download() as downloaded:
            page.get_by_role('button',name='Export review report',exact=True).click()
        review=Path(downloaded.value.path()).read_text(encoding='utf-8')
        assert 'service.py:15' in review and 'labels=[]' not in review
        assert downloaded.value.suggested_filename=='repolens-review.md'
        page.get_by_role('button',name='Search',exact=True).click()

        # Find a real declaration with a key command and symbol search.
        page.keyboard.press('Control+k')
        assert page.get_by_role('textbox',name='Filter files').evaluate('(el)=>el===document.activeElement')
        page.get_by_role('textbox',name='Filter files').fill('store.py')
        assert page.locator('.file-list button').count()==1
        page.get_by_role('button',name='Symbols',exact=True).click()
        page.get_by_role('textbox',name='Find Python symbol').fill('TaskStore.add')
        page.get_by_role('button',name='Find symbols').click()
        page.get_by_role('button',name='TaskStore.add',exact=False).click()
        page.locator('.source-content .highlight').first.wait_for()
        assert 'def add' in page.locator('.source-content .highlight').first.inner_text()
        page.get_by_role('button',name='Close source').click()

        # Autodetect is explicitly started; list requests only. Choose a real
        # model ID from that fixture; cloud-marked model ID is never shown.
        page.get_by_role('button',name='Model settings').first.click()
        assert Handler.get_calls == []
        page.get_by_role('button',name='Detect local servers').click()
        page.get_by_role('button',name='qwen-ux-fixture',exact=True).wait_for()
        assert not page.get_by_role('button',name='qwen:cloud',exact=True).count()
        page.get_by_role('button',name='qwen-ux-fixture',exact=True).click()
        assert page.get_by_label('Model ID').input_value()=='qwen-ux-fixture'
        assert Handler.get_calls == ['/api/tags'] and not Handler.chat_calls
        page.get_by_role('button',name='Done').click()
        page.get_by_role('button',name='Use selected in chat',exact=False).click()
        page.locator('.context-preview').wait_for()
        page.get_by_role('button',name='Send',exact=True).click()
        page.get_by_text('Invalid citations',exact=True).wait_for()
        citation=page.get_by_role('button',name='Open citation 1',exact=True)
        citation.click()
        page.locator('.source-content .highlight').first.wait_for()
        assert page.locator('.invalid-inline').last.inner_text()=='999'
        assert not page.get_by_role('button',name='Open citation 999',exact=True).count()
        page.get_by_role('button',name='Close source').click()
        assert len(Handler.chat_calls[-1]['messages'])==2

        # No conversation history by default; opt-in sends earlier turns.
        question=page.get_by_role('textbox',name='Ask about your code')
        question.fill('TaskStore add')
        page.get_by_role('button',name='Send',exact=True).click()
        page.wait_for_function("document.querySelectorAll('.citation-warning').length===2")
        assert len(Handler.chat_calls[-1]['messages'])==2
        page.get_by_role('checkbox',name='Include up to six prior messages').check()
        question.fill('TaskStore complete')
        page.get_by_role('button',name='Send',exact=True).click()
        page.wait_for_function("document.querySelectorAll('.citation-warning').length===3")
        assert len(Handler.chat_calls[-1]['messages'])>2

        # External reindex of a snapshot invalidates previously rendered links.
        projects=page.request.get(base+'/api/projects').json()
        pid=projects[0]['id']
        assert page.request.post(base+f'/api/projects/{pid}/reindex',data={}).ok
        page.get_by_role('button',name='Open citation 1',exact=True).last.click()
        page.get_by_role('alert').get_by_text('Project index changed. Search again.').wait_for()
        page.get_by_role('button',name='Reload snapshot').click()
        page.get_by_role('alert').wait_for(state='detached')

        # Local import and actual collapsible nested directory.
        page.get_by_role('button',name='Import repository',exact=True).last.click()
        page.get_by_label('Absolute folder path').fill('"'+str(fixture)+'"')
        page.get_by_role('button',name='Preview files & exclusions').click()
        page.get_by_role('button',name='Confirm & index').click()
        page.get_by_role('heading',name=fixture.name).wait_for()
        page.locator('.folder-link').get_by_text('pkg',exact=True).wait_for()
        assert not page.locator('.file-list button').get_by_text('nested.py',exact=True).count()
        folder=page.locator('.folder-link').filter(has_text='pkg')
        folder.click()
        page.locator('.file-list button').get_by_text('nested.py',exact=True).click()
        page.locator('.source-head').get_by_text('pkg/nested.py',exact=True).wait_for()
        assert page.locator('.source-content>div').count() <= 350
        page.get_by_role('spinbutton',name='Go to line').fill('701')
        page.get_by_role('button',name='Go',exact=True).click()
        page.locator('.source-content code').get_by_text('def nested():',exact=True).wait_for()
        assert page.locator('.source-content>div').count() <= 350
        page.get_by_role('button',name='Previous lines').click()
        assert page.locator('.source-content>div').count() <= 350
        page.get_by_role('button',name='Close source').click()

        # Language switch, persistence, settings, and narrow-screen source view.
        page.get_by_role('button',name='Русский',exact=True).click()
        assert page.locator('html').get_attribute('lang')=='ru'
        page.get_by_role('button',name='Настройки моделей').first.click()
        page.get_by_role('button',name='Найти локальные серверы').wait_for()
        page.get_by_role('button',name='Готово',exact=True).click()
        page.reload()
        page.get_by_role('button',name='Поиск',exact=True).wait_for()
        assert page.locator('html').get_attribute('lang')=='ru'
        page.get_by_role('button',name='English',exact=True).click()
        page.set_viewport_size({'width':390,'height':844})
        page.get_by_role('button',name='Menu').click()
        page.get_by_role('textbox',name='Filter files').fill('nested.py')
        page.locator('.file-list button').filter(has_text='nested.py').click()
        page.locator('.source-head').get_by_text('pkg/nested.py').wait_for()
        assert page.get_by_role('button',name='Close source').is_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        if os.environ.get('REPOLENS_UX_MOBILE_SCREENSHOT'):
            page.screenshot(path=os.environ['REPOLENS_UX_MOBILE_SCREENSHOT'])
        assert not errors, errors
        print(f'v0.2.1 UX passed: demo evidence in one click ({elapsed:.2f}s on this machine), source range/copy, keyboard/symbols, local discovery, inline citations, optional history, stale snapshot, nested tree, RU/EN, mobile.')
        browser.close()


def main():
    root=Path(__file__).resolve().parents[1]
    model=ThreadingHTTPServer(('127.0.0.1',11434),Handler)
    threading.Thread(target=model.serve_forever,daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp); fixture=path/'NestedRepo'; fixture.mkdir()
            (fixture/'pkg').mkdir()
            (fixture/'pkg'/'nested.py').write_text('# filler\n'*700+'def nested():\n    return 42\n')
            env={**os.environ,'REPOLENS_DB':str(path/'index.sqlite3')}
            with httpx.Client(timeout=1,trust_env=False) as client:
                try: client.get('http://127.0.0.1:8765/api/health')
                except httpx.ConnectError: pass
                else: raise RuntimeError('Stop an existing RepoLens instance before running UI tests.')
                app=subprocess.Popen([sys.executable,'-m','repolens'],cwd=root,env=env)
                try:
                    for _ in range(60):
                        try:
                            if client.get('http://127.0.0.1:8765/api/health').is_success: break
                        except httpx.HTTPError: pass
                        time.sleep(.25)
                    else: raise RuntimeError('Test server did not start.')
                    smoke(fixture)
                finally:
                    app.terminate(); app.wait(timeout=10)
    finally:
        model.shutdown(); model.server_close()

if __name__=='__main__':
    main()
