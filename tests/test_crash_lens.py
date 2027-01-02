import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from repolens.main import create_app
from repolens.crash_lens import CrashRequest, CrashSelection, diagnose, prepared_key, supported_path
from repolens.change_guard import Snapshot, compare


class CrashTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.client=TestClient(create_app(self.root/'index.sqlite3'))
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.temp.cleanup()
    def prepare(self, selection):
        r=self.client.post('/api/crash-lens/prepare',json=selection)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def analyze(self, selection, prepared, locations=None, **extra):
        return self.client.post('/api/crash-lens/analyze',json={
            'selection':selection,'prepared_key':prepared['prepared_key'],
            'locations':locations if locations is not None else [{'frame_no':1,'path':'service.py','line':4,'language':'python','match':'suffix-candidate'}],
            'unresolved_count':1,**extra})
    def add(self,path):
        r=self.client.post('/api/projects',json={'kind':'local','source':str(path)})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def test_demo_matches_real_change_guard_and_tests(self):
        s={'kind':'demo'}
        p=self.prepare(s)
        self.assertNotIn('content',p['files'][0])
        r=self.analyze(s,p)
        self.assertEqual(r.status_code,200,r.text);x=r.json()
        self.assertEqual(x['summary']['contract_candidates'],1)
        self.assertEqual(x['summary']['mapped_frames'],1)
        self.assertEqual(x['summary']['test_candidates'],2)
        self.assertEqual(x['frames'][0]['excerpt'][-1]['text'],'    return add_task(title)')
        found=next(x for x in x['findings'] if x['kind']=='call-binding')
        self.assertEqual(found['declaration']['path'],'store.py')
        self.assertIn('priority',found['after_excerpt'][0]['text'])
        self.assertFalse(x['proven_cause']);self.assertFalse(x['tests_executed'])
        self.assertTrue(all(t['status']=='not run' for t in x['tests']))
        self.assertNotIn('return add_task(title)',x['passport'])
        self.assertIn('service.py:4',x['passport'])
        self.assertIn('not established',x['passport'])
        self.assertEqual(self.client.get('/api/projects').json(),[])
    def test_same_baseline_repaired_trace_not_runtime_success(self):
        broken={'kind':'demo','demo_stage':'broken'};fixed={'kind':'demo','demo_stage':'repaired'}
        a=self.prepare(broken);b=self.prepare(fixed)
        self.assertEqual(a['baseline']['fingerprint'],b['baseline']['fingerprint'])
        self.assertNotEqual(a['current']['fingerprint'],b['current']['fingerprint'])
        x=self.analyze(fixed,b).json()
        self.assertEqual(x['summary']['contract_candidates'],0)
        self.assertFalse(x['proven_cause'])
        self.assertTrue(any('before the repair' in w for w in x['warnings']))
        self.assertIn('priority="normal"',x['frames'][0]['excerpt'][-1]['text'])
    def test_no_baseline_does_not_infer_safety_or_tests(self):
        d=self.root/'project';d.mkdir();(d/'a.py').write_text('x=1\n')
        p=self.add(d);s={'kind':'snapshot','current_id':p['id']}
        r=self.analyze(s,self.prepare(s),[{'frame_no':1,'path':'a.py','line':1,'language':'python','match':'relative-exact'}],unresolved_count=0)
        self.assertEqual(r.status_code,200,r.text);x=r.json()
        self.assertIsNone(x['baseline']);self.assertFalse(x['proven_cause'])
        self.assertEqual(x['tests'],[]);self.assertIn('not assessed',x['passport'])
    def test_working_snapshot_detects_change_after_prepare(self):
        d=self.root/'project';d.mkdir();(d/'service.py').write_text('a=1\nb=2\nc=3\nd=4\n')
        p=self.add(d);s={'kind':'working','current_id':p['id']};before=self.prepare(s)
        (d/'service.py').write_text('a=1\nb=2\nc=3\nd=5\n')
        self.assertEqual(self.analyze(s,before).status_code,409)
        after=self.prepare(s);r=self.analyze(s,after);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['current']['fingerprint'],after['current']['fingerprint'])
        self.assertEqual(self.client.get('/api/projects').json()[0]['revision'],p['revision'])
    def test_saved_snapshot_revision_stale_even_identical_content(self):
        d=self.root/'project';d.mkdir();(d/'service.py').write_text('a=1\nb=2\nc=3\nd=4\n')
        p=self.add(d);s={'kind':'snapshot','current_id':p['id']};before=self.prepare(s)
        r=self.client.post('/api/projects/'+str(p['id'])+'/reindex',json={})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.analyze(s,before).status_code,409)
    def test_no_arbitrary_path_or_invalid_line(self):
        s={'kind':'demo'};p=self.prepare(s)
        for path,line in [('../service.py',4),('/home/hidden/service.py',4),('C:\\secret\\service.py',4),('service.py',400),('nonexistent.py',1)]:
            r=self.analyze(s,p,[{'frame_no':1,'path':path,'line':line,'language':'python','match':'suffix-candidate'}])
            self.assertEqual(r.status_code,400,r.text)
            self.assertNotIn(path,r.text)
    def test_reject_raw_log_fields_without_echo(self):
        s={'kind':'demo'};p=self.prepare(s)
        r=self.analyze(s,p,raw_log='password=private-raw-log')
        self.assertEqual(r.status_code,422,r.text)
        self.assertNotIn('private-raw-log',r.text)
        r=self.analyze(s,p,[{'frame_no':1,'path':'service.py','line':4,'language':'python','match':'suffix-candidate','source':'private-raw-log'}])
        self.assertEqual(r.status_code,422,r.text)
        self.assertNotIn('private-raw-log',r.text)
    def test_payload_cap(self):
        r=self.client.post('/api/crash-lens/prepare',json={'kind':'demo','raw_log':'x'*70000})
        self.assertEqual(r.status_code,413,r.text)
        r=self.client.post('/api/crash-lens/prepare',content=iter([b'{"raw":"',b'x'*70000,b'"}']),headers={'content-type':'application/json'})
        self.assertEqual(r.status_code,413,r.text)
    def test_unrelated_frames_no_all_tests_leak(self):
        s={'kind':'demo'};p=self.prepare(s)
        unlinked=[{'frame_no':1,'path':'frontend/client.test.ts','line':1,'language':'node','match':'relative-exact'}]
        r=self.analyze(s,p,unlinked,unresolved_count=0)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['summary']['contract_candidates'],0)
        self.assertFalse(r.json()['contract_assessed'])
        self.assertLessEqual(r.json()['summary']['test_candidates'],1)
    def test_frame_cap_and_no_auto_execution(self):
        d=self.root/'project';d.mkdir()
        (d/'service.py').write_text('raise RuntimeError("never execute")\nx=1\n')
        p=self.add(d);s={'kind':'working','current_id':p['id']};prepared=self.prepare(s)
        r=self.analyze(s,prepared,[{'frame_no':1,'path':'service.py','line':1,'language':'python','match':'relative-exact'}]*50)
        self.assertEqual(r.status_code,400,r.text) # unresolved_count would exceed cap
        r=self.analyze(s,prepared,[{'frame_no':1,'path':'service.py','line':1,'language':'python','match':'relative-exact'}],unresolved_count=0)
        self.assertEqual(r.status_code,200,r.text);self.assertFalse(r.json()['tests_executed'])
    def test_frame_numbers_preserved_and_validated(self):
        s={'kind':'demo'};p=self.prepare(s)
        a={'frame_no':2,'path':'service.py','line':4,'language':'python','match':'user-selected'}
        x=self.analyze(s,p,[a]).json()
        self.assertEqual(x['frames'][0]['id'],2)
        self.assertIn('Frame #2',x['passport'])
        self.assertEqual(self.analyze(s,p,[{**a,'frame_no':4}]).status_code,400)
        self.assertEqual(self.analyze(s,p,[a,a]).status_code,400)
        self.assertEqual(self.analyze(s,p,[a,{**a,'frame_no':1}]).status_code,400)
    def test_mismatched_runtime_language_refused(self):
        s={'kind':'demo'};p=self.prepare(s)
        self.assertEqual(self.analyze(s,p,[{'frame_no':1,'path':'service.py','line':4,'language':'node','match':'relative-exact'}]).status_code,400)
    def test_origin_guard(self):
        r=self.client.post('/api/crash-lens/prepare',json={'kind':'demo'},headers={'Origin':'https://example.test'})
        self.assertEqual(r.status_code,403)
    def test_prepared_token_selection_binding(self):
        s={'kind':'demo'};p=self.prepare(s)
        self.assertEqual(self.analyze({'kind':'demo','demo_stage':'repaired'},p).status_code,409)
    def test_mismatch_status_not_proven_by_attestation(self):
        s={'kind':'demo'};p=self.prepare(s)
        r=self.analyze(s,p,snapshot_attested=True).json()
        self.assertTrue(r['snapshot_attested']);self.assertFalse(r['proven_cause'])
        self.assertIn('not independently verified',r['passport'])

if __name__=='__main__':unittest.main()
