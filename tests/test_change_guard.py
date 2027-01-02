"""Change Guard regression tests; never execute the analyzed repositories."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
import io
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from repolens.change_graph import CodeGraph
from repolens.change_guard import Snapshot, compare, compare_isolated, local_snapshot, metadata_report, markdown_passport
from repolens.change_sources import demo_pair, compare_pr, compare_commits
from repolens.main import create_app


def snap(files,label='fixture'):
    return Snapshot(files,label)


def impact_names(result):
    return {i['node']['name'] for i in result['impact']}


class GraphTests(unittest.TestCase):
    def test_demo_contract_cross_language_route_and_tests(self):
        before,after=demo_pair()
        result=compare(before,after)
        s=result['summary']
        self.assertEqual(s['changed_files'],1)
        self.assertEqual(s['signature_changes'],1)
        self.assertEqual(s['contract_mismatches'],1)
        mismatch=result['contract_mismatches'][0]
        self.assertEqual((mismatch['call']['path'],mismatch['call']['line']),('service.py',4))
        self.assertEqual(mismatch['after_declaration']['name'],'add_task')
        self.assertIn('task_endpoint',impact_names(result))
        self.assertIn('createTask',impact_names(result))
        self.assertEqual({x['node']['path'] for x in result['tests']},{'tests/test_api.py','frontend/client.test.ts'})
        self.assertTrue(all(x['status']=='not run' for x in result['tests']))
        self.assertTrue(all(len({e['side'] for e in x['chain']})<=1 for x in result['impact']))
        self.assertTrue(any(e['kind']=='route' and e['confidence']=='candidate' for x in result['impact'] for e in x['chain']))
        md=markdown_passport(result)
        self.assertIn('service.py:4',md);self.assertNotIn('return add_task(title)',md)
        self.assertNotIn('excerpt',metadata_report(result)['contract_mismatches'][0]['call'])

    def test_isolated_worker_limit_and_recovery(self):
        before,after=demo_pair()
        with self.assertRaisesRegex(ValueError,'analysis limit'):
            compare_isolated(before,after,timeout=0)
        result=compare_isolated(before,after)
        self.assertEqual(result['summary']['contract_mismatches'],1)

    def test_identical_snapshots_not_a_safety_verdict(self):
        a,b=demo_pair();r=compare(a,a)
        self.assertEqual(r['summary']['changed_files'],0);self.assertEqual(r['summary']['impacted_nodes'],0)
        self.assertIn('not established',markdown_passport(r))

    def test_required_param_and_alias_import(self):
        a=snap({'pkg/a.py':'def power(x): return x\n','pkg/b.py':'from .a import power as calc\ndef run(): return calc(2)\n'})
        b=snap({**a.files,'pkg/a.py':'def power(x,y): return x+y\n'})
        r=compare(a,b);self.assertEqual(r['summary']['contract_mismatches'],1)
        self.assertEqual(r['contract_mismatches'][0]['call']['from_node']['name'],'run')
        self.assertEqual(r['contract_mismatches'][0]['call']['confidence'],'resolved')
        self.assertEqual(r['contract_mismatches'][0]['call']['line'],2)

    def test_compatible_optional_param_no_mismatch(self):
        source={'a.py':'def f(x): return x\n','b.py':'from a import f\ndef g(): return f(1)\n'}
        r=compare(snap(source),snap({**source,'a.py':'def f(x,y=0): return x+y\n'}))
        self.assertEqual(r['summary']['signature_changes'],1);self.assertEqual(r['summary']['contract_mismatches'],0)

    def test_keyword_only_change(self):
        source={'a.py':'def f(x,*,mode="x"): return x\n','b.py':'from a import f\ndef g(): return f(1,mode="str")\n'}
        r=compare(snap(source),snap({**source,'a.py':'def f(x,*,kind): return x\n'}))
        self.assertEqual(r['summary']['contract_mismatches'],1)

    def test_variadic_and_decorated_calls_not_certified(self):
        source={'a.py':'def f(x): return x\n','b.py':'from a import f\ndef g(xs): return f(*xs)\n'}
        r=compare(snap(source),snap({**source,'a.py':'def f(x,y): return x+y\n'}))
        self.assertEqual(r['summary']['contract_mismatches'],0)
        a=snap({'a.py':'@decorator\ndef f(x): return x\n','b.py':'from a import f\ndef g(): return f(1)\n'})
        r=compare(a,snap({**a.files,'a.py':'@decorator\ndef f(x,y): return x+y\n'}))
        self.assertEqual(r['summary']['contract_mismatches'],0)

    def test_class_constructor_and_annotated_receiver_candidate(self):
        a=snap({'store.py':'class Store:\n    def __init__(self,x): pass\n    def add(self,x): return x\n',
          'service.py':'from store import Store\nclass Service:\n    def __init__(self,s:Store): self.s=s\n    def go(self): return self.s.add(1)\ndef build(): return Store(1)\n'})
        b=snap({**a.files,'store.py':'class Store:\n    def __init__(self,x,y): pass\n    def add(self,x,z): return x+z\n'})
        r=compare(a,b)
        found={x['node']['name']:x for x in r['impact']}
        self.assertIn('Service.go',found);self.assertEqual(found['Service.go']['confidence'],'candidate')
        self.assertIn('build',found);self.assertEqual(found['build']['confidence'],'candidate')
        self.assertEqual(r['summary']['contract_mismatches'],0)

    def test_ambiguous_names_and_shadowing_not_resolved(self):
        g=CodeGraph({'a.py':'def lookup(x): return x\n','b.py':'def lookup(x): return x\n',
                     'caller.py':'from a import lookup\ndef shadow(lookup): return lookup(1)\ndef dyn(obj): return obj.lookup(1)\n'})
        matches=[e for e in g.edges if e.kind=='call' and e.path=='caller.py']
        self.assertTrue(matches);self.assertTrue(all(e.confidence=='candidate' for e in matches))
        self.assertTrue(any(e.source.endswith('::dyn') for e in matches))
        self.assertFalse(any(e.confidence=='resolved' and e.source.endswith('::shadow') for e in matches))

    def test_class_methods_not_lexically_resolved(self):
        graph=CodeGraph({'a.py':'class Demo:\n    def do(self): pass\n    def run(self): return do()\n'})
        edges=[e for e in graph.edges if e.kind=='call' and e.source.endswith('::Demo.run')]
        self.assertTrue(all(e.confidence!='resolved' for e in edges))

    def test_typescript_alias_and_relative_import(self):
        a=snap({'src/a.ts':'export function f(x:number){return x;}\n','src/b.ts':'import {f as calc} from "./a"; export const run = () => calc(2);',
                'src/b.test.ts':'import {run} from "./b"; test("run",()=>run());'})
        b=snap({**a.files,'src/a.ts':'export function f(x:number,y:number){return x+y;}\n'})
        r=compare(a,b)
        self.assertEqual(r['summary']['signature_changes'],1)
        self.assertIn('run',impact_names(r));self.assertTrue(any(x['node']['path']=='src/b.test.ts' for x in r['tests']))
        self.assertEqual(r['summary']['contract_mismatches'],0) # Python binding check only

    def test_js_default_export_and_alias(self):
        a=snap({'a.js':'export default function make(x){return x}','b.js':'import thing from "./a.js"; function run(){return thing(1)}'})
        b=snap({**a.files,'a.js':'export default function make(x,y){return x+y}'})
        r=compare(a,b);self.assertIn('run',impact_names(r))

    def test_route_changed_http_method(self):
        a=snap({'api.py':'from fastapi import FastAPI\napp=FastAPI()\n@app.get("/api/tasks")\ndef load(): return []\n',
                'tests/test_api.py':'def test_load(client): return client.get("/api/tasks")\n'})
        b=snap({**a.files,'api.py':'from fastapi import FastAPI\napp=FastAPI()\n@app.post("/api/tasks")\ndef load(): return []\n'})
        r=compare(a,b);self.assertEqual(r['summary']['route_changes'],1)
        x=next(x for x in r['tests'] if x['node']['name']=='test_load')
        self.assertEqual(x['side'],'before')
        self.assertTrue(all(e['side']=='before' for e in x['chain']))

    def test_no_invented_mixed_snapshot_path(self):
        a=snap({'a.py':'def changed(): return 1\n','b.py':'from a import changed\ndef middle(): return changed()\n','c.py':'def outer(): return 0\n'})
        b=snap({'a.py':'def changed(): return 2\n','b.py':'def middle(): return 0\n','c.py':'from b import middle\ndef outer(): return middle()\n'})
        r=compare(a,b)
        for x in r['impact']:
            self.assertLessEqual(len({e['side'] for e in x['chain']}),1)

    def test_before_only_means_screened_absence_and_no_raw_diff(self):
        a=snap({'config.py':'# old nonsecret source\ndef f():return 3\n'})
        b=Snapshot({},'after',1,[{'path':'config.py','reason':'secret-content'}])
        r=compare(a,b)
        row=r['changed_files'][0]
        self.assertEqual(row['status'],'before-only');self.assertTrue(row['other_side_excluded']);self.assertFalse(row['hunks'])
        self.assertNotIn('old nonsecret source',markdown_passport(r))

    def test_syntax_errors_and_unsupported_are_unknown(self):
        a=snap({'a.py':'def f():return 1\n','notes.md':'a'})
        b=snap({'a.py':'def f(\n','notes.md':'b'})
        r=compare(a,b)
        self.assertGreaterEqual(r['summary']['unknown_changed_files'],2)
        self.assertGreater(r['graph']['after']['skipped_count'],0)
        self.assertFalse(any(x['node']['path']=='a.py' and x['status']=='before-only' for x in r['changed_symbols']))

    def test_dynamic_export_removal_is_unknown_even_with_no_callers(self):
        a=snap({'pkg/__init__.py':'def __getattr__(name): return object()\n','consumer.py':'import pkg\n'})
        b=snap({'pkg/__init__.py':'# hook removed\n','consumer.py':'import pkg\n'})
        r=compare(a,b)
        self.assertEqual(r['summary']['dynamic_risks'],1)
        self.assertGreaterEqual(r['summary']['unknown_changed_files'],1)
        self.assertEqual(r['dynamic_risks'][0]['path'],'pkg/__init__.py')
        self.assertEqual(r['dynamic_risks'][0]['side'],'before')
        self.assertIn('Unknown dynamic impact',markdown_passport(r))

    def test_bounded_long_line_and_large_diff(self):
        a=snap({'notes.md':'a'*800+'\n'+'x\n'*3000})
        b=snap({'notes.md':'b'*800+'\n'+'y\n'*3000})
        r=compare(a,b);f=r['changed_files'][0]
        self.assertTrue(f['diff_limited']);self.assertIsNone(f['added_lines'])
        r2=compare(snap({'notes.md':'old'*500}),snap({'notes.md':'new'*500}))
        self.assertLessEqual(len(r2['changed_files'][0]['hunks'][0]['old'][0]['text']),241)

    def test_deterministic_order(self):
        a,b=demo_pair()
        x=compare(a,b)
        y=compare(Snapshot(dict(reversed(list(a.files.items()))),a.label),Snapshot(dict(reversed(list(b.files.items()))),b.label))
        self.assertEqual(x,y)

    def test_changed_test_self_is_suggested(self):
        a=snap({'tests/test_a.py':'def test_f(): assert 1\n'})
        b=snap({'tests/test_a.py':'def test_f(): assert 2\n'})
        result=compare(a,b)
        self.assertIn('test_f',[x['node']['name'] for x in result['tests']])


class APITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.folder=self.root/'repo';self.folder.mkdir()
        (self.folder/'app.py').write_text('def f(x):return x\n')
        self.client=TestClient(create_app(self.root/'index.sqlite3'))
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.temp.cleanup()
    def import_folder(self):
        r=self.client.post('/api/projects',json={'kind':'local','source':str(self.folder)})
        self.assertEqual(r.status_code,200,r.text);return r.json()

    def test_working_comparison_does_not_mutate_baseline_or_invoke_model(self):
        p=self.import_folder()
        (self.folder/'app.py').write_text('raise RuntimeError("never execute")\ndef f(x,y):return x+y\n')
        with patch('repolens.models.generate') as model, patch('repolens.change_sources._client') as network:
            r=self.client.post('/api/change-guard',json={'kind':'working','before_id':p['id'],'before_revision':p['revision']})
            model.assert_not_called();network.assert_not_called()
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['summary']['signature_changes'],1)
        current=self.client.get('/api/projects').json()
        self.assertEqual(len(current),1);self.assertEqual(current[0]['revision'],p['revision'])
        original=self.client.get(f"/api/projects/{p['id']}/file",params={'path':'app.py'}).json()['content']
        self.assertNotIn('never execute',original)

    def test_two_snapshots_revision_guard_and_origin_restriction(self):
        p=self.import_folder()
        (self.folder/'app.py').write_text('def f(): return 3\n')
        q=self.import_folder()
        args={'kind':'snapshots','before_id':p['id'],'after_id':q['id'],'before_revision':p['revision'],'after_revision':q['revision']}
        response=self.client.post('/api/change-guard',json=args)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['after']['revision'],q['revision'])
        self.client.post(f"/api/projects/{q['id']}/reindex",json={})
        self.assertEqual(self.client.post('/api/change-guard',json=args).status_code,409)
        self.assertEqual(self.client.post('/api/change-guard',json={'kind':'demo'},headers={'Origin':'https://example.invalid'}).status_code,403)
        self.assertEqual(self.client.post('/api/change-guard',json={'kind':'snapshots','before_id':p['id'],'after_id':p['id']}).status_code,400)

    def test_folder_and_cli_screening_and_no_db(self):
        other=self.root/'after';other.mkdir()
        (other/'app.py').write_text('def f(x,y):return x+y\n')
        (other/'.gitignore').write_text('private.py\n')
        (other/'private.py').write_text('raise RuntimeError("hidden-content")')
        r=self.client.post('/api/change-guard',json={'kind':'folders','before_path':str(self.folder),'after_path':str(other)})
        self.assertEqual(r.status_code,200,r.text)
        data=r.json();self.assertEqual(data['after']['files'],1);self.assertNotIn('hidden-content',json.dumps(data))
        outfile=self.root/'cli-does-not-create.sqlite3'
        cmd=subprocess.run([sys.executable,'-m','repolens','impact',str(self.folder),str(other),'--format','json'],env={**os.environ,'REPOLENS_DB':str(outfile)},capture_output=True,check=True)
        report=json.loads(cmd.stdout)
        self.assertEqual(report['summary']['signature_changes'],1);self.assertFalse(outfile.exists())
        self.assertNotIn(str(other),cmd.stdout.decode());self.assertNotIn('hunks',report['changed_files'][0])
        self.assertNotIn('private.py',cmd.stdout.decode())

    def test_excluded_new_file_does_not_expose_candidate(self):
        p=self.import_folder()
        (self.folder/'app.py').write_text('api_key = "synthetic-super-secret-value-123456789"\n')
        r=self.client.post('/api/change-guard',json={'kind':'working','before_id':p['id']})
        self.assertEqual(r.status_code,200,r.text)
        data=r.json();row=data['changed_files'][0]
        self.assertEqual(row['status'],'before-only')
        self.assertTrue(row['other_side_excluded'])
        self.assertNotIn('synthetic-super-secret',json.dumps(data))


def fixture_zip(body):
    f=io.BytesIO()
    with zipfile.ZipFile(f,'w') as z:z.writestr('repo-root/app.py',body)
    return f.getvalue()


class PublicComparisonTests(unittest.TestCase):
    BASE='a'*40
    HEAD='b'*40
    MERGE='c'*40

    def test_public_pr_uses_mergebase_and_pinned_fork_head_and_exact_checks(self):
        calls=[]
        def handler(req):
            calls.append(str(req.url))
            if req.url.path=='/repos/owner/repo/pulls/42':
                return httpx.Response(200,json={'number':42,'base':{'sha':self.BASE,'repo':{'full_name':'owner/repo','private':False}},'head':{'sha':self.HEAD,'repo':{'full_name':'fork/repo','private':False}}})
            if '/compare/' in req.url.path:
                return httpx.Response(200,json={'merge_base_commit':{'sha':self.MERGE}})
            if req.url.host=='codeload.github.com':
                if req.url.path.endswith(self.MERGE):return httpx.Response(200,content=fixture_zip('def f(x):return x\n'))
                if req.url.path.endswith(self.HEAD):return httpx.Response(200,content=fixture_zip('def f(x,y):return x+y\n'))
            if '/check-runs' in req.url.path:
                return httpx.Response(200,json={'total_count':2,'check_runs':[{'name':'Unit tests','head_sha':self.HEAD,'status':'completed','conclusion':'success'},{'name':'Old run','head_sha':self.BASE,'status':'completed','conclusion':'success'}]})
            return httpx.Response(404)
        with patch('repolens.change_sources._client',return_value=httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=False,trust_env=False)):
            a,b,ci,context=compare_pr('https://github.com/owner/repo/pull/42',True)
        self.assertEqual(a.commit,self.MERGE);self.assertEqual(b.commit,self.HEAD)
        self.assertEqual(context['merge_base'],self.MERGE)
        self.assertEqual(ci['checks'],[{'name':'Unit tests','status':'completed','conclusion':'success'}])
        self.assertIn(f'https://codeload.github.com/owner/repo/zip/{self.MERGE}',calls)
        self.assertIn(f'https://codeload.github.com/fork/repo/zip/{self.HEAD}',calls)
        self.assertTrue(all(x.startswith(('https://api.github.com/','https://codeload.github.com/')) for x in calls))

    def test_private_fork_and_bad_urls_rejected(self):
        with patch('repolens.change_sources._client') as client:
            for url in ['https://evil.invalid/owner/repo/pull/1','https://github.com/owner/repo/pull/1?x=1','https://github.com/owner/repo/pull/0','https://github.com/owner/repo/pull/../']:
                with self.assertRaises(ValueError):compare_pr(url)
            for sha in ['HEAD','main','a'*39,'a'*39+'/']:
                with self.assertRaises(ValueError):compare_commits('https://github.com/o/r',sha,self.HEAD)
            client.assert_not_called()
        def handler(req):
            return httpx.Response(200,json={'number':1,'base':{'sha':self.BASE,'repo':{'full_name':'o/r','private':False}},'head':{'sha':self.HEAD,'repo':{'full_name':'private/r','private':True}}})
        with patch('repolens.change_sources._client',return_value=httpx.Client(transport=httpx.MockTransport(handler))):
            with self.assertRaises(ValueError):compare_pr('https://github.com/o/r/pull/1')

    def test_no_merge_base_no_false_pr_diff(self):
        def handler(req):
            if '/pulls/' in req.url.path:
                return httpx.Response(200,json={'number':1,'base':{'sha':self.BASE,'repo':{'full_name':'o/r','private':False}},'head':{'sha':self.HEAD,'repo':{'full_name':'o/r','private':False}}})
            return httpx.Response(200,json={})
        with patch('repolens.change_sources._client',return_value=httpx.Client(transport=httpx.MockTransport(handler))):
            with self.assertRaisesRegex(ValueError,'merge base'):compare_pr('https://github.com/o/r/pull/1')

    def test_public_commits_no_checks_without_explicit_opt_in(self):
        paths=[]
        def handler(req):
            paths.append(req.url.path)
            return httpx.Response(200,content=fixture_zip('def f():pass\n'))
        with patch('repolens.change_sources._client',return_value=httpx.Client(transport=httpx.MockTransport(handler))):
            a,b,ci,_=compare_commits('https://github.com/o/r',self.BASE,self.HEAD)
        self.assertIsNone(ci);self.assertEqual(paths,[f'/o/r/zip/{self.BASE}',f'/o/r/zip/{self.HEAD}'])


if __name__=='__main__':unittest.main()
