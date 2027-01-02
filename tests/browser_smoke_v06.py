"""Actual Atlas UI workflow: import, graph, source evidence, exports and stale revision."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
BASE='http://127.0.0.1:8765'


def run(temp):
    folder=temp/'ArchitectureExample'
    shutil.copytree(ROOT/'examples/architecture_atlas',folder)
    with sync_playwright() as pw:
        opts={'executable_path':os.environ['CHROMIUM_EXECUTABLE']} if os.environ.get('CHROMIUM_EXECUTABLE') else {}
        browser=pw.chromium.launch(**opts)
        page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
        page.set_default_timeout(12000)
        errors=[];requests=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('request',lambda r:requests.append((r.method,r.url)))
        page.goto(BASE)
        page.get_by_role('button',name='Import repository',exact=True).last.click()
        page.get_by_label('Absolute folder path').fill(str(folder))
        page.get_by_role('button',name='Preview files & exclusions').click()
        page.get_by_role('button',name='Confirm & index').click()
        expect(page.get_by_role('heading',name=folder.name)).to_be_visible()
        project=page.request.get(BASE+'/api/projects').json()[0]
        page.get_by_role('button',name='Atlas',exact=True).click()
        expect(page.get_by_role('button',name='Build architecture atlas')).to_be_visible()
        assert not any('/atlas?' in url for _,url in requests)
        with page.expect_response(lambda r:'/atlas?' in r.url) as received:
            page.get_by_role('button',name='Build architecture atlas').click()
        expected=received.value.json()
        assert expected['summary']['cycle_groups']==1
        atlas=page.locator('.atlas-view')
        expect(atlas.locator('.atlas-metrics')).to_contain_text('8 / 8')
        expect(atlas.locator('.atlas-cycle')).to_have_count(1)
        expect(atlas.locator('.atlas-chosen')).to_contain_text('services/tasks.py')
        if os.environ.get('REPOLENS_V06_SCREENSHOT'):
            page.wait_for_timeout(350)
            page.screenshot(path=os.environ['REPOLENS_V06_SCREENSHOT'])
        incoming=atlas.locator('.atlas-links>div').first
        expect(incoming).to_contain_text('app.py')
        incoming.get_by_role('button',name='app.py:2 import · Static link',exact=True).click()
        source=page.get_by_label('Indexed source viewer')
        expect(source.locator('.highlight')).to_contain_text('from services.tasks import list_tasks')
        expect(source).to_contain_text('Lines 2–2')
        page.get_by_role('button',name='Close source').click()

        atlas.get_by_label('Filter architecture files').fill('app.py')
        expect(atlas.locator('.atlas-file')).to_have_count(1)
        atlas.locator('.atlas-file').click()
        atlas.get_by_label('Relationship filter').select_option('candidate')
        expect(atlas.locator('.atlas-relation')).to_have_count(1)
        expect(atlas.locator('.atlas-relation')).to_contain_text('web/client.ts')
        atlas.get_by_role('button',name='web/client.ts:2 route · Candidate',exact=True).click()
        expect(source.locator('.highlight')).to_contain_text('fetch("/api/tasks")')
        if os.environ.get('REPOLENS_V06_WITNESS'):
            page.wait_for_timeout(350)
            page.screenshot(path=os.environ['REPOLENS_V06_WITNESS'])
        page.get_by_role('button',name='Close source').click()
        atlas.get_by_label('Filter architecture files').fill('')
        atlas.get_by_label('Relationship filter').select_option('all')
        atlas.get_by_role('button',name='Jump to import-cycle groups').click()
        expect(atlas.locator('.atlas-cycle')).to_be_in_viewport()
        atlas.locator('.atlas-cycle').get_by_role('button',name='services/audit.py',exact=True).click()
        expect(atlas.locator('.atlas-chosen')).to_contain_text('services/audit.py')

        with page.expect_download() as downloaded:
            atlas.get_by_role('button',name='Export architecture JSON').click()
        raw=Path(downloaded.value.path()).read_text(encoding='utf-8')
        data=json.loads(raw);assert data=={k:v for k,v in expected.items() if k!='markdown'}
        assert str(folder) not in raw and 'return list_tasks()' not in raw
        with page.expect_download() as downloaded:
            atlas.get_by_role('button',name='Export architecture Markdown').click()
        md=Path(downloaded.value.path()).read_text(encoding='utf-8')
        assert 'services/audit.py' in md and 'source excerpts' in md and 'return list_tasks()' not in md

        # Returning to the workspace keeps the exact revision's report in RAM.
        atlas_calls=sum('/atlas?' in url for _,url in requests)
        page.get_by_role('button',name='Overview',exact=True).click()
        page.get_by_role('button',name='Atlas',exact=True).click()
        expect(atlas.locator('.atlas-cycle')).to_have_count(1)
        assert sum('/atlas?' in url for _,url in requests)==atlas_calls
        # The report's selection resets on return, but no additional analysis.
        atlas.locator('.atlas-cycle').get_by_role('button',name='services/audit.py',exact=True).click()

        # The indexed snapshot is not the mutable folder. Reindex changes revision
        # and requires a fresh explicit atlas build.
        (folder/'services/audit.py').write_text('def note(): return 0\n',encoding='utf-8')
        atlas.get_by_role('button',name='Open indexed file').click()
        expect(source.locator('.source-content')).to_contain_text('from services.tasks import task_count')
        page.get_by_role('button',name='Close source').click()
        page.get_by_role('button',name='Reindex',exact=True).click()
        page.get_by_role('button',name='Confirm & reindex').click()
        expect(page.get_by_role('button',name='Build architecture atlas')).to_be_visible()
        assert page.request.get(BASE+'/api/projects').json()[0]['revision']!=project['revision']
        page.get_by_role('button',name='Build architecture atlas').click()
        expect(atlas.get_by_text('No multi-file group detected in the observed resolved import graph; other cycles may exist.')).to_be_visible()

        # Changing to another repository keeps Atlas as the chosen workflow
        # but never reuses a different project's report.
        other=temp/'OtherExample';other.mkdir();(other/'second.py').write_text('x=1\n')
        page.get_by_role('button',name='Import repository',exact=True).last.click()
        page.get_by_label('Absolute folder path').fill(str(other))
        page.get_by_role('button',name='Preview files & exclusions').click()
        page.get_by_role('button',name='Confirm & index').click()
        expect(page.get_by_role('heading',name=other.name)).to_be_visible()
        page.get_by_role('button',name='Atlas',exact=True).click()
        page.get_by_role('button',name='Build architecture atlas').click()
        expect(atlas.locator('.atlas-chosen')).to_contain_text('second.py')
        page.locator('.repo').filter(has_text=folder.name).click()
        expect(page.get_by_role('button',name='Build architecture atlas')).to_be_visible()
        expect(atlas.locator('.atlas-chosen')).to_have_count(0)
        page.get_by_role('button',name='Build architecture atlas').click()
        expect(atlas.get_by_text('No multi-file group detected in the observed resolved import graph; other cycles may exist.')).to_be_visible()

        page.get_by_role('button',name='Русский',exact=True).click()
        expect(atlas.get_by_role('heading',name='Атлас архитектуры')).to_be_visible()
        page.get_by_role('button',name='Светлая тема').click()
        page.set_viewport_size({'width':390,'height':844})
        expect(atlas.get_by_role('heading',name='Атлас архитектуры')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        assert page.locator('.workspace-tabs').evaluate('(el)=>el.scrollWidth <= el.clientWidth + 2')
        if os.environ.get('REPOLENS_V06_MOBILE'):
            page.wait_for_timeout(350)
            page.screenshot(path=os.environ['REPOLENS_V06_MOBILE'])
        assert not errors,errors
        assert all(url.startswith(BASE) or url.startswith('blob:') for _,url in requests),requests
        assert not any(method=='POST' and ('/models' in url or '/chat' in url or '/embeddings' in url) for method,url in requests)
        browser.close()
        print('v0.6 Atlas browser passed: real import, 8/8 parsed files, 9 pair links, cycle, source witness, fetch candidate, JSON/Markdown exports, immutable snapshot/reindex, RU/light/mobile, no model calls.')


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
