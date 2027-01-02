"""Opt-in real-crash experiment on fixed, authored synthetic fixtures only.

Not an app feature. No main repository under analysis is executed. Every
executed fixture byte is SHA-256 checked, copied to a fresh temp directory,
then invoked by a fixed developer smoke command. No user-supplied code,
commands, dependencies, hooks or paths can be executed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

import httpx
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
BASE='http://127.0.0.1:8765'
PY_HASH={
    'after/store.py':'b01777f6a3d44ae6ec99a3642d2155e8634b6f250173b35dae93e6920165dfc2',
    'after/service.py':'1377792ed7666d0963457b8138106337017f24cc807f174c50fb34bb66da3b8d',
    'fixed/store.py':'b01777f6a3d44ae6ec99a3642d2155e8634b6f250173b35dae93e6920165dfc2',
    'fixed/service.py':'247035aa4a8f3ae014cd9d0332edab86f29ce400046fbd8d5641b81476613d62',
}
NODE_HASH={
    'after/client.js':'3383adec583b637f67dc9c0a6fd0c0151e51b9aa0786654c0c779accca1353cc',
    'fixed/client.js':'3fccbd8d1b40d190048559fff72e226d2e83c782652a6ed9101338c7912e0484',
}

def checked_copy(source, hashes, dest):
    for rel,expected in hashes.items():
        path=source/rel
        data=path.read_bytes()
        if path.is_symlink() or hashlib.sha256(data).hexdigest()!=expected:
            raise ValueError('The owned demo fixture changed; refuse to execute it.')
        target=dest/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)

def execute_owned_fixtures(temp):
    python=temp/'python';node=temp/'node'
    checked_copy(ROOT/'examples/change_guard',PY_HASH,python)
    checked_copy(ROOT/'examples/crash_lens/node',NODE_HASH,node)
    nodebin=shutil.which('node')
    if not nodebin:raise RuntimeError('Node is required for this developer experiment.')
    py={}
    js={}
    for choice in ('after','fixed'):
        env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME','NODE_OPTIONS','NODE_PATH')}
        py[choice]=subprocess.run([sys.executable,'-I','-B','-c','import sys; sys.path.insert(0,"."); from service import create_task; print(create_task("demo"))'],
            cwd=python/choice,env=env,capture_output=True,text=True,timeout=10)
        js[choice]=subprocess.run([nodebin,'client.js'],cwd=node/choice,env=env,capture_output=True,text=True,timeout=10)
    for name,r in [('python',py),('node',js)]:
        assert r['after'].returncode!=0 and r['fixed'].returncode==0 and 'TypeError' in r['after'].stderr,name
    return py,js

def select_frames(page):
    # The experiment author explicitly selects the expected fixture path
    # after seeing the local inventory. Unrecognized runtime frames stay omitted.
    locations=[]
    for select in page.locator('.cl-frame-preview select').all():
        options=select.locator('option').all()
        choices=[o.get_attribute('value') for o in options if o.get_attribute('value')]
        if len(choices)==1:
            select.select_option(choices[0]);locations.append(choices[0])
    return locations

def analyze(page,trace):
    page.locator('#cl-log').fill(trace)
    started=time.perf_counter()
    page.get_by_role('button',name='Resolve trace locations').click()
    expect(page.get_by_role('heading',name='Review selected trace locations')).to_be_visible()
    select_frames(page)
    with page.expect_response(lambda r:r.url.endswith('/api/crash-lens/analyze') and r.status==200) as response:
        page.get_by_role('button',name='Analyze selected frames',exact=False).click()
    r=response.value.json()
    expect(page.get_by_test_id('crash-mapped')).to_have_text(str(r['summary']['mapped_frames']))
    elapsed=time.perf_counter()-started
    return r,round(elapsed,3)

def public_result(report,seconds):
    return {'summary':report['summary'],'baseline':report['baseline']['fingerprint'] if report['baseline'] else None,
            'current':report['current']['fingerprint'],'locations':[{'path':x['path'],'line':x['line'],'language':x['language']} for x in report['frames']],
            'findings':[{'kind':x['kind'],'path':x['path'],'line':x['line']} for x in report['findings']],
            'contract_assessed':report['contract_assessed'],'proven_cause':report['proven_cause'],'tests_executed_by_analyzer':report['tests_executed'],
            'interactive_seconds':seconds}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-owned-fixtures',action='store_true',help='Explicitly run the hash-verified bundled demo fixtures as a developer test.')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if not args.run_owned_fixtures:
        raise SystemExit('Pass --run-owned-fixtures to explicitly run the reviewed synthetic demo fixtures.')
    with tempfile.TemporaryDirectory() as tmp:
        temp=Path(tmp);py,js=execute_owned_fixtures(temp)
        env={**os.environ,'REPOLENS_DB':str(temp/'test.sqlite3')}
        with httpx.Client(timeout=1,trust_env=False) as c:
            try:c.get(BASE+'/api/health')
            except httpx.ConnectError:pass
            else:raise RuntimeError('Stop an existing RepoLens server before running this experiment.')
            server=subprocess.Popen([sys.executable,'-m','repolens'],cwd=ROOT,env=env)
            try:
                for _ in range(60):
                    try:
                        if c.get(BASE+'/api/health').is_success:break
                    except httpx.HTTPError:pass
                    time.sleep(.25)
                else:raise RuntimeError('Server did not start.')
                with sync_playwright() as pw:
                    opts={'executable_path':os.environ['CHROMIUM_EXECUTABLE']} if os.environ.get('CHROMIUM_EXECUTABLE') else {}
                    browser=pw.chromium.launch(**opts)
                    page=browser.new_page(viewport={'width':1360,'height':900})
                    sent=[]
                    page.on('request',lambda r:sent.append(r.post_data or '') if '/api/crash-lens/' in r.url else None)
                    page.goto(BASE);page.get_by_role('button',name='Crash Lens',exact=True).last.click()
                    raw=py['after'].stderr
                    broken,t=analyze(page,raw)
                    assert broken['summary']['contract_candidates']==1
                    assert any(f['path']=='service.py' and f['line']==4 for f in broken['frames'])
                    page.get_by_role('button',name='Compare demo repair').click()
                    fixed,u=analyze(page,raw)
                    assert fixed['summary']['contract_candidates']==0
                    expect(page.get_by_test_id('crash-delta')).to_have_text('1 → 0')
                    # Import only known public synthetic source fixtures, not the
                    # execution directory or the raw log.
                    before=page.request.post(BASE+'/api/projects',data={'kind':'local','source':str(ROOT/'examples/crash_lens/node/before')}).json()
                    after=page.request.post(BASE+'/api/projects',data={'kind':'local','source':str(ROOT/'examples/crash_lens/node/after')}).json()
                    repaired=page.request.post(BASE+'/api/projects',data={'kind':'local','source':str(ROOT/'examples/crash_lens/node/fixed')}).json()
                    page.reload()
                    page.get_by_role('button',name='Crash Lens',exact=True).first.click()
                    page.get_by_role('button',name='Indexed snapshot',exact=True).click()
                    page.get_by_label('Current indexed snapshot',exact=True).select_option(str(after['id']))
                    page.get_by_label('Optional baseline snapshot',exact=True).select_option(str(before['id']))
                    bad_js,j=analyze(page,js['after'].stderr)
                    assert any(f['path']=='client.js' and f['line']==2 for f in bad_js['frames'])
                    assert any(f['kind']=='changed-line' and f['path']=='client.js' and f['line']==2 for f in bad_js['findings'])
                    assert bad_js['summary']['contract_candidates']==0 and not bad_js['contract_assessed'] # Python binding check only
                    page.get_by_role('button',name='Prepare after fix').click()
                    page.get_by_label('Current indexed snapshot',exact=True).select_option(str(repaired['id']))
                    good_js,k=analyze(page,js['after'].stderr)
                    assert any(f['path']=='client.js' and f['line']==2 for f in good_js['frames'])
                    for body in sent:
                        assert str(temp) not in body and 'TypeError:' not in body and 'Cannot read properties' not in body
                    browser.close()
                result={'tested_at_utc':datetime.now(timezone.utc).isoformat(),
                        'scope':'Opt-in developer smoke on two authored synthetic fixtures; code executed separately from the analyzer, not general root-cause accuracy.',
                        'python':{'broken_exit_code':py['after'].returncode,'repaired_exit_code':py['fixed'].returncode,
                                  'broken':public_result(broken,t),'repaired':public_result(fixed,u)},
                        'node':{'broken_exit_code':js['after'].returncode,'repaired_exit_code':js['fixed'].returncode,
                                'broken':public_result(bad_js,j),'repaired':public_result(good_js,k)},
                        'raw_trace_sent_to_local_api':False,'external_model_used':False}
                content=json.dumps(result,indent=2,ensure_ascii=True)+'\n'
                if args.output:args.output.write_text(content,encoding='utf-8')
                print(content)
            finally:server.terminate();server.wait(timeout=10)

if __name__=='__main__':main()
