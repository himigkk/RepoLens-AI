"""Actual Crash Lens UI: raw input isolation, review choices, repair and stale snapshots."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import sync_playwright,expect

BASE='http://127.0.0.1:8765'

def screenshot(page,key):
    if os.environ.get(key):
        page.screenshot(path=os.environ[key])

def choose(page, path, frame=2):
    page.get_by_label(f'Select indexed source for frame {frame}',exact=True).select_option(path)

def count(page,key,value):
    expect(page.get_by_test_id('crash-'+key)).to_have_text(str(value))

def run(page,root,repo):
    errors=[];sent=[];external=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    def request(r):
        if r.url.startswith(BASE+'/api/'):
            sent.append((r.url,r.method,r.post_data or ''))
        elif r.url.startswith(('https://','http://')) and not r.url.startswith(BASE):
            external.append(r.url)
    page.on('request',request)
    page.goto(BASE)
    page.get_by_role('button',name='Crash Lens',exact=True).last.click()
    expect(page.get_by_role('heading',name='From error to source evidence')).to_be_visible()
    # Audit regression: weaker relative suffix and Windows case fallback
    # require a manual selection even with only one available basename.
    page.locator('#cl-log').fill(' File "other/project/service.py", line 4, in f')
    page.get_by_role('button',name='Resolve trace locations').click()
    expect(page.get_by_label('Select indexed source for frame 1')).to_have_value('')
    page.get_by_role('button',name='Analyze selected frames (0)').click()
    count(page,'mapped',0);expect(page.get_by_test_id('crash-contracts')).to_have_text('—')
    expect(page.get_by_test_id('crash-tests')).to_have_text('—')
    page.get_by_role('button',name='New analysis').click()
    page.locator('#cl-log').fill(' File "C:\\PRIVATE_PATH_MARKER\\TASKFLOW\\SERVICE.PY", line 4, in f')
    page.get_by_role('button',name='Resolve trace locations').click()
    expect(page.get_by_label('Select indexed source for frame 1')).to_have_value('')
    expect(page.get_by_text('Windows-style case match: choose the actual indexed path.')).to_be_visible()
    choose(page,'service.py',1)
    page.get_by_role('button',name='Analyze selected frames (1)').click()
    count(page,'contracts',1)
    page.get_by_role('button',name='New analysis').click()
    page.get_by_role('button',name='Load demo trace').click()
    screenshot(page,'REPOLENS_V04_INPUT')
    # Raw custom trace contains a sensitive-looking marker. Only selected
    # screened location leaves the browser after explicit candidate choice.
    page.locator('#cl-log').fill('Traceback (most recent call last):\n  File "<string>", line 1, in <module>\n  File "/example/PRIVATE_PATH_MARKER/service.py", line 4, in create_task\n    return add_task(title)\nTypeError: password=PRIVATE_MESSAGE_MARKER')
    page.get_by_role('button',name='Resolve trace locations').click()
    expect(page.get_by_role('heading',name='Review selected trace locations')).to_be_visible()
    expect(page.get_by_label('Select indexed source for frame 2')).to_have_value('')
    expect(page.get_by_role('button',name='Analyze selected frames (0)')).to_be_visible()
    choose(page,'service.py')
    page.get_by_role('button',name='Analyze selected frames (1)').click()
    count(page,'contracts',1);count(page,'mapped',1);count(page,'tests',2)
    expect(page.get_by_role('heading',name='Related static mismatch candidate')).to_be_visible()
    expect(page.get_by_role('region',name='Source evidence').locator('.cl-code-focus')).to_contain_text('return add_task(title)')
    expect(page.locator('.cl-finding').first).to_contain_text('def add_task(title, priority):')
    expect(page.locator('.cl-test')).to_have_count(2)
    page.locator('.cl-workspace').evaluate('(e)=>e.scrollTo(0,0)')
    screenshot(page,'REPOLENS_V04_RESULT')
    page.locator('.cl-test').first.locator('summary').click()
    expect(page.locator('.cl-test').first.locator('.cl-chain').first).to_be_visible()
    # JUnit imported in browser; raw failure text never enters report.
    xml=root/'result.xml'; xml.write_text('<testsuite><testcase name="ok"/><testcase name="bad"><failure>PRIVATE_JUNIT_MARKER</failure></testcase></testsuite>')
    page.get_by_label('JUnit XML report (up to 1 MiB)').set_input_files(str(xml))
    expect(page.get_by_text('User-provided, not verified',exact=True)).to_be_visible()
    page.get_by_role('checkbox',name='I ran this report against the after snapshot:',exact=False).check()
    page.get_by_role('button',name='Review export').click()
    report=page.get_by_role('textbox',name='Crash Lens export preview')
    value=report.input_value()
    assert 'service.py:4' in value and 'store.py:1' in value and '1 passed, 1 failed' in value and 'not independently verified' in value,value
    for secret in ['PRIVATE_PATH_MARKER','PRIVATE_MESSAGE_MARKER','PRIVATE_JUNIT_MARKER','return add_task(title)','def add_task(title, priority):']:
        assert secret not in value,secret
    with page.expect_download() as downloaded:
        page.get_by_role('button',name='Download report').click()
    assert Path(downloaded.value.path()).read_text(encoding='utf-8')==value
    # User-supplied stack is retained and locations must be reviewed again.
    page.get_by_role('button',name='Compare demo repair').click()
    expect(page.locator('#cl-log')).to_have_value('Traceback (most recent call last):\n  File "<string>", line 1, in <module>\n  File "/example/PRIVATE_PATH_MARKER/service.py", line 4, in create_task\n    return add_task(title)\nTypeError: password=PRIVATE_MESSAGE_MARKER')
    page.get_by_role('button',name='Resolve trace locations').click()
    choose(page,'service.py')
    page.get_by_role('button',name='Analyze selected frames (1)').click()
    count(page,'contracts',0);expect(page.get_by_test_id('crash-delta')).to_have_text('1 → 0')
    expect(page.locator('.cl-code-focus')).to_contain_text('priority="normal"')
    expect(page.get_by_text('The demo trace was captured before the repair. RepoLens has not repeated the failing run.')).to_be_visible()
    expect(page.get_by_text('User-provided, not verified',exact=True)).to_have_count(0)
    screenshot(page,'REPOLENS_V04_REPAIR')
    # Bundled one-click flow uses the explicit known synthetic fixture.
    page.get_by_role('button',name='New analysis').click()
    page.get_by_role('button',name='Analyze crash demo').click()
    count(page,'contracts',1)
    page.get_by_role('button',name='Compare demo repair').click()
    expect(page.get_by_test_id('crash-delta')).to_have_text('1 → 0')
    # Prepare a real indexed baseline (as an ordinary local project).
    r=page.request.post(BASE+'/api/projects',data={'kind':'local','source':str(repo)})
    assert r.ok,r.text()
    project=r.json()
    page.reload()
    expect(page.get_by_role('button',name='TaskFlowLocal',exact=False)).to_be_visible()
    page.get_by_role('button',name='Crash Lens',exact=True).first.click()
    page.get_by_role('button',name='Working folder',exact=True).click()
    # Modify only the owned synthetic fixture, not the application source.
    (repo/'store.py').write_text('def add_task(title, priority):\n    return title\n')
    page.locator('#cl-log').fill('Traceback (most recent call last):\n  File "/some/service.py", line 2, in create\nTypeError: PRIVATE_MESSAGE_MARKER')
    page.get_by_role('button',name='Resolve trace locations').click()
    expect(page.get_by_label('Select indexed source for frame 1')).to_have_value('')
    expect(page.get_by_label('Select indexed source for frame 1').locator('option')).to_have_count(3)
    choose(page,'service.py',1)
    # A change after preview must be refused, not mislabeled.
    (repo/'service.py').write_text('from store import add_task\ndef create():return add_task("x") # changed\n')
    page.get_by_role('button',name='Analyze selected frames (1)').click()
    expect(page.get_by_role('alert')).to_contain_text('snapshot changed')
    page.get_by_role('button',name='Resolve trace locations').click()
    choose(page,'service.py',1)
    page.get_by_role('button',name='Analyze selected frames (1)').click()
    count(page,'contracts',1)
    assert page.request.get(BASE+'/api/projects').json()[0]['revision']==project['revision']
    (repo/'service.py').write_text('from store import add_task\ndef create():return add_task("x",priority="normal")\n')
    page.get_by_role('button',name='Prepare after fix').click()
    page.get_by_role('button',name='Resolve trace locations').click();choose(page,'service.py',1)
    page.get_by_role('button',name='Analyze selected frames (1)').click()
    count(page,'contracts',0);expect(page.get_by_test_id('crash-delta')).to_have_text('1 → 0')
    assert page.request.get(BASE+'/api/projects').json()[0]['revision']==project['revision']
    # RU + light theme + narrow mobile, actual witness scrolls into view.
    page.get_by_role('button',name='Русский',exact=True).click()
    expect(page.get_by_role('heading',name='Связанных несовместимых вызовов стало меньше')).to_be_visible()
    page.get_by_role('button',name='Светлая тема').click()
    page.set_viewport_size({'width':390,'height':844})
    page.locator('.cl-frame-button').first.click()
    expect(page.get_by_role('region',name='Исходное доказательство')).to_be_in_viewport()
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    assert page.locator('.cl-workspace').evaluate('(e)=>e.scrollWidth <= e.clientWidth+1')
    screenshot(page,'REPOLENS_V04_MOBILE')
    # No crash log persisted in localStorage/sessionStorage, no raw trace on network.
    assert 'PRIVATE_MESSAGE_MARKER' not in page.evaluate('JSON.stringify(localStorage)+JSON.stringify(sessionStorage)')
    for url,method,data in sent:
        assert 'PRIVATE_PATH_MARKER' not in data and 'PRIVATE_MESSAGE_MARKER' not in data and 'PRIVATE_JUNIT_MARKER' not in data,url
        if '/crash-lens/analyze' in url:
            payload=json.loads(data)
            assert set(payload)=={'selection','prepared_key','locations','unresolved_count','truncated','snapshot_attested'}
            for loc in payload['locations']:
                assert set(loc)=={'frame_no','path','line','language','match'}
        # The existing workspace may ask for a read-only local embedding job status; no generation/build/model calls.
        assert not any(part in url for part in ('/models','/chat','/embeddings/build')),url
        if '/embeddings' in url: assert method=='GET' and not data,url
    assert not external,external
    assert not errors,errors
    print('Crash Lens browser passed: real static witness, explicit ambiguity choice, local log privacy, JUnit/export, repair comparison, stale working-folder refusal, RU/light/mobile.')

def main():
    project_root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp);repo=root/'TaskFlowLocal';repo.mkdir();(repo/'api').mkdir()
        (repo/'store.py').write_text('def add_task(title):\n    return title\n')
        (repo/'service.py').write_text('from store import add_task\ndef create():return add_task("x")\n')
        (repo/'api'/'service.py').write_text('x=1\ny=2\n')
        env={**os.environ,'REPOLENS_DB':str(root/'index.sqlite3')}
        with httpx.Client(timeout=1,trust_env=False) as c:
            try:c.get(BASE+'/api/health')
            except httpx.ConnectError:pass
            else:raise RuntimeError('Stop an existing RepoLens server before UI tests.')
            app=subprocess.Popen([sys.executable,'-m','repolens'],cwd=project_root,env=env)
            try:
                for _ in range(60):
                    try:
                        if c.get(BASE+'/api/health').is_success:break
                    except httpx.HTTPError:pass
                    time.sleep(.25)
                else:raise RuntimeError('Test server did not start.')
                with sync_playwright() as pw:
                    opts={'executable_path':os.environ['CHROMIUM_EXECUTABLE']} if os.environ.get('CHROMIUM_EXECUTABLE') else {}
                    browser=pw.chromium.launch(**opts)
                    page=browser.new_page(viewport={'width':1440,'height':920},accept_downloads=True)
                    page.set_default_timeout(12000)
                    try:run(page,root,repo)
                    finally:browser.close()
            finally:app.terminate();app.wait(timeout=10)

if __name__=='__main__':main()
