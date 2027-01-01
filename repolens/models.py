"""Loopback-only OpenAI-compatible and Ollama HTTP client."""
from urllib.parse import urlsplit
import httpx

def validated_endpoint(value: str) -> str:
    parsed=urlsplit(value.strip())
    if parsed.scheme not in {'http','https'} or parsed.hostname not in {'127.0.0.1','localhost','::1'} or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Only loopback model servers are allowed (localhost, 127.0.0.1, ::1).')
    if parsed.port is None: raise ValueError('Include the local server port.')
    # Canonicalize localhost to prevent hosts-file/DNS resolution outside loopback.
    host='[::1]' if parsed.hostname=='::1' else '127.0.0.1'
    if parsed.path.rstrip('/') not in {'','/v1'}: raise ValueError('Use a server base URL or /v1.')
    return f'{parsed.scheme}://{host}:{parsed.port}'

def is_cloud_model(model: str) -> bool:
    return model.lower().endswith((":cloud","-cloud"))

def model_list(provider,endpoint):
    base=validated_endpoint(endpoint)
    suffix='/api/tags' if provider=='ollama' else '/v1/models'
    with httpx.Client(timeout=8,trust_env=False,follow_redirects=False) as client:
        r=client.get(base+suffix)
        r.raise_for_status()
        data=r.json()
    return [x['name'] for x in data.get('models',[]) if not is_cloud_model(x['name'])] if provider=='ollama' else [x['id'] for x in data.get('data',[])]

def generate(provider,endpoint,model,messages):
    base=validated_endpoint(endpoint)
    if not model.strip(): raise ValueError('Select a local model first.')
    if is_cloud_model(model): raise ValueError('Cloud model IDs are not allowed. Select an installed local model.')
    suffix='/api/chat' if provider=='ollama' else '/v1/chat/completions'
    payload={'model':model,'messages':messages,'stream':False}
    if provider=='ollama': payload['options']={'temperature':0.2,'num_predict':1200}
    else: payload.update({'temperature':0.2,'max_tokens':1200})
    with httpx.Client(timeout=httpx.Timeout(240,connect=8),trust_env=False,follow_redirects=False) as client:
        r=client.post(base+suffix,json=payload)
        r.raise_for_status()
        data=r.json()
    return data['message']['content'] if provider=='ollama' else data['choices'][0]['message']['content']
