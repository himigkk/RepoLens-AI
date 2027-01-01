"""Shared UI and CLI maintainer review; reproducible with no model or network."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from repolens.main import create_app
from repolens.review import summarize, markdown_report


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.folder = self.root / 'example'; self.folder.mkdir()
        (self.folder / '.gitignore').write_text('ignored.py\n')
        (self.folder / 'ignored.py').write_text('def ignored_hidden(a=[]): pass\n')
        (self.folder / 'service.py').write_text('raise RuntimeError("never execute")\ndef add(labels=[]):\n    return labels\n')
        self.db = self.root / 'should-not-exist.sqlite3'

    def tearDown(self):
        self.temp.cleanup()

    def cli(self, *args):
        env = {**os.environ, 'REPOLENS_DB':str(self.db)}
        return subprocess.run([sys.executable,'-m','repolens','review',str(self.folder),*args],capture_output=True,env=env,check=False)

    def test_cli_json_privacy_no_database_or_execution(self):
        result = self.cli('--format','json')
        self.assertEqual(result.returncode,0,result.stderr.decode())
        data = json.loads(result.stdout)
        self.assertEqual(data['files'],1)
        self.assertEqual(data['findings_total'],1)
        self.assertEqual(data['findings'][0]['path'],'service.py')
        self.assertEqual(data['findings'][0]['line'],2)
        self.assertFalse(self.db.exists())
        for forbidden in ('ignored.py','never execute','ignored_hidden',str(self.folder)):
            self.assertNotIn(forbidden,result.stdout.decode())

    def test_cli_markdown_exit_policy(self):
        result=self.cli('--fail-on','warning')
        self.assertEqual(result.returncode,1)
        self.assertIn('service.py:2',result.stdout.decode())
        self.assertEqual(self.cli('--fail-on','error').returncode,0)
        (self.folder/'broken.py').write_text('def broken(\n')
        self.assertEqual(self.cli('--fail-on','error').returncode,1)
        self.assertEqual(self.cli().returncode,0)
        self.folder=self.folder/'missing'
        result=self.cli()
        self.assertEqual(result.returncode,2)
        self.assertNotIn(str(self.folder),result.stderr.decode())

    def test_bounded_findings_counts_and_safe_markdown(self):
        report=summarize([('strange`name.py','\n'.join(f'def fn_{i}(a=[]): pass' for i in range(310)))])
        self.assertEqual(report['findings_total'],310)
        self.assertEqual(report['severity_counts']['warning'],310)
        self.assertEqual(len(report['findings']),250)
        md=markdown_report(report)
        self.assertIn('Showing 250 of 310 findings',md)
        self.assertIn('`` strange`name.py:1 ``',md)
        self.assertNotIn('def fn_',md)

    def test_snapshot_export_metadata_only_and_rejects_stale(self):
        with TestClient(create_app(self.root/'app.sqlite3')) as client:
            project=client.post('/api/projects',json={'kind':'local','source':str(self.folder)}).json()
            pid=project['id'];revision=project['revision']
            with patch('repolens.models.generate') as model:
                result=client.get(f'/api/projects/{pid}/review-export',params={'revision':revision})
                model.assert_not_called()
            self.assertEqual(result.status_code,200,result.text)
            md=result.json()['markdown']
            self.assertIn('service.py:2',md)
            self.assertIn(revision,md)
            self.assertNotIn('never execute',md)
            self.assertNotIn('ignored.py',md)
            self.assertNotIn(str(self.folder),md)
            client.post(f'/api/projects/{pid}/reindex',json={})
            self.assertEqual(client.get(f'/api/projects/{pid}/review-export',params={'revision':revision}).status_code,409)

if __name__=='__main__':
    unittest.main()
