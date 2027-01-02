"""Actual Review Gate UI, count-only export, profiles and syntax locations."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
BASE='http://127.0.0.1:8765'


def run(temp: Path):
    before=temp/'before';after=temp/'after';before.mkdir();after.mkdir()
    (before/'README.md').write_text('old')
    (after/'README.md').write_text('new')
    for folder in (before,after):
        (folder/'private_marker.py').write_text('def f(): pass\n')
    with sync_playwright() as pw:
        opts={'executable_path':os.environ['CHROMIUM_EXECUTABLE']} if os.environ.get('CHROMIUM_EXECUTABLE') else {}
        browser=pw.chromium.launch(**opts)
        page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.set_default_timeout(12000)
        errors=[];paths=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.on('request',lambda r: paths.append(r.url))
        page.goto(BASE)
        page.get_by_role('button',name='Change Guard',exact=True).last.click()
        with page.expect_response(lambda r:r.url.endswith('/api/change-guard') and r.request.method=='POST') as response:
            page.get_by_role('button',name='Analyze demo',exact=True).click()
        expected=response.value.json()['review_gate']['standard']
        page.get_by_role('button',name='Review Gate',exact=True).click()
        gate=page.locator('.cg-review-gate')
        expect(gate.get_by_role('status')).to_contain_text('Review needed')
        expect(gate.locator('.cg-gate-rule')).to_have_count(8)
        expect(gate.locator('.cg-gate-rule').filter(has_text='Supported Python call-binding candidates')).to_contain_text('Review needed')
        if os.environ.get('REPOLENS_V05_SCREENSHOT'):
            gate.evaluate("element => element.scrollIntoView({block:'start',behavior:'instant'})")
            page.wait_for_timeout(350)
            page.screenshot(path=os.environ['REPOLENS_V05_SCREENSHOT'])
        with page.expect_download() as downloaded:
            gate.get_by_role('button',name='Export count-only JSON').click()
        data=Path(downloaded.value.path()).read_text(encoding='utf-8')
        assert json.loads(data)==expected
        assert 'service.py' not in data and 'store.py' not in data and 'fingerprint' not in data
        gate.get_by_role('button',name='Impact map').click()
        expect(page.get_by_role('complementary',name='Source evidence')).to_contain_text('service.py:4')
        # A docs-only change raises an advisory in standard mode and triggers strict.
        page.get_by_role('button',name='Choose comparison').click()
        page.get_by_role('button',name='Two local folders',exact=False).click()
        page.get_by_label('Before folder (absolute path)').fill(str(before))
        page.get_by_label('After folder (absolute path)').fill(str(after))
        page.get_by_role('button',name='Analyze change').click()
        page.get_by_role('button',name='Review Gate',exact=True).click()
        expect(gate.get_by_role('status')).to_contain_text('No policy threshold exceeded')
        expect(gate.locator('.cg-gate-rule').filter(has_text='Changed files with unknown impact')).to_contain_text('Advisory signal')
        gate.get_by_role('button',name='Strict policy').click()
        expect(gate.get_by_role('status')).to_contain_text('Review needed')
        expect(gate.locator('.cg-gate-command')).to_contain_text('--profile strict')
        # New parser error exposes a local reference but never includes it in export.
        (after/'private_marker.py').write_text('def f(\n')
        page.get_by_role('button',name='Choose comparison').click()
        page.get_by_role('button',name='Analyze change').click()
        page.get_by_role('button',name='Review Gate',exact=True).click()
        expect(gate.locator('.cg-gate-syntax')).to_contain_text('private_marker.py:1')
        with page.expect_download() as downloaded:
            gate.get_by_role('button',name='Export count-only JSON').click()
        assert 'private_marker.py' not in Path(downloaded.value.path()).read_text(encoding='utf-8')
        page.get_by_role('button',name='Русский',exact=True).click()
        expect(gate.get_by_role('heading',name='Контроль изменений')).to_be_visible()
        expect(gate.get_by_role('status')).to_contain_text('Нужна проверка')
        page.get_by_role('button',name='Светлая тема').click()
        page.set_viewport_size({'width':390,'height':844})
        expect(gate.get_by_role('button',name='Строгая')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        if os.environ.get('REPOLENS_V05_MOBILE'):
            gate.evaluate("element => element.scrollIntoView({block:'start',behavior:'instant'})")
            page.wait_for_timeout(350)
            page.screenshot(path=os.environ['REPOLENS_V05_MOBILE'])
        assert not errors,errors
        assert all(url.startswith(BASE) or url.startswith('blob:') for url in paths),paths
        assert not any('/api/models' in url or '/chat' in url or '/embeddings' in url for url in paths)
        assert page.request.get(BASE+'/api/projects').json()==[]
        browser.close()
        print('v0.5 Review Gate browser passed: real demo and folders, strict policy, source witness, count-only export, syntax location, Russian/light/mobile, no models or indexed projects.')


def main():
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)
        env={**os.environ,'REPOLENS_DB':str(path/'index.sqlite3')}
        with httpx.Client(timeout=1,trust_env=False) as client:
            try:client.get(BASE+'/api/health')
            except httpx.ConnectError:pass
            else:raise RuntimeError('Stop an existing RepoLens instance before running UI tests.')
            app=subprocess.Popen([sys.executable,'-m','repolens'],cwd=ROOT,env=env)
            try:
                for _ in range(60):
                    try:
                        if client.get(BASE+'/api/health').is_success:break
                    except httpx.HTTPError:pass
                    time.sleep(.25)
                else:raise RuntimeError('Test server did not start.')
                run(path)
            finally:app.terminate();app.wait(timeout=10)


if __name__=='__main__':main()
