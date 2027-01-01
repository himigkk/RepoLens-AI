"""Loopback-only OpenAI-compatible and Ollama HTTP clients."""
from __future__ import annotations

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import httpx

MAX_VECTOR_DIM = 8192
MAX_ANSWER_CHARS = 80_000


def validated_endpoint(value: str) -> str:
    parsed = urlsplit(value.strip())
    if (parsed.scheme not in {'http', 'https'}
        or parsed.hostname not in {'127.0.0.1', 'localhost', '::1'}
        or parsed.username is not None or parsed.password is not None
        or parsed.query or parsed.fragment):
        raise ValueError('Only loopback model servers are allowed (localhost, 127.0.0.1, ::1).')
    if parsed.port is None or parsed.port == 0:
        raise ValueError('Include the local server port.')
    host = '[::1]' if parsed.hostname == '::1' else '127.0.0.1'
    if parsed.path.rstrip('/') not in {'', '/v1'}:
        raise ValueError('Use a server base URL or /v1.')
    return f'{parsed.scheme}://{host}:{parsed.port}'


def is_cloud_model(model: str) -> bool:
    return bool(re.search(r'(?:^|[/:_-])cloud(?:$|[/:_-])', model.strip(), re.I))


def validate_model(provider: str, endpoint: str, model: str) -> tuple[str, str, str]:
    if provider not in {'ollama', 'openai'}:
        raise ValueError('Unsupported local model provider.')
    base = validated_endpoint(endpoint)
    model = model.strip()
    if not model or len(model) > 256 or any(ord(c) < 32 for c in model):
        raise ValueError('Select a local model first.')
    if is_cloud_model(model):
        raise ValueError('Cloud model IDs are not allowed. Select an installed local model.')
    return provider, base, model


def model_list(provider, endpoint, timeout=8):
    base = validated_endpoint(endpoint)
    if provider not in {'ollama', 'openai'}:
        raise ValueError('Unsupported local model provider.')
    suffix = '/api/tags' if provider == 'ollama' else '/v1/models'
    with httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False) as client:
        deadline = time.monotonic() + timeout + 1
        with client.stream('GET', base + suffix) as r:
            r.raise_for_status()
            raw = bytearray()
            for block in r.iter_bytes():
                if time.monotonic() > deadline:
                    raise ValueError('Local model list took too long.')
                if len(raw) + len(block) > 1024 * 1024:
                    raise ValueError('Local model list exceeds the size limit.')
                raw.extend(block)
        data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError('Local model server returned an invalid model list.')
    field = 'models' if provider == 'ollama' else 'data'
    identifier = 'name' if provider == 'ollama' else 'id'
    records = data.get(field)
    if not isinstance(records, list):
        raise ValueError('Local model server returned an invalid model list.')
    return list(dict.fromkeys(
        record[identifier] for record in records
        if isinstance(record, dict) and isinstance(record.get(identifier), str)
        and 0 < len(record[identifier].strip()) <= 256
        and not any(ord(c) < 32 for c in record[identifier])
        and not is_cloud_model(record[identifier])
    ))[:200]


def discover_local():
    """Explicit, fixed loopback probes. No repo data, downloads or generation."""
    targets = [
        ('ollama', 'http://127.0.0.1:11434'),
        ('openai', 'http://127.0.0.1:1234/v1'),
    ]
    def probe(target):
        provider, endpoint = target
        try:
            names = model_list(provider, endpoint, timeout=2)
        except (ValueError, httpx.HTTPError, OSError):
            return {'provider': provider, 'endpoint': endpoint, 'reachable': False, 'models': []}
        return {'provider': provider, 'endpoint': endpoint, 'reachable': True, 'models': names}
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(probe, targets))


def _chat_params(provider, endpoint, model, messages, stream):
    provider, base, model = validate_model(provider, endpoint, model)
    suffix = '/api/chat' if provider == 'ollama' else '/v1/chat/completions'
    payload = {'model': model, 'messages': messages, 'stream': stream}
    if provider == 'ollama':
        payload['options'] = {'temperature': 0.2, 'num_predict': 1200}
    else:
        payload.update({'temperature': 0.2, 'max_tokens': 1200})
    return base + suffix, payload


def generate(provider, endpoint, model, messages):
    url, payload = _chat_params(provider, endpoint, model, messages, False)
    with httpx.Client(timeout=httpx.Timeout(240, connect=8), trust_env=False, follow_redirects=False) as client:
        r = client.post(url, json=payload)
        r.raise_for_status()
        data = r.json()
    answer = data['message']['content'] if provider == 'ollama' else data['choices'][0]['message']['content']
    if not isinstance(answer, str) or len(answer) > MAX_ANSWER_CHARS:
        raise ValueError('Model returned an invalid or overly large response.')
    return answer


async def generate_stream(provider, endpoint, model, messages):
    """Yield real deltas, closing the upstream connection on consumer cancellation."""
    url, payload = _chat_params(provider, endpoint, model, messages, True)
    size = 0
    async with httpx.AsyncClient(timeout=httpx.Timeout(240, connect=8), trust_env=False, follow_redirects=False) as client:
        async with client.stream('POST', url, json=payload) as r:
            r.raise_for_status()
            async for line in r.aiter_lines():
                if not line:
                    continue
                if provider == 'openai':
                    if not line.startswith('data:'):
                        if not line.lstrip().startswith('{'):
                            continue
                    else:
                        line = line[5:].strip()
                    if line == '[DONE]':
                        break
                if len(line) > 2_000_000:
                    raise ValueError('Local model response chunk is too large.')
                data = json.loads(line)
                if not isinstance(data, dict):
                    raise ValueError('Local model returned an invalid streaming response.')
                if data.get('error'):
                    raise ValueError('The local model reported a generation error.')
                if provider == 'ollama':
                    message = data.get('message') or {}
                    if not isinstance(message, dict):
                        raise ValueError('Local model returned an invalid streaming response.')
                    delta = message.get('content', '')
                else:
                    choices = data.get('choices') or []
                    if not isinstance(choices, list) or (choices and not isinstance(choices[0],dict)):
                        raise ValueError('Local model returned an invalid streaming response.')
                    first = choices[0] if choices else {}
                    part = first.get('delta') or first.get('message') or {}
                    if not isinstance(part,dict):
                        raise ValueError('Local model returned an invalid streaming response.')
                    delta = part.get('content','')
                if delta:
                    if not isinstance(delta, str):
                        raise ValueError('Model returned an invalid response delta.')
                    size += len(delta)
                    if size > MAX_ANSWER_CHARS:
                        raise ValueError('Model response exceeds the local output limit.')
                    yield delta
                if provider == 'ollama' and data.get('done'):
                    break


def normalize_vector(vector) -> list[float]:
    if not isinstance(vector, list) or not (1 <= len(vector) <= MAX_VECTOR_DIM):
        raise ValueError('Embedding vector has an invalid dimension.')
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in vector):
        raise ValueError('Embedding server returned invalid numeric values.')
    try:
        numbers = [float(v) for v in vector]
    except (ValueError, OverflowError):
        raise ValueError('Embedding server returned invalid numeric values.') from None
    if not all(math.isfinite(v) for v in numbers):
        raise ValueError('Embedding server returned non-finite numeric values.')
    scale = max(abs(v) for v in numbers)
    if scale == 0:
        raise ValueError('Embedding server returned an all-zero vector. Select an embedding model.')
    scaled = [v / scale for v in numbers]
    norm = math.sqrt(sum(v * v for v in scaled))
    if not math.isfinite(norm) or norm == 0:
        raise ValueError('Embedding server returned an invalid vector.')
    return [v / norm for v in scaled]


def embed(provider, endpoint, model, inputs: list[str]) -> list[list[float]]:
    """One explicit, bounded local-only embedding call, with strict shape validation."""
    provider, base, model = validate_model(provider, endpoint, model)
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= 8:
        raise ValueError('Embedding requests must contain between 1 and 8 texts.')
    if any(not isinstance(text, str) or not text.strip() or len(text) > 12_000 for text in inputs):
        raise ValueError('Embedding request contains empty or oversized text.')
    suffix = '/api/embed' if provider == 'ollama' else '/v1/embeddings'
    payload = {'model': model, 'input': inputs}
    if provider == 'ollama':
        payload['truncate'] = False
    else:
        payload['encoding_format'] = 'float'
    with httpx.Client(timeout=httpx.Timeout(180, connect=8), trust_env=False, follow_redirects=False) as client:
        with client.stream('POST', base + suffix, json=payload) as r:
            r.raise_for_status()
            raw = bytearray()
            for block in r.iter_bytes():
                if len(raw) + len(block) > 8 * 1024 * 1024:
                    raise ValueError('Embedding server response exceeds the local size limit.')
                raw.extend(block)
        data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError('Embedding server returned an invalid response.')
    if provider == 'ollama':
        vectors = data.get('embeddings')
    else:
        records = data.get('data')
        if not isinstance(records, list) or len(records) != len(inputs):
            raise ValueError('Embedding server returned the wrong number of vectors.')
        if any(not isinstance(record, dict) or type(record.get('index')) is not int for record in records):
            raise ValueError('Embedding vectors are missing their input indices.')
        if sorted(record['index'] for record in records) != list(range(len(inputs))):
            raise ValueError('Embedding server returned duplicate or invalid input indices.')
        vectors = [record.get('embedding') for record in sorted(records, key=lambda record: record['index'])]
    if not isinstance(vectors, list) or len(vectors) != len(inputs):
        raise ValueError('Embedding server returned the wrong number of vectors.')
    normalized = [normalize_vector(v) for v in vectors]
    if len({len(v) for v in normalized}) != 1:
        raise ValueError('Embedding server returned inconsistent vector dimensions.')
    return normalized
