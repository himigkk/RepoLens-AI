import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from repolens.main import create_app
from repolens.indexer import allowed,archive_files,github_slug,local_files
from repolens.models import validated_endpoint,generate,model_list

class RepoLensTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.client=TestClient(create_app(self.root/'index.sqlite3'))
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.temp.cleanup()
    def demo(self):
        r=self.client.post('/api/projects',json={'kind':'demo'})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()['id']
    def test_demo_index_search_citations(self):
        pid=self.demo()
        files=self.client.get(f'/api/projects/{pid}/files').json()
        self.assertIn('store.py',[f['path'] for f in files])
        with patch('repolens.models.generate',return_value='TaskStore stores tasks. [1]') as llm:
            response=self.client.post(f'/api/projects/{pid}/chat',json={'question':'TaskStore','model':'qwen-local'})
            self.assertEqual(response.status_code,200,response.text)
            data=response.json()
            self.assertTrue(data['sources'])
            self.assertIn('[1]',data['answer'])
            self.assertIn('TaskStore',llm.call_args.args[3][1]['content'])
            for citation in data['sources']:
                f=self.client.get(f'/api/projects/{pid}/file',params={'path':citation['path']}).json()
                self.assertGreaterEqual(citation['start'],1)
                self.assertLessEqual(citation['end'],f['lines'])
    def test_static_review_and_all_modes(self):
        pid=self.demo()
        report=self.client.get(f'/api/projects/{pid}/report').json()
        self.assertEqual(report['files'],3)
        self.assertTrue(any('Mutable default' in f['message'] for f in report['findings']))
        with patch('repolens.models.generate',return_value='Analysis [1]') as mocked:
            for mode in ('architecture','review','documentation'):
                self.assertEqual(self.client.post(f'/api/projects/{pid}/chat',json={'question':'Analyze','model':'qwen','mode':mode}).status_code,200)
            self.assertEqual(mocked.call_count,3)
    def test_local_read_only_and_reindex(self):
        folder=self.root/'project'; folder.mkdir()
        (folder/'app.py').write_text('raise RuntimeError("never execute")\n')
        (folder/'.env').write_text('SECRET=dont-index')
        (folder/'credentials.json').write_text('{"password":"secret"}')
        (folder/'node_modules').mkdir(); (folder/'node_modules'/'lib.js').write_text('ignored')
        outside=self.root/'outside.py'; outside.write_text('private')
        try: (folder/'link.py').symlink_to(outside)
        except OSError: pass
        result=self.client.post('/api/projects',json={'kind':'local','source':str(folder)})
        self.assertEqual(result.status_code,200,result.text)
        pid=result.json()['id']
        self.assertEqual(result.json()['file_count'],1)
        self.assertIn('never execute',(folder/'app.py').read_text())
        self.assertEqual(self.client.get(f'/api/projects/{pid}/file',params={'path':'../outside.py'}).status_code,404)
        (folder/'app.py').write_text('print("updated")\n')
        self.assertEqual(self.client.post(f'/api/projects/{pid}/reindex',json={}).status_code,200)
        self.assertIn('updated',self.client.get(f'/api/projects/{pid}/file',params={'path':'app.py'}).json()['content'])
        (folder/'app.py').unlink()
        self.assertEqual(self.client.post(f'/api/projects/{pid}/reindex',json={}).status_code,400)
        self.assertIn('updated',self.client.get(f'/api/projects/{pid}/file',params={'path':'app.py'}).json()['content'])
        self.assertEqual(self.client.delete(f'/api/projects/{pid}',headers={'X-RepoLens-Client':'1'}).status_code,200)
        self.assertEqual(self.client.get('/api/projects').json(),[])
    def test_github_archive_and_traversal(self):
        data=io.BytesIO()
        with zipfile.ZipFile(data,'w') as z:
            z.writestr('repo-main/main.py','print("hello")')
            z.writestr('repo-main/../escape.py','bad')
            z.writestr('repo-main/.env','secret')
            z.writestr('repo-main/secrets/values.json','secret')
            link=zipfile.ZipInfo('repo-main/link.py'); link.create_system=3;link.external_attr=0o120777<<16
            z.writestr(link,'../some.py')
        self.assertEqual(list(archive_files(data.getvalue())),[('main.py','print("hello")')])
        self.assertEqual(github_slug('https://github.com/acme/demo.git'),'acme/demo')
        for s in ('https://evil.test/repo','https://github.com/acme/../','https://github.com/acme/repo?x=1'):
            with self.assertRaises(ValueError): github_slug(s)
        with patch('repolens.main.github_files',return_value=iter([('main.py','print(1)')])):
            r=self.client.post('/api/projects',json={'kind':'github','source':'https://github.com/acme/demo'})
            self.assertEqual(r.status_code,200,r.text)
    def test_no_external_model_endpoints(self):
        for value in ('https://api.openai.com/v1','http://192.168.1.1:1234','http://localhost:1234@evil.test','http://localhost:1234/other','http://localhost:1234?v=1'):
            with self.assertRaises(ValueError): validated_endpoint(value)
        self.assertEqual(validated_endpoint('http://localhost:1234/v1'),'http://127.0.0.1:1234')
        pid=self.demo()
        self.assertEqual(self.client.post(f'/api/projects/{pid}/chat',json={'question':'ask','endpoint':'https://api.openai.com/v1','model':'x'}).status_code,400)
    def test_block_explicit_cloud_model_ids(self):
        with self.assertRaises(ValueError):
            generate('ollama','http://localhost:11434','qwen:cloud',[])
        with self.assertRaises(ValueError):
            generate('openai','http://localhost:1234','example-cloud',[])
    def test_origin_guard(self):
        self.assertEqual(self.client.get('/api/projects',headers={'Host':'evil.test'}).status_code,403)
        self.assertEqual(self.client.post('/api/projects',json={'kind':'demo'},headers={'Origin':'https://evil.test'}).status_code,403)
        self.assertEqual(self.client.post('/api/projects',data={'kind':'demo'}).status_code,403)
    def test_llm_protocols(self):
        urls=[]
        def handler(request):
            urls.append(str(request.url))
            if request.url.path=='/api/tags': return httpx.Response(200,json={'models':[{'name':'qwen'}]})
            if request.url.path=='/v1/models': return httpx.Response(200,json={'data':[{'id':'qwen'}]})
            if request.url.path=='/api/chat': return httpx.Response(200,json={'message':{'content':'ollama response'}})
            return httpx.Response(200,json={'choices':[{'message':{'content':'openai response'}}]})
        client=httpx.Client(transport=httpx.MockTransport(handler))
        with patch('repolens.models.httpx.Client',return_value=client):
            self.assertEqual(model_list('ollama','http://localhost:11434'),['qwen'])
        with patch('repolens.models.httpx.Client',return_value=httpx.Client(transport=httpx.MockTransport(handler))):
            self.assertEqual(model_list('openai','http://localhost:1234/v1'),['qwen'])
        for provider in ('ollama','openai'):
            with patch('repolens.models.httpx.Client',return_value=httpx.Client(transport=httpx.MockTransport(handler))):
                self.assertEqual(generate(provider,'http://127.0.0.1:1234','qwen',[{'role':'user','content':'hello'}]),provider+' response')
        self.assertTrue(all('127.0.0.1' in x for x in urls))

if __name__=='__main__': unittest.main()
