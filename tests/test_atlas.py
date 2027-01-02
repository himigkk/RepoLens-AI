"""Static Atlas tests. Analyzed fixtures are never imported or executed."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from repolens.atlas import build_atlas,atlas_isolated,markdown_atlas,strongly_connected
from repolens.change_guard import Snapshot,local_snapshot
from repolens.main import create_app

ROOT=Path(__file__).resolve().parents[1]


def snap(files):
    return Snapshot(files,'fixture')


def by_path(report):
    return {f['path']:f for f in report['files']}


def pairs(report):
    return {(report['files'][r['from_id']]['path'],report['files'][r['to_id']]['path']):r for r in report['relations']}


def cycle_names(report):
    return [{report['files'][i]['path'] for i in g['members']} for g in report['cycles']]


CYCLE={
    'a.py':'from b import b\ndef a(): return b()\n',
    'b.py':'from a import a\ndef b(): return a()\n',
    'main.py':'from a import a\ndef run(): return a()\n',
    'tests/test_a.py':'from a import a\ndef test_a(): return a()\n',
    'README.md':'unreviewed comment marker',
}


class AtlasRules(unittest.TestCase):
    def test_python_cycle_counts_landmarks_and_witness_source(self):
        r=build_atlas(snap(CYCLE));f=by_path(r);p=pairs(r)
        self.assertEqual(r['summary']['screened_files'],5)
        self.assertEqual(r['summary']['parsed_files'],4)
        self.assertEqual(r['summary']['unsupported_files'],1)
        self.assertEqual(cycle_names(r),[{'a.py','b.py'}])
        self.assertTrue(f['main.py']['entry_hint']);self.assertTrue(f['tests/test_a.py']['test'])
        self.assertEqual(f['a.py']['static_incoming'],3)
        self.assertEqual(f['a.py']['static_outgoing'],1)
        self.assertTrue(p['b.py','a.py']['static_import'])
        self.assertTrue(any(w['line']==1 and w['kind']=='import' for w in p['b.py','a.py']['witnesses']))
        self.assertNotIn('unreviewed comment marker',json.dumps(r))
        self.assertNotIn('return a()',markdown_atlas(r))

    def test_typescript_relative_import_cycle(self):
        files={'src/a.ts':'import {b} from "./b"; export function a(){return b();}\n',
               'src/b.ts':'import {a} from "./a"; export function b(){return a();}\n'}
        r=build_atlas(snap(files))
        self.assertEqual(cycle_names(r),[set(files)])
        self.assertTrue(all(f['language']=='typescript' for f in r['files']))

    def test_bundled_example_has_cycle_and_cross_language_fetch_candidate(self):
        r=build_atlas(local_snapshot(ROOT/'examples/architecture_atlas'))
        self.assertEqual(r['summary']['parsed_files'],8)
        self.assertEqual(r['summary']['relations'],9)
        self.assertEqual(cycle_names(r),[{'services/audit.py','services/tasks.py'}])
        link=pairs(r)['web/client.ts','app.py']
        self.assertEqual(link['static_refs'],0)
        self.assertEqual(link['witnesses'],[{'line':2,'kind':'route','confidence':'candidate'}])

    def test_fetch_literal_method_only_and_unknown_options(self):
        from repolens.change_graph import CodeGraph
        backend='from fastapi import FastAPI\napp=FastAPI()\n@app.get("/api/tasks")\ndef read_tasks(): pass\n@app.post("/api/tasks")\ndef write_tasks(): pass\n'
        cases=[
            ('fetch("/api/tasks")','read_tasks'),
            ('window.fetch("/api/tasks", {method:"POST"})','write_tasks'),
            ('globalThis.fetch("/api/tasks", {headers: {}})','read_tasks'),
            ('fetch("/api/tasks", config)',None),
            ('fetch("/api/tasks", {...config, method:"POST"})',None),
            ('fetch("/api/tasks", {["method"]:"POST"})',None),
            ('fetch("/api/tasks", {method:"POST", method:"GET"})',None),
            ('fetch("/api/tasks", {method})',None),
            ('fetch("/api/tasks", {method:verb})',None),
            (r'fetch("/api/tasks", {"m\u0065thod":"POST"})',None),
            ('other.fetch("/api/tasks")',None),
        ]
        for body,target in cases:
            with self.subTest(body=body):
                g=CodeGraph({'app.py':backend,'client.ts':body+';\n'})
                routes=[e for e in g.edges if e.kind=='route']
                self.assertEqual([g.nodes[e.target].name for e in routes],[target] if target else [])
                self.assertTrue(all(e.confidence=='candidate' for e in routes))

    def test_candidate_only_call_does_not_create_import_cycle(self):
        files={'a.py':'def alpha(x): return x\ndef go(obj): return obj.beta(1)\n',
               'b.py':'def beta(x): return x\ndef go(obj): return obj.alpha(1)\n'}
        r=build_atlas(snap(files))
        self.assertEqual(r['summary']['candidate_only_relations'],2)
        self.assertEqual(r['summary']['static_relations'],0)
        self.assertFalse(r['cycles'])

    def test_intra_file_calls_not_cross_file_pairs(self):
        r=build_atlas(snap({'main.py':'def f():return 1\ndef g():return f()\n'}))
        self.assertEqual(r['summary']['relations'],0)
        self.assertEqual(r['files'][0]['incoming'],0)

    def test_pair_counts_and_full_cycle_groups_survive_display_cap(self):
        with patch('repolens.atlas.MAX_RELATIONS',1):
            r=build_atlas(snap(CYCLE))
        self.assertEqual(r['summary']['relations'],4)
        self.assertEqual(r['summary']['shown_relations'],1)
        self.assertTrue(r['summary']['display_limited'])
        self.assertEqual(r['summary']['cycle_groups'],1)
        self.assertEqual(cycle_names(r),[{'a.py','b.py'}])
        self.assertEqual(by_path(r)['a.py']['incoming'],3)
        self.assertLess(by_path(r)['a.py']['shown_incoming'],3)

    def test_actual_dense_graph_report_cap(self):
        # 100 modules with 80 distinct internal imports each: real 6,000
        # pair display cap, not a monkeypatched test limit.
        files={f'm{i:03}.py':'\n'.join(f'import m{(i+j)%100:03}' for j in range(1,81))+'\n' for i in range(100)}
        r=build_atlas(snap(files))
        self.assertEqual(r['summary']['relations'],8000)
        self.assertEqual(r['summary']['shown_relations'],6000)
        self.assertEqual(r['cycles'][0]['total_members'],100)
        self.assertEqual(len(r['cycles'][0]['members']),32)
        self.assertTrue(r['summary']['display_limited'])
        self.assertTrue(all(f['incoming']==80 and f['outgoing']==80 for f in r['files']))

    def test_cycle_member_cap_is_explicit(self):
        with patch('repolens.atlas.MAX_CYCLE_MEMBERS',1):
            r=build_atlas(snap(CYCLE))
        self.assertEqual(r['cycles'][0]['total_members'],2)
        self.assertEqual(len(r['cycles'][0]['members']),1)
        self.assertTrue(r['summary']['display_limited'])

    def test_witness_cap_is_explicit(self):
        with patch('repolens.atlas.MAX_WITNESSES',1):
            r=build_atlas(snap(CYCLE))
        self.assertTrue(any(p['witnesses_omitted'] for p in r['relations']))
        self.assertTrue(r['summary']['display_limited'])

    def test_long_chain_and_cycle_are_iterative(self):
        n=2500
        edges=[(i,i+1) for i in range(n-1)]
        self.assertEqual(strongly_connected(range(n),edges),[])
        self.assertEqual(strongly_connected(range(n),edges+[(n-1,0)]),[list(range(n))])

    def test_unparsed_count_includes_unrepresented_supported(self):
        with patch('repolens.change_graph.MAX_SYMBOLS',1):
            r=build_atlas(snap({'a.py':'x=1\n','b.py':'x=2\n'}))
        self.assertEqual(r['summary']['supported_files'],2)
        self.assertEqual(r['summary']['represented_files'],1)
        self.assertEqual(r['summary']['unparsed_supported'],1)
        self.assertTrue(r['summary']['graph_limited'])

    def test_unparsed_import_target_is_not_cycle(self):
        r=build_atlas(snap({'a.py':'import b\n','b.py':'def broken(\n'}))
        self.assertFalse(by_path(r)['b.py']['parsed'])
        self.assertEqual(r['summary']['unparsed_supported'],1)
        self.assertFalse(r['cycles'])
        self.assertFalse(pairs(r)['a.py','b.py']['static_import'])

    def test_empty_or_docs_only_report(self):
        for files in ({},{'README.md':'nothing executable'}):
            r=build_atlas(snap(files))
            self.assertEqual(r['summary']['represented_files'],0)
            self.assertEqual(r['files'],[])
            self.assertEqual(r['relations'],[])

    def test_deterministic_order_and_valid_references(self):
        a=build_atlas(snap(CYCLE));b=build_atlas(snap(dict(reversed(list(CYCLE.items())))))
        self.assertEqual(a,b)
        for r in a['relations']:
            source=a['files'][r['from_id']]
            target=a['files'][r['to_id']]
            self.assertNotEqual(source['id'],target['id'])
            for witness in r['witnesses']:
                self.assertGreaterEqual(witness['line'],1)
                self.assertLessEqual(witness['line'],len(CYCLE[source['path']].splitlines()))
                self.assertNotIn('text',witness)

    def test_legacy_unsafe_paths_omitted_without_mutating_snapshot(self):
        bad='bad\u202e.py'
        original=snap({'ok.py':'x=1',bad:'def hidden(): pass'})
        r=build_atlas(original)
        self.assertIn(bad,original.files)
        self.assertEqual(r['summary']['unsafe_names_omitted'],1)
        self.assertEqual(r['summary']['unparsed_supported'],1)
        self.assertTrue(r['summary']['graph_limited'])
        self.assertNotIn('bad',json.dumps(r))
        self.assertNotIn(bad,markdown_atlas(r))

    def test_unsafe_path_controls_screened_and_labels_safe(self):
        import io,zipfile
        from repolens.indexer import local_files,archive_files
        from repolens.privacy import safe_path_label,has_unsafe_path_controls
        from repolens.crash_lens import supported_path
        names=['bad\u202e.py','line\u2028.py','mark\u200e.py','c1\u009f.py']
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            (path/'модуль.py').write_text('x=1',encoding='utf-8')
            for name in names:(path/name).write_text('x=2',encoding='utf-8')
            report={};files=dict(local_files(path,report))
            self.assertEqual(list(files),['модуль.py'])
            self.assertEqual(report['excluded_count'],len(names))
            self.assertFalse(any(has_unsafe_path_controls(row['path']) for row in report['excluded']))
            for name in names:
                self.assertFalse(has_unsafe_path_controls(safe_path_label(name)))
                self.assertFalse(supported_path(name))
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,'w') as archive:
            archive.writestr('repo/valid.py','x=1')
            for name in names:archive.writestr('repo/'+name,'x=2')
        report={};self.assertEqual(dict(archive_files(raw.getvalue(),report)),{'valid.py':'x=1'})
        self.assertEqual(report['excluded_count'],len(names))
        self.assertFalse(any(has_unsafe_path_controls(row['path']) for row in report['excluded']))

    def test_invalid_archive_path_makes_opposite_scope_uncertain(self):
        from repolens.change_guard import compare
        before=Snapshot({'a.py':'x=1'},'before',1,[{'path':'<invalid archive path>','reason':'invalid-archive-path'}])
        after=snap({'a.py':'x=1','new.py':'def invalid(\n'})
        result=compare(before,after)
        self.assertTrue(result['summary']['scope_uncertain'])
        self.assertEqual(result['summary']['new_syntax_errors'],0)
        self.assertEqual(result['summary']['unknown_changed_files'],1)

    def test_isolated_timeout_and_recovery(self):
        with self.assertRaisesRegex(ValueError,'35-second limit'):
            atlas_isolated(snap(CYCLE),timeout=0)
        self.assertEqual(atlas_isolated(snap(CYCLE))['summary']['cycle_groups'],1)


class AtlasIntegration(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=Path(self.temp.name);self.folder=self.base/'project';self.folder.mkdir()
        for name,value in CYCLE.items():
            f=self.folder/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(value,encoding='utf-8')
        (self.folder/'.repolensignore').write_text('hidden.py\n')
        (self.folder/'hidden.py').write_text('raise RuntimeError("PRIVATE_MARKER")\n')
        (self.folder/'execute_marker.py').write_text('from pathlib import Path\nPath("owned_marker.txt").write_text("never run")\n')
        self.app=create_app(self.base/'index.sqlite3')

    def tearDown(self):
        self.temp.cleanup()

    def import_project(self,client):
        r=client.post('/api/projects',json={'kind':'local','source':str(self.folder)})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def endpoint(self,p):
        return f'/api/projects/{p["id"]}/atlas?revision={p["revision"]}'

    def test_cli_is_read_only_and_metadata_only(self):
        db=self.base/'never-create.sqlite3'
        result=subprocess.run([sys.executable,'-m','repolens','atlas',str(self.folder),'--format','json'],
                              cwd=ROOT,env={**os.environ,'REPOLENS_DB':str(db)},capture_output=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stderr)
        x=json.loads(result.stdout);self.assertEqual(x['summary']['cycle_groups'],1)
        self.assertFalse(db.exists());self.assertFalse((ROOT/'owned_marker.txt').exists())
        self.assertFalse((self.folder/'owned_marker.txt').exists())
        for forbidden in ('hidden.py','PRIVATE_MARKER','never run',str(self.folder)):
            self.assertNotIn(forbidden,result.stdout.decode())
        failed=subprocess.run([sys.executable,'-m','repolens','atlas',str(self.base/'private_missing')],cwd=ROOT,capture_output=True,timeout=60)
        self.assertEqual(failed.returncode,2);self.assertNotIn(b'private_missing',failed.stderr)

    def test_exact_saved_snapshot_and_stale_revision(self):
        with TestClient(self.app) as c:
            p=self.import_project(c)
            (self.folder/'a.py').write_text('x=1\n')
            with patch('repolens.models.generate') as model:
                result=c.get(self.endpoint(p));model.assert_not_called()
            self.assertEqual(result.status_code,200,result.text)
            r=result.json();self.assertEqual(r['revision'],p['revision'])
            self.assertEqual(r['summary']['cycle_groups'],1)
            self.assertNotIn('hidden.py',result.text);self.assertNotIn('PRIVATE_MARKER',result.text)
            self.assertEqual(c.get('/api/projects').json()[0]['revision'],p['revision'])
            self.assertEqual(c.get(f'/api/projects/{p["id"]}/atlas').status_code,422)
            self.assertEqual(c.get('/api/projects/9999999999999999999999/atlas?revision=x').status_code,404)
            new=c.post(f'/api/projects/{p["id"]}/reindex',json={}).json()
            self.assertNotEqual(new['revision'],p['revision'])
            self.assertEqual(c.get(self.endpoint(p)).status_code,409)
            self.assertEqual(c.get(self.endpoint(new)).json()['summary']['cycle_groups'],0)

    def test_shared_analysis_gate_and_stale_after_worker(self):
        with TestClient(self.app) as c:
            p=self.import_project(c)
            started=threading.Event();release=threading.Event();responses=[]
            def slow(snapshot):
                started.set()
                if not release.wait(5):raise ValueError('test timeout')
                return build_atlas(snapshot)
            with patch('repolens.atlas.atlas_isolated',side_effect=slow):
                thread=threading.Thread(target=lambda:responses.append(c.get(self.endpoint(p))))
                thread.start()
                try:
                    self.assertTrue(started.wait(5))
                    self.assertEqual(c.get(self.endpoint(p)).status_code,429)
                    self.assertEqual(c.post('/api/change-guard',json={'kind':'demo'}).status_code,429)
                    (self.folder/'a.py').write_text('x=2\n')
                    new=c.post(f'/api/projects/{p["id"]}/reindex',json={}).json()
                finally:
                    release.set();thread.join(8)
                self.assertFalse(thread.is_alive())
                self.assertEqual(responses[0].status_code,409)
            self.assertEqual(c.get(self.endpoint(new)).status_code,200)


if __name__=='__main__':unittest.main()
