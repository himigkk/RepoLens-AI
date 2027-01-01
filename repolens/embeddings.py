"""Opt-in local semantic indexing, caching and cooperative background jobs."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, field

import httpx

from . import models
from .store import MAX_EMBED_CHUNKS

BATCH_SIZE = 4
MAX_BUILD_SECONDS = 30 * 60


def config_for(config) -> tuple[str, str, str, str]:
    provider, endpoint, model = models.validate_model(config['provider'], config['endpoint'], config['model'])
    key = hashlib.sha256(json.dumps(['repolens-embedding-v1', provider, endpoint, model], separators=(',', ':')).encode()).hexdigest()
    return provider, endpoint, model, key


def doc_text(row: dict, model: str) -> str:
    content = f"File: {row['path'][:1000]}"
    if row.get('symbol'):
        content += f"\nSymbol: {row['symbol'][:400]}"
    content += '\n' + row['body'][:6000]
    return ('passage: ' if 'e5' in model.lower() else '') + content


def query_text(query: str, model: str) -> str:
    if 'qwen' in model.lower() and 'embed' in model.lower():
        return 'Instruct: Retrieve source-code passages that answer the software repository question.\nQuery: ' + query
    if 'e5' in model.lower():
        return 'query: ' + query
    return query


@dataclass
class Job:
    pid: int
    revision: str
    provider: str
    endpoint: str
    model: str
    key: str
    total: int
    done: int
    state: str = 'building'
    error: str | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None

    def snapshot(self):
        value = {'state': self.state, 'done': self.done, 'total': self.total, 'model': self.model}
        if self.error:
            value['error'] = self.error
        return value


class EmbeddingJobs:
    def __init__(self, store):
        self.store = store
        self.lock = threading.RLock()
        self.jobs: dict[int, Job] = {}
        self.closed = False

    def _cached_status(self, pid, model, key):
        summary = self.store.vector_summary(pid, key)
        ready = bool(summary['total'] and summary['done'] == summary['total'] and summary['dimension'])
        return {'state': 'ready' if ready else 'idle', 'done': summary['done'],
                'total': summary['total'], 'model': model}

    def status(self, pid, config=None):
        config_tuple = config_for(config) if config is not None else None
        with self.lock:
            job = self.jobs.get(pid)
            current = self.store.revision(pid)
            if job and current == job.revision and (config_tuple is None or config_tuple[3] == job.key):
                return job.snapshot()
            if config_tuple is not None:
                return self._cached_status(pid, config_tuple[2], config_tuple[3])
            if job:
                return self._cached_status(pid, job.model, job.key)
            return {'state': 'idle', 'done': 0, 'total': self.store.chunk_count(pid)}

    def start(self, pid, config, rebuild=False):
        provider, endpoint, model, key = config_for(config)
        with self.lock:
            if self.closed:
                raise ValueError('Semantic indexing is shutting down.')
            revision = self.store.revision(pid)
            if not revision:
                raise ValueError('Reindex this repository before creating a semantic index.')
            total = self.store.chunk_count(pid)
            if not total:
                raise ValueError('Project contains no source excerpts.')
            if total > MAX_EMBED_CHUNKS:
                raise ValueError('This repository has too many excerpts for the local semantic-index limit. Use lexical search or select a smaller directory.')
            current = self.jobs.get(pid)
            if current and current.thread and current.thread.is_alive():
                if current.key == key and current.state == 'building' and not rebuild:
                    return current.snapshot()
                raise ValueError('An embedding job is still finishing. Cancel it or wait for the current batch.')
            active = sum(bool(j.thread and j.thread.is_alive()) for j in self.jobs.values())
            if active >= 2:
                raise ValueError('Two local semantic indexes are already building. Try again when one finishes.')
            if rebuild:
                self.store.reset_vectors(pid, key, revision)
            summary = self.store.vector_summary(pid, key)
            if summary['done'] and not summary['dimension']:
                self.store.reset_vectors(pid, key, revision)
                summary = self.store.vector_summary(pid, key)
            if summary['done'] == total:
                self.jobs[pid] = Job(pid, revision, provider, endpoint, model, key,
                                     total, total, state='ready')
                return self.jobs[pid].snapshot()
            job = Job(pid, revision, provider, endpoint, model, key, total, summary['done'])
            self.jobs[pid] = job
            job.thread = threading.Thread(target=self._build, args=(job,), daemon=True, name=f'repolens-embed-{pid}')
            job.thread.start()
            return job.snapshot()

    def cancel(self, pid):
        with self.lock:
            job = self.jobs.get(pid)
            if job and job.state == 'building':
                job.cancel.set()
                job.state = 'cancelled'
                return job.snapshot()
            return self.status(pid)

    def invalidate(self, pid):
        with self.lock:
            job = self.jobs.get(pid)
            if job and job.thread and job.thread.is_alive():
                job.cancel.set()
                job.state = 'cancelled'

    def close(self):
        with self.lock:
            self.closed = True
            for job in self.jobs.values():
                job.cancel.set()
                if job.state == 'building':
                    job.state = 'cancelled'

    def _build(self, job):
        deadline = time.monotonic() + MAX_BUILD_SECONDS
        try:
            rows = self.store.all_chunks(job.pid)
            if job.cancel.is_set() or self.store.revision(job.pid) != job.revision:
                return
            cached = self.store.cached_keys(job.pid, job.key)
            missing = [row for row in rows if row['key'] not in cached]
            for offset in range(0, len(missing), BATCH_SIZE):
                if job.cancel.is_set() or self.store.revision(job.pid) != job.revision:
                    return
                if time.monotonic() >= deadline:
                    raise ValueError('Semantic indexing reached its time limit. Resume the build to reuse completed vectors, or use lexical search.')
                batch = missing[offset:offset + BATCH_SIZE]
                inputs = [doc_text(row, job.model) for row in batch]
                vectors = models.embed(job.provider, job.endpoint, job.model, inputs)
                # The current in-flight request may finish after cancellation; do
                # not store those vectors or start any further requests.
                if job.cancel.is_set() or self.store.revision(job.pid) != job.revision:
                    return
                self.store.save_vectors(job.pid, job.revision, job.key,
                                        [(row['key'], vector) for row, vector in zip(batch, vectors)])
                summary = self.store.vector_summary(job.pid, job.key)
                with self.lock:
                    job.done = summary['done']
            with self.lock:
                if job.cancel.is_set() or self.store.revision(job.pid) != job.revision:
                    job.state = 'cancelled'
                else:
                    summary = self.store.vector_summary(job.pid, job.key)
                    if summary['done'] != job.total or not summary['dimension']:
                        raise ValueError('Semantic indexing is incomplete. Start the build again.')
                    job.done = summary['done']
                    job.state = 'ready'
        except (ValueError, httpx.HTTPError) as exc:
            # Keep raw upstream response bodies, prompts and code out of UI/logs.
            with self.lock:
                if job.cancel.is_set() or self.store.revision(job.pid) != job.revision:
                    job.state = 'cancelled'
                else:
                    job.state = 'error'
                    job.error = ('Connection to the local embedding model failed. Check the server and model.'
                                 if isinstance(exc, httpx.HTTPError) else str(exc))
        except Exception:
            with self.lock:
                job.state = 'cancelled' if job.cancel.is_set() else 'error'
                job.error = 'Semantic indexing failed locally. Check the embedding model and retry.'
        finally:
            with self.lock:
                if job.state == 'building':
                    job.state = 'cancelled'


def _exact_identifier(row, query):
    """Promote real identifier/path matches only, not arbitrary fallback rows."""
    import re
    parts = row.get('symbol', '').split('.')
    path = row['path'].rsplit('/', 1)[-1]
    if path:
        parts.append(path)
    return any(len(part) >= 3 and re.search(r'(?<![\w])' + re.escape(part) + r'(?![\w])', query, re.I) for part in parts)


def search_rows(store, pid, query, embedding=None, limit=30, mode='chat'):
    hint = {'architecture': 'architecture README configuration entrypoint imports routes main service database',
            'review': 'error exception raise issue TODO FIXME security validation test handling',
            'documentation': 'README setup usage configuration main package dependencies'}.get(mode, '')
    lexical = store.retrieve(pid, (query + ' ' + hint).strip(), limit)
    if embedding is None:
        return lexical, 'lexical' if lexical else 'none', None if lexical else 'No matching source evidence. Try an exact identifier or enable semantic search.'
    provider, endpoint, model, key = config_for(embedding)
    summary = store.vector_summary(pid, key)
    if not summary['total'] or summary['done'] != summary['total'] or not summary['dimension']:
        return lexical, 'lexical' if lexical else 'none', 'Semantic index is not ready for this model; lexical search is being used.'
    revision = store.revision(pid)
    try:
        vectors = models.embed(provider, endpoint, model, [query_text(query, model)])
        if store.revision(pid) != revision:
            raise ValueError('Project index changed. Search again.')
        semantic = store.semantic_rows(pid, key, vectors[0], limit)
    except httpx.HTTPError:
        return lexical, 'lexical' if lexical else 'none', 'Local semantic query failed; lexical search is being used.'
    except ValueError as exc:
        # Only known validation messages from the local adapter; no upstream body exposed.
        return lexical, 'lexical' if lexical else 'none', f'Semantic search unavailable: {exc}'
    if not semantic:
        return lexical, 'lexical' if lexical else 'none', 'No semantic candidates; lexical search is being used.'
    exact = [row for row in lexical if _exact_identifier(row, query)][:3]
    if not exact:
        # Pilot results found naïve lexical/semantic fusion degraded natural-language retrieval.
        # Keep semantic ranking intact unless a genuine symbol or filename match exists.
        return semantic, 'semantic', 'Semantic search returns candidate excerpts; a match is not proof that the answer is confirmed.'
    seen = {row['key'] for row in exact}
    combined = exact + [row for row in semantic if row['key'] not in seen]
    return combined[:limit], 'hybrid', 'Semantic and exact-identifier matches are candidate excerpts, not confirmed answers.'
