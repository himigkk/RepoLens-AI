"""Transactional, local-only index and normalized embedding cache."""
from __future__ import annotations

import json
import math
import re
import sqlite3
import struct
import uuid
from contextlib import contextmanager
from pathlib import Path

from .evidence import source_chunks, python_symbols
from .indexer import bounded
from .review import summarize
from .privacy import contains_secret

STOP_WORDS = set('a an the and or of in on for to from it is are be was were what which how does do can could should would please according answer cite number sentence source code repository project file about explain describe where when why this that these those your me i as by with и в на из для о об как что где почему какой какая какие это этот эта по с у за к про можно ли'.split())
MAX_INDEX_CHUNKS = 60_000
MAX_EMBED_CHUNKS = 15_000
MAX_MODEL_CACHE_BYTES = 128 * 1024 * 1024
MAX_PROJECT_VECTOR_BYTES = 256 * 1024 * 1024


def _json(value, default):
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return default


def query_tokens(query: str) -> list[str]:
    parts = re.findall(r'[^\W_]+(?:_[^\W_]+)*', query, re.UNICODE)
    tokens = []
    for part in parts:
        tokens.append(part.lower())
        expanded = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', part.replace('_', ' '))
        tokens.extend(expanded.lower().split())
    return list(dict.fromkeys(t for t in tokens if len(t) > 1 and t not in STOP_WORDS))[:32]


def _blob(vector: list[float]) -> bytes:
    return struct.pack(f'<{len(vector)}f', *vector)


def _unpack(data: bytes, dimension: int) -> tuple[float, ...]:
    if not 1 <= dimension <= 8192 or len(data) != 4 * dimension:
        raise ValueError('Stored embedding vector has an invalid dimension.')
    return struct.unpack(f'<{dimension}f', data)


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA secure_delete=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def _initialize(self):
        legacy = False
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            project_exists = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='projects'").fetchone())
            if project_exists:
                columns = {r['name'] for r in db.execute('PRAGMA table_info(projects)')}
                search_cols = {r['name'] for r in db.execute('PRAGMA table_info(search)')}
                legacy = 'revision' not in columns or 'key' not in search_cols
            db.execute("""CREATE TABLE IF NOT EXISTS projects(
                id INTEGER PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL,source TEXT NOT NULL,
                created TEXT DEFAULT CURRENT_TIMESTAMP,revision TEXT NOT NULL DEFAULT '',
                needs_reindex INTEGER NOT NULL DEFAULT 0,excluded_count INTEGER NOT NULL DEFAULT 0,
                excluded_json TEXT NOT NULL DEFAULT '[]',warnings_json TEXT NOT NULL DEFAULT '[]')""")
            columns = {r['name'] for r in db.execute('PRAGMA table_info(projects)')}
            for name, definition in (
                ('revision', "TEXT NOT NULL DEFAULT ''"),
                ('needs_reindex', 'INTEGER NOT NULL DEFAULT 0'),
                ('excluded_count', 'INTEGER NOT NULL DEFAULT 0'),
                ('excluded_json', "TEXT NOT NULL DEFAULT '[]'"),
                ('warnings_json', "TEXT NOT NULL DEFAULT '[]'"),
            ):
                if name not in columns:
                    db.execute(f'ALTER TABLE projects ADD COLUMN {name} {definition}')
            db.execute("""CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                path TEXT NOT NULL,content TEXT NOT NULL,lines INTEGER NOT NULL,UNIQUE(project_id,path))""")
            if legacy:
                # Earlier versions did not have content-based secret filtering. Do
                # not expose that index. Retain the project path/name so the user
                # can explicitly rescan with the new safety policy.
                db.execute('DROP TABLE IF EXISTS search')
                db.execute('DELETE FROM files')
                db.execute('DROP TABLE IF EXISTS vectors')
                db.execute("UPDATE projects SET needs_reindex=1,revision='',excluded_count=0,excluded_json='[]',warnings_json=?",
                           (json.dumps(['Index from v0.1 was removed; reindex to apply the new ignore and secret-filter rules.']),))
                for row in db.execute('SELECT id,name,source FROM projects').fetchall():
                    if contains_secret(row['source']) or contains_secret(row['name']):
                        db.execute("UPDATE projects SET name='Redacted project',source='',warnings_json=? WHERE id=?",
                                   (json.dumps(['Previous project metadata contained credential-like text. Remove this record and import the project again from a safe path.']),row['id']))
            db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
                project_id UNINDEXED,path,start UNINDEXED,end UNINDEXED,body,key UNINDEXED,symbol,
                tokenize='unicode61')""")
            db.execute("""CREATE TABLE IF NOT EXISTS vectors(
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                model_key TEXT NOT NULL,chunk_key TEXT NOT NULL,dimension INTEGER NOT NULL,
                data BLOB NOT NULL,PRIMARY KEY(project_id,model_key,chunk_key))""")
            db.execute("PRAGMA user_version=2")
        if legacy:
            # Remove accessible legacy rows and compact free pages. This is best
            # effort and not a promise of forensic disk erasure or backup cleanup.
            with self.connect() as db:
                mode = db.execute('PRAGMA journal_mode').fetchone()[0]
                if mode.lower() == 'wal':
                    db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                try:
                    db.execute('VACUUM')
                except sqlite3.OperationalError:
                    pass

    @staticmethod
    def _project_dict(row):
        if row is None:
            return None
        result = dict(row)
        result['needs_reindex'] = bool(result['needs_reindex'])
        result['excluded'] = _json(result.pop('excluded_json'), [])
        result['warnings'] = _json(result.pop('warnings_json'), [])
        return result

    def ingest(self, name, kind, source, files, project_id=None, report=None):
        report = report if report is not None else {}
        if contains_secret(name) or contains_secret(source):
            raise ValueError('Project metadata appears to contain credential-like text. Use a safe path or URL.')
        # A reindex is a single SQLite transaction; errors preserve the old snapshot.
        revision = uuid.uuid4().hex
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if project_id is None:
                project_id = db.execute('INSERT INTO projects(name,kind,source,revision) VALUES(?,?,?,?)',
                                        (name, kind, source, revision)).lastrowid
            elif not db.execute('SELECT 1 FROM projects WHERE id=?', (project_id,)).fetchone():
                raise ValueError('Project not found.')
            else:
                db.execute('DELETE FROM search WHERE project_id=?', (project_id,))
                db.execute('DELETE FROM files WHERE project_id=?', (project_id,))
            count = chunks_count = 0
            for path, body in bounded(files):
                db.execute('INSERT INTO files(project_id,path,content,lines) VALUES(?,?,?,?)',
                           (project_id, path, body, len(body.splitlines())))
                for chunk in source_chunks(path, body):
                    chunks_count += 1
                    if chunks_count > MAX_INDEX_CHUNKS:
                        raise ValueError('Repository exceeds the source-chunk indexing limit. Select a smaller directory.')
                    db.execute('INSERT INTO search(project_id,path,start,end,body,key,symbol) VALUES(?,?,?,?,?,?,?)',
                               (project_id,path,chunk['start'],chunk['end'],chunk['body'],chunk['key'],chunk['symbol']))
                count += 1
            if not count:
                raise ValueError('No supported source files found.')
            db.execute('''UPDATE projects SET revision=?,needs_reindex=0,excluded_count=?,excluded_json=?,warnings_json=? WHERE id=?''',
                       (revision, int(report.get('excluded_count', 0)),
                        json.dumps(report.get('excluded', [])[:200], ensure_ascii=False),
                        json.dumps(report.get('warnings', [])[:100], ensure_ascii=False), project_id))
            # Only keep vectors for exact unchanged chunks, including path and line range.
            db.execute('DELETE FROM vectors WHERE project_id=? AND chunk_key NOT IN (SELECT key FROM search WHERE project_id=?)',
                       (project_id, project_id))
        return self.project(project_id)

    def projects(self):
        with self.connect() as db:
            return [self._project_dict(r) for r in db.execute('SELECT p.*,COUNT(f.id) AS file_count FROM projects p LEFT JOIN files f ON p.id=f.project_id GROUP BY p.id ORDER BY p.id DESC')]

    def project(self, pid):
        with self.connect() as db:
            row = db.execute('SELECT p.*,COUNT(f.id) AS file_count FROM projects p LEFT JOIN files f ON p.id=f.project_id WHERE p.id=? GROUP BY p.id', (pid,)).fetchone()
            return self._project_dict(row)

    def comparison_snapshot(self, pid: int, expected_revision: str | None = None):
        """Read a consistent, already screened snapshot. Never consult live paths."""
        from .change_guard import Snapshot
        with self.connect() as db:
            db.execute('BEGIN')
            row=db.execute('SELECT * FROM projects WHERE id=?',(pid,)).fetchone()
            if row is None or row['needs_reindex']:
                raise ValueError('Select a ready indexed snapshot.')
            if expected_revision is not None and row['revision']!=expected_revision:
                raise ValueError('Project index changed. Compare again.')
            files={r['path']:r['content'] for r in db.execute('SELECT path,content FROM files WHERE project_id=? ORDER BY path',(pid,))}
            return Snapshot(files,row['name'],row['excluded_count'],_json(row['excluded_json'],[]),row['revision'])

    def files(self, pid):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT path,lines FROM files WHERE project_id=? ORDER BY path', (pid,))]

    def file(self, pid, path):
        with self.connect() as db:
            row = db.execute('SELECT path,content,lines FROM files WHERE project_id=? AND path=?', (pid, path)).fetchone()
            return dict(row) if row else None

    def symbols(self, pid, query, limit=100):
        """Python declarations from the screened snapshot, never the live filesystem."""
        matches = []
        needle = query.casefold()
        with self.connect() as db:
            rows = db.execute("SELECT path,content FROM files WHERE project_id=? AND lower(path) LIKE '%.py' ORDER BY path", (pid,))
            for row in rows:
                for start, end, name in python_symbols(row['path'], row['content']):
                    if needle not in name.casefold():
                        continue
                    matches.append({'path': row['path'], 'name': name, 'start': start, 'end': end})
                    if len(matches) > limit:
                        return {'symbols': matches[:limit], 'truncated': True}
        return {'symbols': matches, 'truncated': False}

    def remove(self, pid):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM search WHERE project_id=?', (pid,))
            db.execute('DELETE FROM projects WHERE id=?', (pid,))

    def revision(self, pid):
        with self.connect() as db:
            row = db.execute('SELECT revision,needs_reindex FROM projects WHERE id=?', (pid,)).fetchone()
            return row['revision'] if row and not row['needs_reindex'] else None

    def chunk_count(self, pid):
        with self.connect() as db:
            return db.execute('SELECT COUNT(*) FROM search WHERE project_id=?', (pid,)).fetchone()[0]

    def all_chunks(self, pid):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT path,start,end,body,key,symbol FROM search WHERE project_id=? ORDER BY path,start,end', (pid,))]

    def chunks_by_keys(self, pid, keys):
        if not keys:
            return []
        marks = ','.join('?' for _ in keys)
        with self.connect() as db:
            rows = {r['key']: dict(r) for r in db.execute(f'SELECT path,start,end,body,key,symbol FROM search WHERE project_id=? AND key IN ({marks})', (pid,*keys))}
        if any(key not in rows for key in keys):
            raise ValueError('Selected evidence is stale or no longer indexed. Search again.')
        return [rows[k] for k in keys]

    def retrieve(self, pid, query, limit=8):
        tokens = query_tokens(query)
        if not tokens:
            return []
        expression = ' OR '.join('"' + x.replace('"', '""') + '"' for x in tokens)
        with self.connect() as db:
            rows = db.execute('SELECT path,start,end,body,key,symbol FROM search WHERE project_id=? AND search MATCH ? ORDER BY bm25(search,0.0,3.0,0.0,0.0,1.0,0.0,4.0) LIMIT ?',
                              (pid, expression, min(max(limit, 1), 100))).fetchall()
            return [dict(r) for r in rows]

    def vector_summary(self, pid, model_key):
        with self.connect() as db:
            rows = db.execute('SELECT COUNT(*) AS n,MIN(dimension) AS lo,MAX(dimension) AS hi FROM vectors WHERE project_id=? AND model_key=?', (pid, model_key)).fetchone()
            total = db.execute('SELECT COUNT(*) FROM search WHERE project_id=?', (pid,)).fetchone()[0]
            count = rows['n']
            dimension = rows['lo'] if rows['lo'] == rows['hi'] else None
            return {'done': count, 'total': total, 'dimension': dimension}

    def cached_keys(self, pid, model_key):
        with self.connect() as db:
            return {r['chunk_key'] for r in db.execute('SELECT chunk_key FROM vectors WHERE project_id=? AND model_key=?', (pid, model_key))}

    def reset_vectors(self, pid, model_key, revision):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            found = db.execute('SELECT revision FROM projects WHERE id=? AND needs_reindex=0', (pid,)).fetchone()
            if found is None or found['revision'] != revision:
                raise ValueError('Project index changed.')
            db.execute('DELETE FROM vectors WHERE project_id=? AND model_key=?', (pid, model_key))

    def save_vectors(self, pid, revision, model_key, pairs):
        """Write only vectors from the exact current snapshot."""
        if not pairs:
            return
        size = len(pairs[0][1])
        if size < 1 or any(len(vector) != size for _, vector in pairs):
            raise ValueError('Embedding dimensions changed during indexing.')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT revision FROM projects WHERE id=? AND needs_reindex=0', (pid,)).fetchone()
            if row is None or row['revision'] != revision:
                raise ValueError('Project index changed during semantic indexing. Start again.')
            total = db.execute('SELECT COUNT(*) FROM search WHERE project_id=?', (pid,)).fetchone()[0]
            if total > MAX_EMBED_CHUNKS or total * size * 4 > MAX_MODEL_CACHE_BYTES:
                raise ValueError('This repository exceeds the local semantic-index limit. Use lexical search or select a smaller directory.')
            cached = db.execute('SELECT MIN(dimension),MAX(dimension) FROM vectors WHERE project_id=? AND model_key=?', (pid, model_key)).fetchone()
            if cached[0] is not None and (cached[0] != size or cached[1] != size):
                raise ValueError('Embedding model dimension changed; cancel and rebuild this semantic index.')
            old_models = [(r[0],r[1]) for r in db.execute('SELECT model_key,SUM(length(data)) FROM vectors WHERE project_id=? AND model_key<>? GROUP BY model_key ORDER BY MIN(rowid)', (pid,model_key))]
            other_bytes = sum(count or 0 for _,count in old_models)
            while old_models and (len(old_models) >= 3 or other_bytes + total * size * 4 > MAX_PROJECT_VECTOR_BYTES):
                obsolete, count = old_models.pop(0)
                db.execute('DELETE FROM vectors WHERE project_id=? AND model_key=?', (pid,obsolete))
                other_bytes -= count or 0
            for key, vector in pairs:
                if not db.execute('SELECT 1 FROM search WHERE project_id=? AND key=?', (pid,key)).fetchone():
                    raise ValueError('Embedding chunk is not in the current repository snapshot.')
                db.execute('INSERT OR REPLACE INTO vectors(project_id,model_key,chunk_key,dimension,data) VALUES(?,?,?,?,?)',
                           (pid, model_key, key, size, _blob(vector)))

    def semantic_rows(self, pid, model_key, vector, limit=30):
        with self.connect() as db:
            # Consistent read snapshot: never mix vectors from one reindex with
            # chunks from another.
            db.execute('BEGIN')
            chunks = {r['key']: dict(r) for r in db.execute('SELECT path,start,end,body,key,symbol FROM search WHERE project_id=?', (pid,))}
            scored = []
            for row in db.execute('SELECT chunk_key,dimension,data FROM vectors WHERE project_id=? AND model_key=?', (pid, model_key)):
                if row['dimension'] != len(vector):
                    raise ValueError('Embedding model dimension changed; rebuild the index.')
                key = row['chunk_key']
                if key not in chunks:
                    continue
                stored = _unpack(row['data'], row['dimension'])
                score = sum(x*y for x,y in zip(vector, stored))
                if math.isfinite(score):
                    scored.append((score, key))
            scored.sort(reverse=True)
            return [chunks[key] for score, key in scored[:limit] if score > 0]

    def report(self, pid):
        # Read one consistent SQLite snapshot, keeping report details bounded.
        with self.connect() as db:
            rows = db.execute('SELECT path,content FROM files WHERE project_id=? ORDER BY path', (pid,))
            report = summarize((r['path'], r['content']) for r in rows)
        project = self.project(pid) or {}
        return {**report, 'excluded_count': project.get('excluded_count', 0),
                'excluded': project.get('excluded', []), 'warnings': project.get('warnings', []),
                'needs_reindex': project.get('needs_reindex', False)}
