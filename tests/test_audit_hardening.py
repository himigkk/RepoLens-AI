"""Regression cases found during the pre-release performance/privacy audit."""
import tempfile
import threading
import random
import json
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from repolens.change_graph import CodeGraph
from repolens.change_guard import Snapshot, compare, compare_isolated, _edge_public
from repolens.crash_lens import CrashRequest, CrashSelection, SourceView, diagnose, prepared_key, supported_path
from repolens.main import create_app


class GraphAuditTests(unittest.TestCase):
    def test_after_path_not_discarded_by_stronger_old_path(self):
        before=Snapshot({'core.py':'def foo(title):\n    return title\n',
                         'service.py':'from core import foo\ndef create():\n    return foo("x")\n',
                         'tests/test_app.py':'from service import create\ndef test_it():\n    create()\n'},'before')
        after=Snapshot({**before.files,'core.py':'def foo(title, p):\n    return title\n',
                        'service.py':'from core import foo as other\ndef create():\n    return foo("x")\n'},'after')
        both=compare(before,after)
        self.assertTrue(any(x['node']['name']=='create' and x['side']=='before' for x in both['impact']))
        now=compare(before,after,after_only=True)
        self.assertTrue(any(x['node']['name']=='create' and x['side']=='after' for x in now['impact']))
        self.assertTrue(all(i['side']=='after' for i in now['impact']+now['tests']))
        select=CrashSelection(kind='snapshot',current_id=1,baseline_id=2)
        r=CrashRequest(selection=select,prepared_key=prepared_key(select,after,before),locations=[
            {'frame_no':1,'path':'service.py','line':3,'language':'python','match':'relative-exact'}])
        evidence=diagnose(r,after,before,now)
        self.assertIn('affected-declaration',[x['kind'] for x in evidence['findings']])
        self.assertIn('tests/test_app.py',[x['path'] for x in evidence['tests']])
        isolated=compare_isolated(before,after,after_only=True)
        self.assertEqual(isolated['impact'],now['impact'])

    def test_missing_opposite_side_never_exposes_old_excerpt(self):
        a=Snapshot({'store.py':'def f(x):\n    return x\n',
                    'caller.py':'from store import f\ndef create():\n    return f("OLD_ONLY_SENTINEL")\n'},'old')
        b=Snapshot({'store.py':'def f(x,p):\n    return x\n'},'new',1,[{'path':'caller.py','reason':'ignored'}])
        r=compare(a,b)
        # Old-only path can retain static metadata, but never its source text.
        # Existing traversal normally treats deleted declarations as seeds,
        # so also exercise the witness formatter directly as defense in depth.
        graphs={'before':CodeGraph(a.files),'after':CodeGraph(b.files)}
        edge=next(e for e in graphs['before'].edges if e.path=='caller.py' and e.kind=='call')
        witness=_edge_public(edge,'before',graphs,lambda side,path:graphs[side].files[path].splitlines())
        self.assertEqual(witness['excerpt'],[])
        self.assertNotIn('OLD_ONLY_SENTINEL',str(r))

    def test_default_export_lookup_preserves_static_links(self):
        files={'web/f0.ts':'export default function f0(x:number){return x;}\n'}
        for i in range(1,151):
            files[f'web/f{i}.ts']=f'import prev from "./f{i-1}";\nexport default function f{i}(x:number){{return prev(x);}}\n'
        g=CodeGraph(files)
        self.assertEqual(len([e for e in g.edges if e.kind=='call' and e.confidence=='resolved']),150)
        self.assertEqual(g.by_default_path['web/f0.ts'],['web/f0.ts::f0'])

    def test_partial_parse_rollback_removes_default_export_indices(self):
        files={'a.ts':'export default function first(){return 1;}\n'+('const n=1;\n'*50)}
        with patch('repolens.change_graph.MAX_FILE_NODES',12):
            g=CodeGraph(files)
        self.assertTrue(g.limited)
        self.assertEqual(len(g.nodes),1) # module only
        self.assertFalse(g.by_default_path.get('a.ts'))
        self.assertFalse(g.by_name.get('first'))
        self.assertNotIn('a.ts::first',g._node_ordinals)
        self.assertNotIn(('a.ts','first'),g.by_file_name)

    def test_duplicate_symbol_ids_stable_and_distinct(self):
        g=CodeGraph({'dup.py':'\n'.join('def f(): return 1' for _ in range(250))})
        names=g.by_file_name[('dup.py','f')]
        self.assertEqual(len(names),250)
        self.assertEqual(names[0],'dup.py::f')
        self.assertEqual(names[-1],'dup.py::f#250')
        self.assertEqual(len(set(names)),250)

    def test_excess_name_only_ambiguity_flagged(self):
        files={f'f{i}.py':f'def f(x): return x+{i}\n' for i in range(6)}
        files['caller.py']='def create():\n    return f(1)\n'
        g=CodeGraph(files)
        self.assertTrue(g.limited)
        self.assertEqual(g.diagnostics()['ambiguous_calls'],1)
        self.assertFalse(any(e.kind=='call' and e.path=='caller.py' for e in g.edges))

    def test_unchanged_shared_graph_preserves_diagnostics(self):
        s=Snapshot({'f.py':'def f(x): return x\n'},'same')
        with patch('repolens.change_guard.CodeGraph',wraps=CodeGraph) as constructor:
            r=compare(s,s)
        self.assertEqual(constructor.call_count,1)
        self.assertEqual(r['graph']['before'],r['graph']['after'])
        self.assertEqual(r['summary']['changed_files'],0)

    def test_large_mismatch_total_and_display_cap(self):
        src={'core.py':'def f(x): return x\n'}
        for i in range(120):
            src[f'p{i:03}.py']='from core import f\ndef g():\n    return f("x")\n'
        dest={**src,'core.py':'def f(x,y): return x\n'}
        r=compare(Snapshot(src,'before'),Snapshot(dest,'after'))
        self.assertEqual(r['summary']['contract_mismatches'],120)
        self.assertEqual(len(r['contract_mismatches']),100)
        self.assertTrue(r['summary']['limited'])
        self.assertEqual(r['contract_mismatches'][0]['call']['path'],'p000.py')


class CrashAuditTests(unittest.TestCase):
    def test_prepare_key_binds_exclusion_manifest_not_just_count(self):
        a=Snapshot({'f.py':'x=1\n'},'a',1,[{'path':'private/a.py','reason':'ignored'}])
        b=Snapshot(a.files,'b',1,[{'path':'private/b.py','reason':'ignored'}])
        self.assertEqual(a.fingerprint(),b.fingerprint())
        s=CrashSelection(kind='snapshot',current_id=1)
        self.assertNotEqual(prepared_key(s,a,None),prepared_key(s,b,None))

    def test_cache_bounded_and_repeated_frame_locations_correct(self):
        snapshot=Snapshot({f'f{i}.py':''.join(f'x={j}\n' for j in range(100)) for i in range(8)},'demo')
        view=SourceView(snapshot)
        for i in range(8):
            self.assertEqual(view.excerpt(f'f{i}.py',99)[2]['text'],'x=98')
        self.assertLessEqual(len(view._rows),4)
        s=CrashSelection(kind='snapshot',current_id=1)
        r=CrashRequest(selection=s,prepared_key=prepared_key(s,snapshot,None),locations=[
            {'frame_no':i+1,'path':f'f{i%8}.py','line':i+1,'language':'python','match':'relative-exact'} for i in range(50)])
        x=diagnose(r,snapshot,None,None,current_view=view)
        self.assertEqual(x['summary']['mapped_frames'],50)
        self.assertLessEqual(len(view._rows),4)
        self.assertEqual(x['frames'][49]['excerpt'][2]['text'],'x=49')

    def test_reject_bidi_control_paths(self):
        for p in ['a\u202eb.py','a\u2028b.py','a\u0085b.py','a\u2066b.py']:
            self.assertFalse(supported_path(p))

    def test_empty_locations_skip_worker(self):
        with tempfile.TemporaryDirectory() as temp,TestClient(create_app(Path(temp)/'db.sqlite3')) as c:
            s={'kind':'demo'}
            p=c.post('/api/crash-lens/prepare',json=s).json()
            with patch('repolens.main.compare_changes') as worker:
                result=c.post('/api/crash-lens/analyze',json={'selection':s,'prepared_key':p['prepared_key'],'locations':[],'unresolved_count':50})
            self.assertEqual(result.status_code,200,result.text)
            worker.assert_not_called()
            self.assertFalse(result.json()['contract_assessed'])
            self.assertTrue(any('no change correlation' in x for x in result.json()['warnings']))

    def test_concurrent_comparison_rejected_and_gate_recovers(self):
        with tempfile.TemporaryDirectory() as temp,TestClient(create_app(Path(temp)/'db.sqlite3')) as c:
            s={'kind':'demo'}
            p=c.post('/api/crash-lens/prepare',json=s).json()
            body={'selection':s,'prepared_key':p['prepared_key'],'locations':[
                {'frame_no':1,'path':'service.py','line':4,'language':'python','match':'relative-exact'}]}
            entered=threading.Event();release=threading.Event()
            def worker(before,after,*,after_only=False):
                entered.set()
                if not release.wait(5):raise RuntimeError('test timed out')
                return compare(before,after,after_only=after_only)
            with patch('repolens.main.compare_changes',side_effect=worker):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    future=pool.submit(c.post,'/api/crash-lens/analyze',json=body)
                    try:
                        self.assertTrue(entered.wait(5))
                        self.assertEqual(c.post('/api/crash-lens/prepare',json=s).status_code,429)
                        self.assertEqual(c.post('/api/change-guard',json={'kind':'demo'}).status_code,429)
                        self.assertEqual(c.get('/api/health').status_code,200)
                    finally:release.set()
                    self.assertEqual(future.result(timeout=10).status_code,200)
            self.assertEqual(c.post('/api/crash-lens/prepare',json=s).status_code,200)

    def test_invalid_requests_never_echo_raw_markers(self):
        with tempfile.TemporaryDirectory() as temp,TestClient(create_app(Path(temp)/'db.sqlite3')) as c:
            s={'kind':'demo'};p=c.post('/api/crash-lens/prepare',json=s).json()
            good={'selection':s,'prepared_key':p['prepared_key'],'locations':[{
                'frame_no':1,'path':'service.py','line':4,'language':'python','match':'relative-exact'}]}
            samples=[{**good,'raw_trace':'PRIVATE_AUDIT_MARKER'},
                     {**good,'locations':[{'frame_no':1,'path':'PRIVATE_AUDIT_MARKER','line':4,'language':'node','match':'relative-exact'}]},
                     {**good,'selection':{'kind':'PRIVATE_AUDIT_MARKER'}},
                     {**good,'prepared_key':'PRIVATE_AUDIT_MARKER'},
                     {**good,'locations':[good['locations'][0]]*51},
                     {**good,'locations':[dict(good['locations'][0],line=True)]},
                     {**good,'locations':[dict(good['locations'][0],line=-1)]},
                     {**good,'locations':[dict(good['locations'][0],path='service.py\u202ePRIVATE_AUDIT_MARKER')]},
                     {**good,'locations':[dict(good['locations'][0],path='\ud800PRIVATE_AUDIT_MARKER')]},
                     {**good,'locations':[dict(good['locations'][0],match='PRIVATE_AUDIT_MARKER')]},
                     {**good,'unresolved_count':51}]
            for sample in samples:
                result=c.post('/api/crash-lens/analyze',content=json.dumps(sample,ensure_ascii=True),headers={'Content-Type':'application/json'})
                self.assertIn(result.status_code,(400,409,413,422),result.text[:300])
                self.assertNotIn('PRIVATE_AUDIT_MARKER',result.text)
            malformed=c.post('/api/crash-lens/analyze',content='{"raw":"PRIVATE_AUDIT_MARKER",',headers={'Content-Type':'application/json'})
            self.assertEqual(malformed.status_code,422)
            self.assertNotIn('PRIVATE_AUDIT_MARKER',malformed.text)
            self.assertEqual(c.get('/api/health').status_code,200)

    def test_huge_sqlite_identifier_rejected_without_echo(self):
        with tempfile.TemporaryDirectory() as temp,TestClient(create_app(Path(temp)/'db.sqlite3')) as c:
            value=10**100
            response=c.post('/api/crash-lens/prepare',json={'kind':'snapshot','current_id':value})
            self.assertEqual(response.status_code,422,response.text)
            self.assertNotIn(str(value),response.text)

if __name__=='__main__':unittest.main()
