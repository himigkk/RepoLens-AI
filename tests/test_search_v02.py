import json
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager, closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from repolens import models
from repolens.evidence import budget_sources, source_chunks, citation_validation
from repolens.main import create_app
from repolens.store import Store


@contextmanager
def local_model(*, blocked=False, bad_vectors=False):
    """Actual loopback HTTP mock implementing both supported protocols."""
    received = []
    waiting = threading.Event()
    release = threading.Event()

    def vector(text):
        text = text.lower()
        if 'database' in text or 'хранилище' in text:
            return [3.0, 0.0, 0.0]
        if 'banana' in text:
            return [0.0, 2.0, 0.0]
        return [0.0, 0.0, 1.0]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send_json(self, value, content_type='application/json'):
            raw = json.dumps(value, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            received.append((self.path, payload))
            if self.path in ('/api/embed', '/v1/embeddings'):
                if blocked:
                    waiting.set()
                    release.wait(5)
                vectors = [[0.0, 0.0, 0.0] for _ in payload['input']] if bad_vectors else [vector(t) for t in payload['input']]
                if self.path == '/api/embed':
                    self.send_json({'embeddings': vectors})
                else:
                    self.send_json({'data': [{'index': i, 'embedding': v} for i,v in reversed(list(enumerate(vectors)))]})
            elif self.path == '/api/chat':
                if payload['stream']:
                    raw = b'{"message":{"content":"Local "},"done":false}\n{"message":{"content":"answer [1] [99]"},"done":true}\n'
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/x-ndjson')
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                else:
                    self.send_json({'message': {'content': 'Local answer [1] [99]'}})
            elif self.path == '/v1/chat/completions':
                self.send_json({'choices':[{'message':{'content':'Local answer [1]'}}]})
            else:
                self.send_error(404)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}', received, waiting, release
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


class EvidenceSearchV02Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / 'index.sqlite3'
        self.folder = self.root / 'project'
        self.folder.mkdir()
        (self.folder / 'storage.py').write_text('def database():\n    return "database"\n', encoding='utf-8')
        (self.folder / 'other.py').write_text('def snack():\n    return "banana"\n', encoding='utf-8')
        self.app = create_app(self.db)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.temp.cleanup()

    def request(self):
        return {'kind':'local','source':str(self.folder)}

    def import_project(self):
        r = self.client.post('/api/projects', json=self.request())
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()['id']

    def status(self, pid, config):
        return self.client.get(f'/api/projects/{pid}/embeddings',params=config).json()

    def wait_state(self, pid, config, expected):
        for _ in range(160):
            status = self.status(pid, config)
            if status.get('state') in expected:
                return status
            time.sleep(.025)
        self.fail(f'Unexpected embedding state {status}')

    def test_preview_stale_check_and_secret_exclusion(self):
        marker = 'synthetic-credential-value-test-12345'
        (self.folder / 'config.json').write_text(json.dumps({'api_key':marker}),encoding='utf-8')
        (self.folder / '.gitignore').write_text('ignored.py\n')
        (self.folder / 'ignored.py').write_text('def hidden(): pass\n')
        preview = self.client.post('/api/projects/preview',json=self.request())
        self.assertEqual(preview.status_code,200,preview.text)
        first = preview.json()
        self.assertEqual(first['file_count'],2)
        self.assertGreaterEqual(first['excluded_count'],2)
        self.assertNotIn(marker, preview.text)
        self.assertNotIn('return "database"', preview.text)
        (self.folder / 'storage.py').write_text('def database():\n    return "database updated"\n')
        stale = self.client.post('/api/projects',json={**self.request(),'preview_key':first['preview_key']})
        self.assertEqual(stale.status_code,409)
        next_preview=self.client.post('/api/projects/preview',json=self.request()).json()
        accepted=self.client.post('/api/projects',json={**self.request(),'preview_key':next_preview['preview_key']})
        self.assertEqual(accepted.status_code,200,accepted.text)
        project=accepted.json()
        self.assertEqual(project['excluded_count'], next_preview['excluded_count'])
        self.assertNotIn(marker, accepted.text)
        pid=project['id']
        self.assertEqual(self.client.get(f'/api/projects/{pid}/file',params={'path':'config.json'}).status_code,404)
        self.assertGreaterEqual(self.client.get(f'/api/projects/{pid}/report').json()['excluded_count'],2)
        with closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM files WHERE content LIKE ?',('%'+marker+'%',)).fetchone()[0],0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM search WHERE body LIKE ?',('%'+marker+'%',)).fetchone()[0],0)

    def test_real_loopback_embedding_build_semantic_search_selection_and_stream(self):
        pid=self.import_project()
        with local_model() as (endpoint, received, _, _):
            config={'provider':'ollama','endpoint':endpoint,'model':'embed-local'}
            before=self.client.post(f'/api/projects/{pid}/search',json={'query':'хранилище','embedding':config}).json()
            self.assertEqual(before['strategy'],'none')
            self.assertEqual(received, [])
            start=self.client.post(f'/api/projects/{pid}/embeddings',json=config)
            self.assertEqual(start.status_code,200,start.text)
            status=self.wait_state(pid,config,{'ready','error'})
            self.assertEqual(status['state'],'ready',status)
            self.assertEqual(status['done'],status['total'])
            search=self.client.post(f'/api/projects/{pid}/search',json={'query':'хранилище','embedding':config})
            self.assertEqual(search.status_code,200,search.text)
            result=search.json()
            self.assertEqual(result['strategy'],'semantic')
            self.assertEqual(result['sources'][0]['path'],'storage.py')
            self.assertEqual(result['sources'][0]['symbol'],'database')
            key=result['sources'][0]['key']
            # Deliberately do not use the semantic model again for a selected-context chat.
            chat={'provider':'ollama','endpoint':endpoint,'model':'chat-local','question':'Tell me about this.',
                  'embedding':config,'selected_keys':[key],'history':[{'role':'user','content':'Previous question'}]}
            response=self.client.post(f'/api/projects/{pid}/chat',json=chat)
            self.assertEqual(response.status_code,200,response.text)
            data=response.json()
            self.assertEqual(data['strategy'],'selected')
            self.assertEqual(data['invalid_citations'],[99])
            self.assertEqual(data['citation_status'],'invalid')
            self.assertEqual(data['sources'][0]['excerpt'],result['sources'][0]['excerpt'])
            model_payload=[p for path,p in received if path=='/api/chat'][-1]
            self.assertIn('Previous question',json.dumps(model_payload))
            self.assertIn('database',json.dumps(model_payload))
            self.assertNotIn('banana',json.dumps(model_payload))
            self.assertNotIn('other.py',json.dumps(model_payload))
            stream=self.client.post(f'/api/projects/{pid}/chat/stream',json=chat)
            self.assertEqual(stream.status_code,200,stream.text)
            events=[json.loads(line) for line in stream.text.splitlines()]
            self.assertEqual([x['type'] for x in events],['sources','delta','delta','done'])
            self.assertEqual(events[-1]['invalid_citations'],[99])
            self.assertEqual(events[0]['sources'],data['sources'])
            self.assertEqual(''.join(x['text'] for x in events if x['type']=='delta'),'Local answer [1] [99]')
            # Explicitly empty evidence does not make a local model request.
            count=len(received)
            empty=self.client.post(f'/api/projects/{pid}/chat',json={**chat,'selected_keys':[]})
            self.assertEqual(empty.json()['sources'],[])
            self.assertEqual(len(received),count)

    def test_embedding_cache_reindex_and_stale_selection(self):
        pid=self.import_project()
        with local_model() as (endpoint, received, _, _):
            config={'provider':'openai','endpoint':endpoint,'model':'embed-local'}
            self.assertEqual(self.client.post(f'/api/projects/{pid}/embeddings',json=config).status_code,200)
            status=self.wait_state(pid,config,{'ready','error'})
            self.assertEqual(status['state'],'ready',status)
            base_count=sum(len(p['input']) for path,p in received if path=='/v1/embeddings')
            search=self.client.post(f'/api/projects/{pid}/search',json={'query':'database','embedding':config}).json()
            key=search['sources'][0]['key']
            self.assertEqual(search['sources'][0]['path'],'storage.py')
            (self.folder/'storage.py').write_text('def database():\n    return "database changed"\n')
            self.assertEqual(self.client.post(f'/api/projects/{pid}/reindex',json={}).status_code,200)
            after=self.status(pid,config)
            self.assertEqual(after['state'],'idle')
            self.assertEqual(after['done'],1) # other.py unchanged
            self.assertEqual(after['total'],2)
            selected=self.client.post(f'/api/projects/{pid}/chat',json={'provider':'openai','endpoint':endpoint,'model':'chat-local',
                'question':'x','selected_keys':[key]})
            self.assertEqual(selected.status_code,409)
            prior=sum(len(p['input']) for path,p in received if path=='/v1/embeddings')
            self.assertGreaterEqual(prior,base_count)
            self.assertEqual(self.client.post(f'/api/projects/{pid}/embeddings',json=config).status_code,200)
            self.assertEqual(self.wait_state(pid,config,{'ready','error'})['state'],'ready')
            self.assertEqual(sum(len(p['input']) for path,p in received if path=='/v1/embeddings')-prior,1)
            self.assertEqual(self.status(pid,{**config,'model':'another-local'})['state'],'idle')

    def test_cancel_does_not_store_in_flight_vectors(self):
        pid=self.import_project()
        with local_model(blocked=True) as (endpoint, received, waiting, release):
            config={'provider':'ollama','endpoint':endpoint,'model':'embed-local'}
            self.assertEqual(self.client.post(f'/api/projects/{pid}/embeddings',json=config).status_code,200)
            self.assertTrue(waiting.wait(3))
            stopped=self.client.delete(f'/api/projects/{pid}/embeddings',headers={'X-RepoLens-Client':'1'})
            self.assertEqual(stopped.json()['state'],'cancelled')
            release.set()
            job=self.app.state.embedding_jobs.jobs[pid]
            job.thread.join(timeout=3)
            self.assertFalse(job.thread.is_alive())
            self.assertEqual(self.status(pid,config)['done'],0)
            self.assertEqual(len(received),1)

    def test_zero_vectors_and_outside_endpoints(self):
        pid=self.import_project()
        self.assertEqual(self.client.post(f'/api/projects/{pid}/embeddings',json={'provider':'openai','endpoint':'https://api.openai.com/v1','model':'embed'}).status_code,400)
        self.assertEqual(self.client.post(f'/api/projects/{pid}/search',json={'query':'database','embedding':{'provider':'ollama','endpoint':'http://localhost:11434','model':'model:cloud'}}).status_code,400)
        with local_model(bad_vectors=True) as (endpoint,_,_,_):
            config={'provider':'ollama','endpoint':endpoint,'model':'embed-local'}
            self.assertEqual(self.client.post(f'/api/projects/{pid}/embeddings',json=config).status_code,200)
            status=self.wait_state(pid,config,{'ready','error'})
            self.assertEqual(status['state'],'error')
            self.assertEqual(status['done'],0)
            self.assertIn('zero',status['error'])

    def test_no_evidence_no_model_request_needed(self):
        pid=self.import_project()
        with local_model() as (endpoint, received, _, _):
            result=self.client.post(f'/api/projects/{pid}/chat',json={'provider':'ollama','endpoint':endpoint,'model':'local',
                'question':'unicorn_nonexistent_random_99999'})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()['sources'],[])
            self.assertEqual(result.json()['strategy'],'none')
            self.assertEqual(received,[])

    def test_legacy_migration_requires_privacy_reindex(self):
        legacy=self.root/'legacy.sqlite3'
        with closing(sqlite3.connect(legacy)) as db, db:
            db.executescript("""
                CREATE TABLE projects(id INTEGER PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL,source TEXT NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE files(id INTEGER PRIMARY KEY,project_id INTEGER NOT NULL,path TEXT NOT NULL,content TEXT NOT NULL,lines INTEGER NOT NULL,UNIQUE(project_id,path));
                CREATE VIRTUAL TABLE search USING fts5(project_id UNINDEXED,path,start UNINDEXED,end UNINDEXED,body,tokenize='unicode61');
            """)
            db.execute("INSERT INTO projects(id,name,kind,source) VALUES(1,'old','local',?)",(str(self.folder),))
            sensitive='legacy-synthetic-content-1234567'
            db.execute("INSERT INTO files(project_id,path,content,lines) VALUES(1,'old.json',?,1)",(sensitive,))
            db.execute("INSERT INTO search(project_id,path,start,end,body) VALUES(1,'old.json',1,1,?)",(sensitive,))
        with TestClient(create_app(legacy)) as client:
            project=client.get('/api/projects').json()[0]
            self.assertTrue(project['needs_reindex'])
            self.assertEqual(project['file_count'],0)
            self.assertEqual(client.get('/api/projects/1/file',params={'path':'old.json'}).status_code,409)
            self.assertEqual(client.post('/api/projects/1/search',json={'query':sensitive}).status_code,409)
            self.assertEqual(client.get('/api/projects/1/report').status_code,409)
            with closing(sqlite3.connect(legacy)) as db, db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM files').fetchone()[0],0)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM search').fetchone()[0],0)
            r=client.post('/api/projects/1/reindex',json={})
            self.assertEqual(r.status_code,200,r.text)
            self.assertFalse(r.json()['needs_reindex'])
            self.assertEqual(client.get('/api/projects/1/files').status_code,200)
            self.assertEqual(client.get('/api/projects/1/file',params={'path':'old.json'}).status_code,404)

    def test_legacy_credential_shaped_metadata_is_not_exposed(self):
        legacy=self.root/'legacy-metadata.sqlite3'
        credential='ghp_'+'a'*36
        with closing(sqlite3.connect(legacy)) as db, db:
            db.executescript("""
                CREATE TABLE projects(id INTEGER PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL,source TEXT NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE files(id INTEGER PRIMARY KEY,project_id INTEGER NOT NULL,path TEXT NOT NULL,content TEXT NOT NULL,lines INTEGER NOT NULL,UNIQUE(project_id,path));
                CREATE VIRTUAL TABLE search USING fts5(project_id UNINDEXED,path,start UNINDEXED,end UNINDEXED,body,tokenize='unicode61');
            """)
            db.execute("INSERT INTO projects(id,name,kind,source) VALUES(1,?,'local',?)",(credential,str(self.root/credential)))
        with TestClient(create_app(legacy)) as client:
            response=client.get('/api/projects')
            self.assertNotIn(credential,response.text)
            self.assertTrue(response.json()[0]['needs_reindex'])
            self.assertEqual(response.json()[0]['source'],'')
            self.assertEqual(client.post('/api/projects/1/reindex',json={}).status_code,400)
            rejected=client.post('/api/projects/preview',json={'kind':'local','source':str(self.root/credential)})
            self.assertEqual(rejected.status_code,400)
            self.assertNotIn(credential,rejected.text)

    def test_symbol_boundaries_and_budget(self):
        text='class Container:\n    def first(self):\n        return 1\n\n    @staticmethod\n    def second():\n        return 2\n'
        rows=list(source_chunks('sample.py',text))
        self.assertTrue(any(r['symbol']=='Container.first' and r['start']==2 for r in rows))
        self.assertTrue(any(r['symbol']=='Container.second' and r['start']==5 for r in rows))
        self.assertTrue(any(r['symbol']=='Container' for r in rows))
        self.assertEqual(len({r['key'] for r in rows}),len(rows))
        self.assertEqual(rows,list(source_chunks('sample.py',text)))
        huge=list(source_chunks('large.ts','x'*50000+'\n'))[0]
        sources=budget_sources([huge])
        self.assertTrue(sources[0]['truncated'])
        self.assertEqual(sources[0]['start'],1)
        self.assertEqual(sources[0]['end'],1)
        self.assertLessEqual(len(sources[0]['excerpt'].encode()),6000)
        self.assertEqual(citation_validation('[1] [99, 2] [1-100]',sources)['invalid_citations'],[2,99,100])

    def test_endpoint_and_vector_validation(self):
        with local_model() as (endpoint, _, _, _):
            self.assertEqual(models.embed('openai', endpoint+'/v1','embed-local',['database','banana']),
                             [[1.0,0.0,0.0],[0.0,1.0,0.0]])
            self.assertEqual(models.embed('ollama',endpoint,'embed-local',['database']),[[1.0,0.0,0.0]])
        for vector in ([0,0],[float('nan'),1],[True,1],[],['1'],[float('inf'),1]):
            with self.assertRaises(ValueError):
                models.normalize_vector(vector)


if __name__ == '__main__':
    unittest.main()
