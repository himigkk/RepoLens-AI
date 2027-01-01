"""Read-only, bounded text ingestion. Never run repository code."""
import os
import re
import stat
import zipfile
import io
import ast
from pathlib import Path, PurePosixPath
import httpx

MAX_FILE = 512_000
MAX_FILES = 2500
MAX_TOTAL = 18_000_000
MAX_ARCHIVE = 35_000_000
SKIP_DIRS = {'.git','.svn','.hg','node_modules','vendor','dist','build','.venv','venv','__pycache__','.idea','.cache','.next','target','coverage','.aws','.ssh','.gnupg'}
EXTS = {'.py','.js','.jsx','.ts','.tsx','.mjs','.cjs','.java','.kt','.go','.rs','.c','.h','.cpp','.hpp','.cs','.rb','.php','.swift','.scala','.sh','.ps1','.sql','.html','.css','.scss','.vue','.svelte','.md','.rst','.txt','.json','.yaml','.yml','.toml','.ini','.xml','.gradle','.dart','.lua','.r','.ex','.exs','.tf'}
NAMES = {'dockerfile','makefile','gemfile','rakefile','procfile','license','readme'}
SECRET = re.compile(r'(^|[._-])(secret[s]?|credential[s]?|private[_-]?key|token[s]?|password[s]?)([._-]|$)', re.I)

def allowed(name: str) -> bool:
    p = PurePosixPath(name)
    if p.is_absolute() or '..' in p.parts or '\\' in name or any(x.lower() in SKIP_DIRS or x.startswith('.') or SECRET.search(x) for x in p.parts):
        return False
    n = p.name.lower()
    if SECRET.search(n) or n in {'id_rsa','id_ed25519','package-lock.json','yarn.lock','pnpm-lock.yaml'}:
        return False
    return p.suffix.lower() in EXTS or n in NAMES

def decode(raw: bytes) -> str | None:
    if b'\x00' in raw or len(raw) > MAX_FILE:
        return None
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return None

def local_files(root: Path):
    root = root.expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Choose a directory, not a file.')
    for folder, dirs, names in os.walk(root, followlinks=False):
        base = Path(folder)
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d.lower() not in SKIP_DIRS and not (base/d).is_symlink() and not (getattr(os.stat(base/d, follow_symlinks=False), 'st_file_attributes', 0) & 1024))
        for name in sorted(names):
            p = base / name
            rel = p.relative_to(root).as_posix()
            if not allowed(rel) or p.is_symlink():
                continue
            try:
                info = p.stat(follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE or getattr(info,'st_file_attributes',0) & 1024 or not p.resolve().is_relative_to(root):
                    continue
                # O_NOFOLLOW when supported; also reject non-regular descriptors.
                fd = os.open(p, os.O_RDONLY | getattr(os,'O_NOFOLLOW',0) | getattr(os,'O_NONBLOCK',0) | getattr(os,'O_BINARY',0))
                with os.fdopen(fd,'rb') as f:
                    if not stat.S_ISREG(os.fstat(f.fileno()).st_mode): continue
                    data = decode(f.read(MAX_FILE+1))
                if data is not None: yield rel, data
            except OSError:
                continue

def github_slug(url: str) -> str:
    match = re.fullmatch(r'https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9_.-]{1,100})/?', url.strip(), re.I)
    if not match:
        raise ValueError('Use a public HTTPS GitHub repository URL: https://github.com/owner/repo')
    owner, repo = match.groups()
    if repo.endswith('.git'): repo = repo[:-4]
    if repo in {'','.','..'}: raise ValueError('Invalid repository name.')
    return f'{owner}/{repo}'

def archive_files(raw: bytes):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist()) > 60_000:
            raise ValueError('Archive contains too many entries.')
        seen = set()
        for item in z.infolist():
            parts = PurePosixPath(item.filename).parts
            if len(parts) < 2 or item.is_dir() or stat.S_ISLNK(item.external_attr >> 16) or item.file_size > MAX_FILE:
                continue
            if item.filename.startswith('/') or '..' in parts or '\\' in item.filename:
                continue
            path = '/'.join(parts[1:])
            if not allowed(path) or path in seen: continue
            seen.add(path)
            with z.open(item) as f:
                data = decode(f.read(MAX_FILE+1))
            if data is not None: yield path, data

def github_files(url: str):
    slug = github_slug(url)
    endpoint = f'https://codeload.github.com/{slug}/zip/HEAD'
    data = bytearray()
    with httpx.Client(timeout=30, follow_redirects=False, trust_env=True) as client:
        with client.stream('GET', endpoint, headers={'User-Agent':'RepoLens-AI/0.1.0'}) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data) > MAX_ARCHIVE: raise ValueError('GitHub archive exceeds the 35 MB limit.')
    yield from archive_files(bytes(data))

def bounded(files):
    total = 0
    count = 0
    for name, content in files:
        size = len(content.encode('utf-8'))
        if count >= MAX_FILES or total + size > MAX_TOTAL:
            raise ValueError('Repository exceeds indexing limits. Select a smaller directory.')
        total += size; count += 1
        yield name, content

def chunks(content: str):
    lines = content.splitlines()
    for start in range(0, len(lines), 40):
        end = min(start+50, len(lines))
        yield start+1,end,'\n'.join(lines[start:end])
        if end == len(lines): break

def python_findings(path: str, content: str):
    if not path.endswith('.py'): return []
    try: tree = ast.parse(content)
    except SyntaxError as e: return [{'path':path,'line':e.lineno or 1,'severity':'error','message':f'Syntax error: {e.msg}'}]
    findings = []
    for node in ast.walk(tree):
        message = None
        if isinstance(node, ast.ExceptHandler) and node.type is None: message='Bare except catches BaseException, including interrupts.'
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {'eval','exec'}: message=f'Review use of {node.func.id} with untrusted input.'
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and any(isinstance(v,(ast.List,ast.Dict,ast.Set)) for v in node.args.defaults+node.args.kw_defaults): message='Mutable default argument can retain state across calls.'
        if message: findings.append({'path':path,'line':node.lineno,'severity':'warning','message':message})
    return findings
