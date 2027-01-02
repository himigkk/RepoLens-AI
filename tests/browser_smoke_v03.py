"""Browser integration for real local Change Guard workflows (no model/network)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright, expect


def smoke(root: Path, folder: Path, after: Path):
    base='http://127.0.0.1:8765'
    with sync_playwright() as pw:
        opts={'executable_path':os.environ['CHROMIUM_EXECUTABLE']} if os.environ.get('CHROMIUM_EXECUTABLE') else {}
        browser=pw.chromium.launch(**opts)
        page=browser.new_page(viewport={'width':1440,'height':920},accept_downloads=True)
        page.set_default_timeout(12000)
        errors=[];paths=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.on('request',lambda r: paths.append(r.url))
        page.goto(base)
        page.get_by_role('button',name='Change Guard',exact=True).last.click()
        page.get_by_role('button',name='Analyze demo',exact=True).click()
        expect(page.get_by_text('Candidate call-binding regressions: 1',exact=True)).to_be_visible()
        expect(page.get_by_role('group',name='Source dependency graph')).to_be_visible()
        expect(page.locator('.cg-svg-node').filter(has_text='add_task')).to_be_visible()
        expect(page.locator('.cg-mismatch')).to_have_count(1)
        if os.environ.get('REPOLENS_V03_SCREENSHOT'):
            page.screenshot(path=os.environ['REPOLENS_V03_SCREENSHOT'])
        page.locator('.cg-mismatch').click()
        evidence=page.get_by_role('complementary',name='Source evidence')
        expect(evidence).to_be_visible()
        expect(evidence.get_by_text('service.py:4',exact=True)).to_be_visible()
        expect(evidence.locator('.cg-line-focus')).to_contain_text('return add_task(title)')
        if os.environ.get('REPOLENS_V03_EVIDENCE_SCREENSHOT'):
            page.screenshot(path=os.environ['REPOLENS_V03_EVIDENCE_SCREENSHOT'])
        page.get_by_role('button',name='Close evidence').click()
        page.get_by_role('button',name='Changes',exact=True).click()
        page.locator('.cg-file-diffs summary').filter(has_text='store.py').click()
        expect(page.locator('.cg-diff-before')).to_contain_text('def add_task(title):')
        expect(page.locator('.cg-diff-after')).to_contain_text('def add_task(title, priority):')
        page.get_by_role('button',name='Affected code',exact=True).click()
        page.get_by_role('textbox',name='Filter paths').fill('client.ts')
        expect(page.locator('.cg-trace-name')).to_contain_text('frontend/client.ts')
        page.get_by_role('button',name='Test plan',exact=True).click()
        expect(page.locator('.cg-trace-name').filter(has_text='test_create_task')).to_be_visible()
        expect(page.locator('.cg-trace-name').filter(has_text='frontend/client.test.ts')).to_be_visible()
        expect(page.locator('.cg-trace').first).to_contain_text('not run')
        # Local JUnit file is parsed in browser only; failure messages never enter report.
        xml=root/'result.xml'
        xml.write_text('<testsuite><testcase classname="demo" name="test_ok"/><testcase name="test_bad"><failure>private-log</failure></testcase><testcase name="test_skipped"><skipped/></testcase></testsuite>')
        page.get_by_label('JUnit XML report (up to 1 MiB)').set_input_files(str(xml))
        expect(page.get_by_text('User-provided, not verified',exact=True)).to_be_visible()
        page.get_by_role('checkbox',name='I ran this report against the after snapshot:',exact=False).check()
        page.get_by_role('button',name='Passport',exact=True).click()
        passport=page.locator('.cg-passport')
        expect(passport).to_contain_text('1 passed, 1 failed, 0 errors, 1 skipped')
        expect(passport).to_contain_text('not independently verified')
        assert 'private-log' not in passport.inner_text() and 'test_bad' not in passport.inner_text()
        assert 'return add_task(title)' not in passport.inner_text()
        with page.expect_download() as downloaded:
            page.get_by_role('button',name='Export passport').click()
        data=Path(downloaded.value.path()).read_text(encoding='utf-8')
        assert 'service.py:4' in data and 'not run by RepoLens' in data and '1 passed, 1 failed' in data
        assert 'private-log' not in data and 'return add_task(title)' not in data
        page.get_by_role('button',name='Test plan',exact=True).click()
        bad=root/'bad.xml';bad.write_text('<!DOCTYPE testsuite [<!ENTITY x "x">]><testsuite><testcase name="&x;"/></testsuite>')
        page.get_by_label('JUnit XML report (up to 1 MiB)').set_input_files(str(bad))
        expect(page.get_by_text('Unsupported or unsafe JUnit XML.',exact=True)).to_be_visible()
        assert not any('/api/models' in url or '/chat' in url or '/embeddings' in url for url in paths)

        # Real local folder comparison, without indexing or creating a project.
        page.get_by_role('button',name='Choose comparison').click()
        page.get_by_role('button',name='Two local folders',exact=False).click()
        page.get_by_label('Before folder (absolute path)').fill(str(folder))
        page.get_by_label('After folder (absolute path)').fill(str(after))
        page.get_by_role('button',name='Analyze change').click()
        expect(page.get_by_text('Candidate call-binding regressions: 1',exact=True)).to_be_visible()
        assert page.request.get(base+'/api/projects').json()==[]

        # Indexed baseline remains intact when its working folder changes.
        page.get_by_role('button',name='Back to workspace').click()
        page.get_by_role('button',name='Import repository',exact=True).last.click()
        page.get_by_label('Absolute folder path').fill(str(folder))
        page.get_by_role('button',name='Preview files & exclusions').click()
        page.get_by_role('button',name='Confirm & index').click()
        expect(page.get_by_role('heading',name=folder.name)).to_be_visible()
        project=page.request.get(base+'/api/projects').json()[0]
        (folder/'store.py').write_text('def add_task(title, priority): return title\n')
        page.get_by_role('button',name='Change Guard',exact=True).click()
        expect(page.get_by_role('button',name='Working folder',exact=False)).to_have_attribute('aria-pressed','true')
        page.get_by_role('button',name='Analyze change').click()
        expect(page.get_by_text('Candidate call-binding regressions: 1',exact=True)).to_be_visible()
        current=page.request.get(base+'/api/projects').json()[0]
        assert current['revision']==project['revision'] and current['id']==project['id']
        # Actual app localization + responsive evidence panel.
        page.get_by_role('button',name='Русский',exact=True).click()
        expect(page.get_by_role('heading',name='Что может сломать это изменение?')).to_be_visible()
        expect(page.get_by_role('button',name='Экспорт паспорта')).to_be_visible()
        page.get_by_role('button',name='Светлая тема').click()
        assert page.locator('html').get_attribute('data-theme')=='light'
        page.set_viewport_size({'width':390,'height':844})
        expect(page.get_by_role('heading',name='Что может сломать это изменение?')).to_be_visible()
        page.locator('.cg-mismatch').first.click()
        expect(page.get_by_role('complementary',name='Исходное доказательство')).to_be_in_viewport()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        if os.environ.get('REPOLENS_V03_MOBILE_SCREENSHOT'):
            page.screenshot(path=os.environ['REPOLENS_V03_MOBILE_SCREENSHOT'])
        assert not errors,errors
        print('v0.3 Change Guard browser passed: real static demo, dependency graph, contract witness, diff, test candidates, local JUnit safety, verified passport, folders, immutable working baseline, Russian/light/mobile.')
        browser.close()


def main():
    project_root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp);folder=path/'ActualBefore';after=path/'ActualAfter';folder.mkdir();after.mkdir()
        (folder/'store.py').write_text('def add_task(title): return title\n')
        (after/'store.py').write_text('def add_task(title,priority): return title\n')
        for d in (folder,after):(d/'service.py').write_text('from store import add_task\ndef create():return add_task("x")\n')
        env={**os.environ,'REPOLENS_DB':str(path/'index.sqlite3')}
        with httpx.Client(timeout=1,trust_env=False) as client:
            try: client.get('http://127.0.0.1:8765/api/health')
            except httpx.ConnectError:pass
            else:raise RuntimeError('Stop an existing RepoLens instance before running UI tests.')
            app=subprocess.Popen([sys.executable,'-m','repolens'],cwd=project_root,env=env)
            try:
                for _ in range(60):
                    try:
                        if client.get('http://127.0.0.1:8765/api/health').is_success:break
                    except httpx.HTTPError:pass
                    time.sleep(.25)
                else:raise RuntimeError('Test server did not start.')
                smoke(path,folder,after)
            finally:app.terminate();app.wait(timeout=10)


if __name__=='__main__':main()
