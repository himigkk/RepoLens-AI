"""Opt-in real network browser check; does not execute public repositories.

Run on Linux/macOS/Windows after a production UI build and Playwright install.
It downloads the public pinned release snapshots and a historical public PR.
It is intentionally not part of offline CI.
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright,expect


def smoke():
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp:
        env={**os.environ,'REPOLENS_DB':str(Path(temp)/'index.sqlite3')}
        with httpx.Client(timeout=1,trust_env=False) as c:
            try:c.get('http://127.0.0.1:8765/api/health')
            except httpx.ConnectError:pass
            else:raise RuntimeError('Stop an existing RepoLens instance first.')
            app=subprocess.Popen([sys.executable,'-m','repolens'],cwd=root,env=env)
            try:
                for _ in range(60):
                    try:
                        if c.get('http://127.0.0.1:8765/api/health').is_success:break
                    except httpx.HTTPError:pass
                    time.sleep(.25)
                else:raise RuntimeError('Server startup failed.')
                with sync_playwright() as pw:
                    opts={'executable_path':os.environ['CHROMIUM_EXECUTABLE']} if os.environ.get('CHROMIUM_EXECUTABLE') else {}
                    browser=pw.chromium.launch(**opts)
                    page=browser.new_page(viewport={'width':1440,'height':920})
                    page.goto('http://127.0.0.1:8765')
                    page.get_by_role('button',name='Change Guard',exact=True).last.click()
                    page.get_by_role('button',name='GitHub commits',exact=False).click()
                    page.get_by_label('Public repository URL').fill('https://github.com/himigkk/RepoLens-AI')
                    page.get_by_label('Before commit SHA (40 hex characters)').fill('be79babf9067d74d034b140b1cab7ddf4c8e91dd')
                    page.get_by_label('After commit SHA (40 hex characters)').fill('f735b21c7eb9ac8381a8d54b90ffb7c9735fa8d5')
                    page.get_by_role('checkbox',name='Include public GitHub check results for the head commit').check()
                    begin=time.monotonic()
                    page.get_by_role('button',name='Analyze change').click()
                    expect(page.get_by_text('COMPARISON COMPLETE',exact=True)).to_be_visible(timeout=90000)
                    expect(page.locator('.cg-metrics').first).to_contain_text('36')
                    page.get_by_role('button',name='Test plan',exact=True).click()
                    expect(page.get_by_text('reported by GitHub',exact=True)).to_be_visible()
                    expect(page.locator('.cg-ci-row').first).to_contain_text('success')
                    print('Public release comparison browser success in',round(time.monotonic()-begin,2),'seconds')
                    page.get_by_role('button',name='Choose comparison').click()
                    page.get_by_role('button',name='Public GitHub PR',exact=False).click()
                    page.get_by_label('Public pull request URL').fill('https://github.com/pallets/itsdangerous/pull/406')
                    page.get_by_role('checkbox',name='Include public GitHub check results for the head commit').uncheck()
                    begin=time.monotonic()
                    page.get_by_role('button',name='Analyze change').click()
                    expect(page.get_by_text('COMPARISON COMPLETE',exact=True)).to_be_visible(timeout=90000)
                    expect(page.get_by_role('heading',name='Unknown dynamic impact')).to_be_visible()
                    expect(page.locator('.cg-dynamic')).to_contain_text('src/itsdangerous/__init__.py:24')
                    print('Historical PR browser success in',round(time.monotonic()-begin,2),'seconds')
                    browser.close()
            finally:app.terminate();app.wait(timeout=10)


if __name__=='__main__':smoke()
