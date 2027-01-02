"""Review Gate policy, privacy and new comparison accuracy regressions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import httpx
from unittest.mock import patch

from fastapi.testclient import TestClient

from repolens.change_guard import Snapshot, compare
from repolens.change_sources import demo_pair
from repolens.main import create_app
from repolens.review_gate import evaluate, markdown

ROOT=Path(__file__).resolve().parents[1]
DEMO=ROOT/'examples/change_guard'


def snap(files, excluded=(), count=None):
    rows=[{'path':p,'reason':'ignored'} for p in excluded]
    return Snapshot(files,'local label',len(rows) if count is None else count,rows)


def rule(report, id):
    return next(x for x in report['rules'] if x['id']==id)


class GateRules(unittest.TestCase):
    def test_real_demo_flags_call_and_repair_clears(self):
        before,after=demo_pair()
        broken=compare(before,after)
        gate=evaluate(broken)
        self.assertEqual(gate['status'],'review-needed')
        self.assertEqual(rule(gate,'call-binding')['count'],1)
        from repolens.change_guard import local_snapshot
        fixed=evaluate(compare(before,local_snapshot(DEMO/'fixed')))
        self.assertEqual(fixed['status'],'no-threshold-exceeded')
        self.assertFalse(fixed['runtime_or_merge_safety_established'])
        self.assertFalse(fixed['repository_code_executed'])

    def test_new_python_syntax_and_no_raw_error_message(self):
        before=snap({'private_marker.py':'def f(): pass\n'})
        after=snap({'private_marker.py':'def f(\n# private_log_marker\n'})
        result=compare(before,after)
        self.assertEqual(result['summary']['new_syntax_errors'],1)
        self.assertEqual(result['syntax_regressions'],[{'path':'private_marker.py','line':1}])
        gate=evaluate(result)
        self.assertEqual(rule(gate,'syntax-regression')['status'],'review-needed')
        self.assertNotIn('private_marker',json.dumps(gate))
        self.assertNotIn('private_log_marker',markdown(gate))

    def test_js_syntax_error_file_only(self):
        before=snap({'unit.ts':'export const x = 1;\n'})
        after=snap({'unit.ts':'export const = ;\n'})
        result=compare(before,after)
        self.assertEqual(result['syntax_regressions'],[{'path':'unit.ts','line':None}])
        self.assertEqual(rule(evaluate(result),'syntax-regression')['count'],1)

    def test_preexisting_syntax_error_is_not_new(self):
        result=compare(snap({'a.py':'def broken(\n'}),snap({'a.py':'def still_broken(\n'}))
        self.assertEqual(result['summary']['new_syntax_errors'],0)
        self.assertEqual(result['summary']['unknown_changed_files'],1)
        self.assertEqual(evaluate(result)['status'],'no-threshold-exceeded')
        self.assertEqual(evaluate(result,'strict')['status'],'review-needed')

    def test_new_file_syntax_when_prior_absence_known(self):
        a=snap({'existing.py':'x=1\n'},['.git'])
        b=snap({**a.files,'new.py':'def f(\n'},['.git'])
        self.assertEqual(compare(a,b)['summary']['new_syntax_errors'],1)

    def test_screened_absence_not_syntax_regression_or_new_declaration(self):
        before=snap({'a.py':'x=1\n'},['new.py','<root>'])
        after=snap({'a.py':'x=1\n','new.py':'def f(\n','new2.py':'def g(): pass\n'})
        r=compare(before,after)
        self.assertEqual(r['summary']['new_syntax_errors'],0)
        self.assertEqual(r['summary']['unknown_changed_files'],2)
        self.assertFalse(any(c['node']['path']=='new2.py' for c in r['changed_symbols']))
        self.assertTrue(all(f['other_side_uncertain'] for f in r['changed_files']))

    def test_scope_equal_count_different_manifest(self):
        a=snap({'a.py':'x=1\n'},['ignored_a'])
        b=snap(a.files,['ignored_b'])
        r=compare(a,b)
        self.assertTrue(r['summary']['scope_changed'])
        self.assertEqual(rule(evaluate(r),'scope-changed')['status'],'advisory')
        self.assertEqual(rule(evaluate(r,'strict'),'scope-changed')['status'],'review-needed')

    def test_truncated_or_redacted_scope_cannot_certify_absence(self):
        before=snap({'retained.py':'x=1'},['ignored'],count=201)
        after=snap({'retained.py':'x=1','new.py':'def f(\n'},['ignored'],count=201)
        r=compare(before,after)
        self.assertTrue(r['summary']['scope_uncertain'])
        self.assertFalse(r['summary']['scope_changed'])
        self.assertEqual(r['summary']['new_syntax_errors'],0)
        self.assertTrue(r['changed_files'][0]['other_side_uncertain'])
        self.assertEqual(rule(evaluate(r,'strict'),'scope-uncertain')['status'],'review-needed')
        mask=compare(snap({'a.py':'x=1'},['<redacted>/file.py']),snap({'a.py':'x=1'},['<redacted>/file.py']))
        self.assertTrue(mask['summary']['scope_uncertain'])

    def test_exclusion_prefix_boundary_not_sibling(self):
        a=snap({'keep.py':'x=1'},['pkg/foo'])
        b=snap({'keep.py':'x=1','pkg/foo/inside.py':'def f(): pass','pkg/foobar.py':'def g(): pass'})
        r=compare(a,b)
        rows={f['path']:f for f in r['changed_files']}
        self.assertTrue(rows['pkg/foo/inside.py']['other_side_excluded'])
        self.assertFalse(rows['pkg/foobar.py']['other_side_excluded'])
        self.assertEqual(r['summary']['unknown_changed_files'],1)
        self.assertEqual([x['node']['path'] for x in r['changed_symbols']],['pkg/foobar.py'])

    def test_parser_symbol_limit_omits_module_but_unknown_is_retained(self):
        before=snap({'a.py':'x=1','b.py':'x=1'})
        after=snap({'b.py':'x=2'})
        with patch('repolens.change_graph.MAX_SYMBOLS',1):
            r=compare(before,after)
        self.assertTrue(r['summary']['limited'])
        self.assertEqual(r['summary']['unknown_changed_files'],1)
        self.assertEqual(rule(evaluate(r,'strict'),'partial-analysis')['status'],'review-needed')

    def test_current_test_gap_is_advisory_or_strict(self):
        a=snap({'a.py':'def f(): return 1\n','tests/test_a.py':'from a import f\ndef test_f(): assert f()\n'})
        b=snap({'a.py':'def f(): return 2\n','tests/test_a.py':'def test_f(\n'})
        r=compare(a,b)
        self.assertGreater(r['summary']['test_candidates'],0)
        self.assertEqual(r['summary']['current_test_candidates'],0)
        self.assertEqual(rule(evaluate(r),'test-candidate-gap')['status'],'advisory')
        self.assertEqual(rule(evaluate(r,'strict'),'test-candidate-gap')['status'],'review-needed')

    def test_docs_only_not_test_gap(self):
        r=compare(snap({'README.md':'old'}),snap({'README.md':'new'}))
        self.assertEqual(rule(evaluate(r,'strict'),'test-candidate-gap')['count'],0)
        self.assertEqual(rule(evaluate(r,'strict'),'unknown-impact')['count'],1)

    def test_empty_snapshot_requires_review_even_standard(self):
        r=compare(snap({}),snap({}))
        self.assertEqual(rule(evaluate(r),'empty-snapshot')['status'],'review-needed')
        self.assertEqual(evaluate(r)['status'],'review-needed')

    def test_actionable_but_count_only_shape(self):
        a,b=demo_pair();r=compare(a,b)
        for profile in ('standard','strict'):
            gate=evaluate(r,profile)
            self.assertEqual(len(gate['rules']),8)
            self.assertEqual(gate['schema_version'],1)
            raw=json.dumps(gate)
            for forbidden in ('service.py','store.py','add_task','fingerprint','excerpt','<module>'):
                self.assertNotIn(forbidden,raw)
        with self.assertRaises(ValueError):evaluate(r,'unsupported')


class GateIntegration(unittest.TestCase):
    def cli(self, before, after, *args, env=None):
        return subprocess.run([sys.executable,'-m','repolens','gate',str(before),str(after),*args],
                              cwd=ROOT,env=env,capture_output=True,check=False,timeout=60)

    def test_cli_advisory_enforcement_repair_failure_and_no_database(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp);db=path/'should-not-exist.sqlite3'
            env={**os.environ,'REPOLENS_DB':str(db)}
            broken=self.cli(DEMO/'before',DEMO/'after','--format','json',env=env)
            self.assertEqual(broken.returncode,0,broken.stderr)
            self.assertEqual(json.loads(broken.stdout)['status'],'review-needed')
            strict=self.cli(DEMO/'before',DEMO/'after','--enforce','--format','json',env=env)
            self.assertEqual(strict.returncode,1)
            fixed=self.cli(DEMO/'before',DEMO/'fixed','--enforce','--format','json',env=env)
            self.assertEqual(fixed.returncode,0,fixed.stderr)
            self.assertEqual(json.loads(fixed.stdout)['status'],'no-threshold-exceeded')
            invalid=self.cli(path/'private_missing',DEMO/'fixed','--enforce',env=env)
            self.assertEqual(invalid.returncode,2)
            self.assertNotIn(b'private_missing',invalid.stderr)
            self.assertFalse(db.exists())

    def test_cli_strict_docs_only_and_advisory_no_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp);before=path/'before';after=path/'after';before.mkdir();after.mkdir()
            for folder,n in [(before,'before'),(after,'after')]:
                (folder/'README.md').write_text(n)
                # If executed, the fixture writes a marker. Analyzer must not.
                (folder/'private_marker.py').write_text('from pathlib import Path\nPath("owned_marker.txt").write_text("never run")\n')
            normal=self.cli(before,after,'--enforce','--format','json')
            strict=self.cli(before,after,'--enforce','--profile','strict','--format','json')
            self.assertEqual(normal.returncode,0)
            self.assertEqual(strict.returncode,1)
            self.assertNotIn(b'private_marker',strict.stdout)
            self.assertFalse((ROOT/'owned_marker.txt').exists())
            self.assertFalse((before/'owned_marker.txt').exists())
            self.assertFalse((after/'owned_marker.txt').exists())

    def test_public_quota_notice_is_safe_no_retry_and_no_fake_success(self):
        from repolens.change_sources import checks_for,compare_pr
        seen=[]
        def handler(req):
            seen.append(req.url.path)
            return httpx.Response(403,headers={'x-ratelimit-remaining':'0'},text='private_error_payload')
        client=httpx.Client(transport=httpx.MockTransport(handler),trust_env=False)
        with client:
            result=checks_for(client,'o/r','a'*40)
        self.assertEqual(result['status'],'unavailable')
        self.assertIn('rate limit',result['note'])
        self.assertEqual(result['checks'],[])
        self.assertNotIn('private_error_payload',json.dumps(result))
        with patch('repolens.change_sources._client',return_value=httpx.Client(transport=httpx.MockTransport(handler),trust_env=False)):
            with self.assertRaisesRegex(ValueError,'rate limit'):
                compare_pr('https://github.com/o/r/pull/42')
        self.assertEqual(len(seen),2)

    def test_secondary_quota_and_other_forbidden_response_differ(self):
        from repolens.change_sources import checks_for
        for status,headers,limited in [(429,{},True),(403,{'retry-after':'60'},True),(403,{},False)]:
            with self.subTest(status=status,headers=headers):
                transport=httpx.MockTransport(lambda req:httpx.Response(status,headers=headers,text='do not expose'))
                with httpx.Client(transport=transport,trust_env=False) as client:
                    result=checks_for(client,'o/r','b'*40)
                self.assertEqual(result['status'],'unavailable')
                self.assertEqual('rate limit' in result['note'],limited)
                self.assertNotIn('do not expose',result['note'])

    def test_api_matches_cli_and_never_uses_models(self):
        with tempfile.TemporaryDirectory() as temp:
            with TestClient(create_app(Path(temp)/'index.sqlite3')) as client:
                with patch('repolens.models.generate') as generate:
                    response=client.post('/api/change-guard',json={'kind':'demo'})
                    self.assertEqual(response.status_code,200,response.text)
                    generate.assert_not_called()
                api=response.json()['review_gate']
                for profile in ('standard','strict'):
                    cli=self.cli(DEMO/'before',DEMO/'after','--profile',profile,'--format','json')
                    self.assertEqual(cli.returncode,0,cli.stderr)
                    self.assertEqual(api[profile],json.loads(cli.stdout))


if __name__=='__main__':unittest.main()
