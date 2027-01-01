"""Workspace navigation and local model discovery. No repository code is run."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from repolens.main import create_app
from repolens import models


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.client = TestClient(create_app(self.root / 'index.sqlite3'))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def demo(self):
        result = self.client.post('/api/projects', json={'kind': 'demo'})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_explicit_detection_fixed_loopback_get_only(self):
        calls = []
        client_factory = httpx.Client
        def handler(request):
            calls.append(request)
            if request.url.port == 11434:
                return httpx.Response(200, json={'models': [
                    {'name': 'qwen-local'}, {'name': 'qwen:cloud'},
                    {'name': 'qwen-local'}, {'name': 'bad\nname'},
                ]})
            return httpx.Response(307, headers={'Location': 'https://example.invalid/v1/models'})

        def factory(**kwargs):
            self.assertFalse(kwargs['trust_env'])
            self.assertFalse(kwargs['follow_redirects'])
            return client_factory(**kwargs, transport=httpx.MockTransport(handler))

        with patch('repolens.models.httpx.Client', side_effect=factory):
            self.demo()
            self.assertEqual(calls, [], 'Import must not discover models automatically')
            result = self.client.post('/api/models/discover', json={})
            self.assertEqual(result.status_code, 200, result.text)
        servers = result.json()['servers']
        self.assertEqual(servers[0]['models'], ['qwen-local'])
        self.assertTrue(servers[0]['reachable'])
        self.assertFalse(servers[1]['reachable'])
        self.assertEqual({str(r.url) for r in calls}, {'http://127.0.0.1:11434/api/tags', 'http://127.0.0.1:1234/v1/models'})
        self.assertTrue(all(r.method == 'GET' and r.content == b'' for r in calls))

    def test_discovery_rejects_wrong_response_and_nonlocal_origin(self):
        client_factory = httpx.Client
        with patch('repolens.models.httpx.Client', side_effect=lambda **kw: client_factory(**kw, transport=httpx.MockTransport(lambda req: httpx.Response(200, json={'status': 'not a model API'})))):
            result = self.client.post('/api/models/discover', json={}).json()
            self.assertTrue(all(not s['reachable'] for s in result['servers']))
        with patch('repolens.models.discover_local') as detect:
            self.assertEqual(self.client.post('/api/models/discover', json={}, headers={'Origin': 'https://example.invalid'}).status_code, 403)
            detect.assert_not_called()

    def test_discovery_limits_response_and_validates_ids(self):
        client_factory = httpx.Client
        with patch('repolens.models.httpx.Client', side_effect=lambda **kw: client_factory(**kw, transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b'x'*(1024*1024+1))))):
            with self.assertRaises(ValueError):
                models.model_list('ollama', 'http://localhost:11434')
        with patch('repolens.models.httpx.Client', side_effect=lambda **kw: client_factory(**kw, transport=httpx.MockTransport(lambda req: httpx.Response(200, json={'data':[{'id':'local-'+str(i)} for i in range(250)]})))):
            self.assertEqual(len(models.model_list('openai', 'http://localhost:1234')), 200)

    def test_symbols_exact_snapshot_ranges_and_exclusions(self):
        folder = self.root / 'repo'; folder.mkdir()
        (folder / 'sub').mkdir()
        body = 'class Container:\n    @staticmethod\n    def run():\n        raise RuntimeError("never execute")\n\nasync def run():\n    return 2\n'
        (folder / 'sub' / 'app.py').write_bytes(body.encode())
        (folder / '.gitignore').write_text('hidden.py\n')
        (folder / 'hidden.py').write_text('def run_hidden(): pass\n')
        (folder / 'other.ts').write_text('function run() {}\n')
        # Quoted absolute paths are accepted; no native dialog or shell execution.
        project = self.client.post('/api/projects', json={'kind':'local','source':'"'+str(folder)+'"'}).json()
        pid = project['id']
        with patch('repolens.models.model_list') as model:
            r = self.client.get(f'/api/projects/{pid}/symbols',params={'query':'RUN'})
            model.assert_not_called()
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['revision'], project['revision'])
        self.assertEqual(r.json()['symbols'], [
            {'path':'sub/app.py','name':'Container.run','start':2,'end':4},
            {'path':'sub/app.py','name':'run','start':6,'end':7},
        ])
        (folder / 'sub' / 'app.py').write_text('def changed(): pass\n')
        self.assertEqual(self.client.get(f'/api/projects/{pid}/symbols',params={'query':'run'}).json()['symbols'],r.json()['symbols'])
        self.assertEqual(self.client.get(f'/api/projects/{pid}/symbols',params={'query':'hidden'}).json()['symbols'],[])
        self.assertEqual(self.client.get(f'/api/projects/{pid}/symbols',params={'query':'x'*129}).status_code,422)

    def test_symbol_result_limit(self):
        folder = self.root / 'repo'; folder.mkdir()
        (folder / 'many.py').write_text(''.join(f'def symbol_{i}(): pass\n' for i in range(130)))
        pid = self.client.post('/api/projects',json={'kind':'local','source':str(folder)}).json()['id']
        result = self.client.get(f'/api/projects/{pid}/symbols').json()
        self.assertTrue(result['truncated'])
        self.assertEqual(len(result['symbols']),100)

    def test_stale_evidence_cannot_open_or_reach_model(self):
        p = self.demo()
        pid,revision = p['id'],p['revision']
        search = self.client.post(f'/api/projects/{pid}/search',json={'query':'TaskStore'}).json()
        self.assertEqual(search['revision'],revision)
        source = search['sources'][0]
        self.assertEqual(self.client.get(f'/api/projects/{pid}/file',params={'path':source['path'],'revision':revision}).status_code,200)
        with patch('repolens.models.generate', return_value='Answer [1]'):
            answer = self.client.post(f'/api/projects/{pid}/chat',json={'question':'TaskStore','model':'qwen','revision':revision}).json()
            self.assertEqual(answer['revision'],revision)
        new = self.client.post(f'/api/projects/{pid}/reindex',json={}).json()
        self.assertNotEqual(new['revision'],revision)
        self.assertEqual(self.client.get(f'/api/projects/{pid}/file',params={'path':source['path'],'revision':revision}).status_code,409)
        with patch('repolens.models.generate') as generate:
            r=self.client.post(f'/api/projects/{pid}/chat',json={'question':'TaskStore','model':'qwen','revision':revision,'selected_keys':[source['key']]})
            self.assertEqual(r.status_code,409)
            generate.assert_not_called()
        with patch('repolens.models.generate_stream') as stream:
            r=self.client.post(f'/api/projects/{pid}/chat/stream',json={'question':'TaskStore','model':'qwen','revision':revision})
            self.assertEqual(r.status_code,409)
            stream.assert_not_called()

if __name__ == '__main__':
    unittest.main()
