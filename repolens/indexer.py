"""Read-only, bounded text ingestion. Never run repository code."""
import os
import re
import stat
import zipfile
import io
import ast
import zlib
from pathlib import Path, PurePosixPath

import httpx

from .privacy import (
    IgnoreScope,
    MAX_IGNORE_BYTES,
    compile_ignore,
    contains_secret,
    has_unsafe_path_controls,
    exclude,
    ignored,
    init_report,
    warn,
)

MAX_FILE = 512_000
MAX_FILES = 2500
MAX_TOTAL = 18_000_000
MAX_ARCHIVE = 35_000_000
MAX_ARCHIVE_ENTRIES = 60_000
# Separate scan limits matter when many files are rejected *after* reading.
# In particular, a compressed archive must not inflate gigabytes of rejected
# secret-bearing files before the yielded-text limit in bounded() is reached.
MAX_SCAN_BYTES = 64_000_000
MAX_SCAN_FILES = 12_000
MAX_DEPTH = 100
REPARSE_POINT = 0x400
IGNORE_FILES = ('.gitignore', '.repolensignore')
SKIP_DIRS = {'.git','.svn','.hg','node_modules','vendor','dist','build','.venv','venv','__pycache__','.idea','.cache','.next','target','coverage','.aws','.ssh','.gnupg'}
EXTS = {'.py','.js','.jsx','.ts','.tsx','.mjs','.cjs','.java','.kt','.go','.rs','.c','.h','.cpp','.hpp','.cs','.rb','.php','.swift','.scala','.sh','.ps1','.sql','.html','.css','.scss','.vue','.svelte','.md','.rst','.txt','.json','.yaml','.yml','.toml','.ini','.xml','.gradle','.dart','.lua','.r','.ex','.exs','.tf'}
NAMES = {'dockerfile','makefile','gemfile','rakefile','procfile','license','readme'}
SECRET = re.compile(r'(^|[._-])(secret[s]?|credential[s]?|private[_-]?key|token[s]?|password[s]?)([._-]|$)', re.I)


def _path_problem(name: str, *, is_dir: bool = False) -> str | None:
    try:
        name.encode('utf-8')
    except UnicodeError:
        return 'blocked-path'
    parts = name.split('/')
    p = PurePosixPath(name)
    if (
        not name or len(name) > 4096 or len(parts) > MAX_DEPTH
        or p.is_absolute() or any(x in {'', '.', '..'} for x in parts)
        or '\\' in name or has_unsafe_path_controls(name)
    ):
        return 'blocked-path'
    if any(x.lower() in SKIP_DIRS or x.startswith('.') or SECRET.search(x) for x in parts):
        return 'blocked-path'
    if contains_secret(name):
        return 'blocked-path'
    if not is_dir:
        n = parts[-1].lower()
        if n in {'id_rsa','id_ed25519','package-lock.json','yarn.lock','pnpm-lock.yaml'}:
            return 'blocked-path'
        if p.suffix.lower() not in EXTS and n not in NAMES:
            return 'unsupported-file-type'
    return None


def allowed(name: str) -> bool:
    return _path_problem(name) is None


def decode(raw: bytes) -> str | None:
    if b'\x00' in raw or len(raw) > MAX_FILE:
        return None
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return None


class _Skip(Exception):
    """Categorical skip reason; never include contents or absolute paths."""


class _ScanBudget:
    def __init__(self):
        self.bytes = 0
        self.files = 0

    def reserve(self, size: int) -> None:
        self.files += 1
        self.bytes += max(0, size)
        self._check()

    def extra(self, size: int) -> None:
        self.bytes += max(0, size)
        self._check()

    def _check(self) -> None:
        if self.files > MAX_SCAN_FILES or self.bytes > MAX_SCAN_BYTES:
            raise ValueError('Repository exceeds safe scanning limits. Select a smaller directory.')


def _is_reparse(info: os.stat_result) -> bool:
    return bool(getattr(info, 'st_file_attributes', 0) & REPARSE_POINT)


def _inspect(base: Path, name: str, dir_fd: int | None):
    try:
        if dir_fd is not None:
            info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        else:
            info = (base / name).stat(follow_symlinks=False)
    except OSError:
        raise _Skip('unreadable') from None
    if stat.S_ISLNK(info.st_mode) or _is_reparse(info):
        raise _Skip('symlink-or-reparse-point')
    return info


def _check_path_fallback(root: Path, path: Path) -> None:
    """Portable best-effort defense against traversing replaced parent paths."""
    try:
        if not path.resolve(strict=True).is_relative_to(root):
            raise _Skip('blocked-path')
        parts = path.relative_to(root).parts
        components = [root, *(root.joinpath(*parts[:i]) for i in range(1, len(parts)+1))]
        for component in components:
            info = component.stat(follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode) or _is_reparse(info):
                raise _Skip('symlink-or-reparse-point')
    except OSError:
        raise _Skip('unreadable') from None


def _read_local(root: Path, base: Path, name: str, dir_fd: int | None,
                budget: _ScanBudget, limit: int = MAX_FILE) -> bytes:
    info = _inspect(base, name, dir_fd)
    if not stat.S_ISREG(info.st_mode):
        raise _Skip('non-regular-file')
    if info.st_size > limit:
        raise _Skip('too-large')
    path = base / name
    # Prefer descriptor-relative reads on POSIX. On Windows re-check real path
    # and reparse components before and after open; compare opened identity.
    if dir_fd is None:
        _check_path_fallback(root, path)
    flags = os.O_RDONLY | getattr(os,'O_NOFOLLOW',0) | getattr(os,'O_NONBLOCK',0) | getattr(os,'O_BINARY',0)
    try:
        fd = os.open(name, flags, dir_fd=dir_fd) if dir_fd is not None else os.open(path, flags)
        with os.fdopen(fd, 'rb') as f:
            actual = os.fstat(f.fileno())
            if not stat.S_ISREG(actual.st_mode):
                raise _Skip('non-regular-file')
            if _is_reparse(actual):
                raise _Skip('symlink-or-reparse-point')
            if (info.st_ino and actual.st_ino and
                (info.st_dev, info.st_ino) != (actual.st_dev, actual.st_ino)):
                raise _Skip('file-changed-during-scan')
            if actual.st_size > limit:
                raise _Skip('too-large')
            if dir_fd is None:
                _check_path_fallback(root, path)
            budget.reserve(actual.st_size)
            raw = f.read(limit + 1)
            budget.extra(len(raw) - actual.st_size)
            after = os.fstat(f.fileno())
            if (actual.st_size, actual.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise _Skip('file-changed-during-scan')
    except OSError:
        raise _Skip('unreadable') from None
    if len(raw) > limit:
        raise _Skip('too-large')
    return raw


def _scope_from_local(root, base, rel_dir, dir_fd, names, budget):
    specs = []
    for ignore_name in IGNORE_FILES:
        if ignore_name not in names:
            specs.append(None)
            continue
        try:
            raw = _read_local(root, base, ignore_name, dir_fd, budget, MAX_IGNORE_BYTES)
            content = decode(raw)
            if content is None:
                raise _Skip('unsafe-ignore-rules')
            specs.append(compile_ignore(content))
        except (_Skip, UnicodeError, re.error, ValueError) as e:
            # Scan exhaustion must halt the whole ingestion rather than
            # continuing with other directories.
            if isinstance(e, ValueError) and str(e).startswith('Repository exceeds safe scanning'):
                raise
            raise _Skip('unsafe-ignore-rules') from None
    return IgnoreScope(rel_dir, *specs)


def local_files(root: Path, report=None):
    """Yield eligible text files without modifying or executing the repository.

    The optional report describes skipped entries; a pruned directory counts
    once, not as the number of uninspected descendants. Ignore policy failures
    prevent reads of the corresponding subtree. The iterator is lazy.
    """
    init_report(report)
    root = root.expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Choose a directory, not a file.')
    # A caller cannot bypass mandatory skips by directly selecting a protected
    # subdirectory as a repository root. Reject broad filesystem roots too.
    protected_roots = SKIP_DIRS | {'.codex', '.docker', '.kube', '.secrets'}
    if has_unsafe_path_controls(root.as_posix()):
        raise ValueError('Choose a directory without unsafe path control characters.')
    if root == root.parent or any(
        part.lower() in protected_roots or contains_secret(part)
        for part in root.parts
    ) or contains_secret(root.as_posix()):
        raise ValueError('Choose a project directory outside protected or dependency folders.')
    budget = _ScanBudget()
    by_directory = {}
    entry_count = 0
    warn(report, 'Skipped directories count as one entry; secret detection is heuristic and cannot guarantee all credentials are found.')

    def onerror(_error):
        warn(report, 'One or more directories were inaccessible and skipped.')
        exclude(report, '<unreadable directory>', 'unreadable')

    # os.fwalk uses directory descriptors to avoid following replaced symlink
    # components. It is not available on Windows, where the guarded portable
    # implementation preserves reparse/symlink exclusion.
    descriptor_walk = hasattr(os, 'fwalk') and os.open in os.supports_dir_fd and os.stat in os.supports_dir_fd
    if descriptor_walk:
        walk = os.fwalk(root, topdown=True, onerror=onerror, follow_symlinks=False)
    else:
        walk = ((folder, dirs, names, None) for folder, dirs, names in os.walk(root, topdown=True, onerror=onerror, followlinks=False))

    for folder, dirs, names, dir_fd in walk:
        entry_count += len(dirs) + len(names)
        if entry_count > MAX_ARCHIVE_ENTRIES:
            raise ValueError('Repository contains too many directory entries. Select a smaller directory.')
        base = Path(folder)
        rel_dir = base.relative_to(root).as_posix()
        if rel_dir == '.':
            rel_dir = ''
        parent = rel_dir.rpartition('/')[0] if rel_dir else ''
        scopes = by_directory.get(parent, ()) if rel_dir else ()
        if not descriptor_walk:
            try:
                _check_path_fallback(root, base)
            except _Skip as e:
                exclude(report, rel_dir or '<root>', str(e))
                dirs[:] = []
                continue
        try:
            scope = _scope_from_local(root, base, rel_dir, dir_fd, set(names) | set(dirs), budget)
        except _Skip as e:
            exclude(report, rel_dir or '<root>', str(e))
            warn(report, 'An ignore rules file was unreadable, unsafe or too complex; its directory was skipped.')
            dirs[:] = []
            continue
        scopes = (*scopes, scope)
        by_directory[rel_dir] = scopes

        kept_dirs = []
        for name in sorted(dirs):
            rel = f'{rel_dir}/{name}' if rel_dir else name
            reason = _path_problem(rel, is_dir=True)
            if reason:
                exclude(report, rel, reason)
                continue
            if ignored(scopes, rel, is_dir=True):
                exclude(report, rel, 'ignored')
                continue
            try:
                if not stat.S_ISDIR(_inspect(base, name, dir_fd).st_mode):
                    raise _Skip('non-regular-file')
                if dir_fd is None:
                    _check_path_fallback(root, base / name)
            except _Skip as e:
                exclude(report, rel, str(e))
                continue
            kept_dirs.append(name)
        dirs[:] = kept_dirs

        for name in sorted(names):
            rel = f'{rel_dir}/{name}' if rel_dir else name
            if name in IGNORE_FILES:
                exclude(report, rel, 'control-file')
                continue
            reason = _path_problem(rel)
            if reason:
                exclude(report, rel, reason)
                continue
            if ignored(scopes, rel):
                exclude(report, rel, 'ignored')
                continue
            try:
                raw = _read_local(root, base, name, dir_fd, budget)
            except _Skip as e:
                exclude(report, rel, str(e))
                continue
            content = decode(raw)
            if content is None:
                exclude(report, rel, 'binary-or-non-utf8')
                continue
            if contains_secret(content, rel):
                exclude(report, rel, 'secret-content')
                continue
            yield rel, content


def github_slug(url: str) -> str:
    match = re.fullmatch(r'https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9_.-]{1,100})/?', url.strip(), re.I)
    if not match:
        raise ValueError('Use a public HTTPS GitHub repository URL: https://github.com/owner/repo')
    owner, repo = match.groups()
    if repo.endswith('.git'): repo = repo[:-4]
    if repo in {'','.','..'}: raise ValueError('Invalid repository name.')
    return f'{owner}/{repo}'


def _zip_parts(item: zipfile.ZipInfo) -> list[str] | None:
    # ZIP paths are POSIX, not Windows paths. Reject ambiguous paths before
    # dropping the GitHub-generated root, and also reject NUL truncation.
    original = item.orig_filename
    if original != item.filename or original.startswith('/') or '\\' in original or has_unsafe_path_controls(original):
        return None
    parts = original.rstrip('/').split('/')
    if (
        not parts or len(original) > 4096 or len(parts) > MAX_DEPTH + 1
        or any(p in {'', '.', '..'} or ':' in p for p in parts)
        or original.endswith('//')
    ):
        return None
    try:
        original.encode('utf-8')
    except UnicodeError:
        return None
    return parts


def _zip_mode(item: zipfile.ZipInfo):
    mode = stat.S_IFMT(item.external_attr >> 16)
    if mode == stat.S_IFLNK or (item.create_system == 0 and item.external_attr & REPARSE_POINT):
        return 'symlink'
    if item.is_dir() or mode == stat.S_IFDIR:
        return 'directory' if mode in (0, stat.S_IFDIR) else 'special'
    return 'file' if mode in (0, stat.S_IFREG) else 'special'


def _read_zip(z, item, budget, limit=MAX_FILE):
    if item.file_size < 0 or item.file_size > limit:
        raise _Skip('too-large')
    budget.reserve(item.file_size)
    try:
        with z.open(item) as f:
            raw = f.read(limit + 1)
    except (OSError, EOFError, RuntimeError, NotImplementedError, ValueError, zipfile.BadZipFile, zlib.error):
        raise _Skip('unreadable') from None
    budget.extra(len(raw) - item.file_size)
    if len(raw) > limit:
        raise _Skip('too-large')
    return raw


def archive_files(raw: bytes, report=None):
    """Read a single-root GitHub ZIP without extracting or executing files."""
    init_report(report)
    if len(raw) > MAX_ARCHIVE:
        raise ValueError('GitHub archive exceeds the 35 MB limit.')
    warn(report, 'Skipped directories count as one entry; secret detection is heuristic and cannot guarantee all credentials are found.')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist()) > MAX_ARCHIVE_ENTRIES:
            raise ValueError('Archive contains too many entries.')
        budget = _ScanBudget()
        roots = set()
        files = {}
        dirs = set()
        seen = set()
        invalid = {}
        reported = set()
        # First pass indexes metadata only. Ignore files must be read before
        # any source in their scope, regardless of ZIP member order.
        for item in z.infolist():
            parts = _zip_parts(item)
            if not parts:
                exclude(report, '<invalid archive path>', 'invalid-archive-path')
                continue
            kind = _zip_mode(item)
            if len(parts) == 1:
                if kind != 'directory':
                    exclude(report, '<invalid archive path>', 'invalid-archive-path')
                    continue
                roots.add(parts[0])
                continue
            roots.add(parts[0])
            if len(roots) > 1:
                raise ValueError('Archive must contain one repository root.')
            path = '/'.join(parts[1:])
            if path in seen:
                files.pop(path, None)
                invalid[path] = 'duplicate-archive-path'
                continue
            seen.add(path)
            for i in range(1, len(parts)-1):
                dirs.add('/'.join(parts[1:i+1]))
            if kind == 'directory':
                dirs.add(path)
            elif kind in ('symlink','special'):
                invalid[path] = 'symlink-or-reparse-point' if kind == 'symlink' else 'non-regular-file'
            else:
                files[path] = item

        if len(roots) > 1:
            raise ValueError('Archive must contain one repository root.')

        # A file acting as a directory parent is ambiguous even though we
        # never extract the ZIP. Reject it and its subtree.
        for path in set(files).intersection(dirs):
            files.pop(path, None)
            invalid[path] = 'invalid-archive-path'

        def skip_once(path, reason):
            if path not in reported:
                reported.add(path)
                exclude(report, path or '<root>', reason)

        policies = {}

        def directory_scopes(rel):
            if rel in policies:
                return policies[rel]
            if rel:
                parent = rel.rpartition('/')[0]
                parent_scopes = directory_scopes(parent)
                if parent_scopes is None:
                    policies[rel] = None
                    return None
                reason = invalid.get(rel) or _path_problem(rel, is_dir=True)
                if reason is None and ignored(parent_scopes, rel, is_dir=True):
                    reason = 'ignored'
                if reason:
                    skip_once(rel, reason)
                    policies[rel] = None
                    return None
            else:
                parent_scopes = ()

            specs = []
            for name in IGNORE_FILES:
                path = f'{rel}/{name}' if rel else name
                if path in invalid or path in dirs:
                    skip_once(rel, 'unsafe-ignore-rules')
                    warn(report, 'An archive ignore rules file was unreadable, unsafe or too complex; its directory was skipped.')
                    policies[rel] = None
                    return None
                if path not in files:
                    specs.append(None)
                    continue
                try:
                    text = decode(_read_zip(z, files[path], budget, MAX_IGNORE_BYTES))
                    if text is None:
                        raise _Skip('unsafe-ignore-rules')
                    specs.append(compile_ignore(text))
                except (_Skip, UnicodeError, re.error, ValueError) as e:
                    if isinstance(e, ValueError) and str(e).startswith('Repository exceeds safe scanning'):
                        raise
                    skip_once(rel, 'unsafe-ignore-rules')
                    warn(report, 'An archive ignore rules file was unreadable, unsafe or too complex; its directory was skipped.')
                    policies[rel] = None
                    return None
            result = (*parent_scopes, IgnoreScope(rel, *specs))
            policies[rel] = result
            return result

        for path in sorted(invalid):
            # Report invalid entries once (their children are blocked by the
            # directory policy as well).
            if directory_scopes(path.rpartition('/')[0]) is not None:
                skip_once(path, invalid[path])
        for path in sorted(files):
            scopes = directory_scopes(path.rpartition('/')[0])
            if scopes is None:
                continue
            if path.rsplit('/',1)[-1] in IGNORE_FILES:
                skip_once(path, 'control-file')
                continue
            reason = _path_problem(path)
            if reason:
                skip_once(path, reason)
                continue
            if ignored(scopes, path):
                skip_once(path, 'ignored')
                continue
            try:
                data = decode(_read_zip(z, files[path], budget))
            except _Skip as e:
                skip_once(path, str(e))
                continue
            if data is None:
                skip_once(path, 'binary-or-non-utf8')
                continue
            if contains_secret(data, path):
                skip_once(path, 'secret-content')
                continue
            yield path, data


def github_files(url: str, report=None):
    # The only network operation in ingestion: explicitly requested public
    # GitHub archive download. Content scanning/ignore matching is local only.
    slug = github_slug(url)
    endpoint = f'https://codeload.github.com/{slug}/zip/HEAD'
    data = bytearray()
    with httpx.Client(timeout=30, follow_redirects=False, trust_env=True) as client:
        with client.stream('GET', endpoint, headers={'User-Agent':'RepoLens-AI/0.2.0'}) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data) > MAX_ARCHIVE: raise ValueError('GitHub archive exceeds the 35 MB limit.')
    yield from archive_files(bytes(data), report)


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
    except (ValueError, RecursionError): return [{'path':path,'line':1,'severity':'warning','message':'Python source could not be parsed within analyzer limits.'}]
    findings = []
    for node in ast.walk(tree):
        message = None
        if isinstance(node, ast.ExceptHandler) and node.type is None: message='Bare except catches BaseException, including interrupts.'
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {'eval','exec'}: message=f'Review use of {node.func.id} with untrusted input.'
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and any(isinstance(v,(ast.List,ast.Dict,ast.Set)) for v in node.args.defaults+node.args.kw_defaults): message='Mutable default argument can retain state across calls.'
        if message: findings.append({'path':path,'line':node.lineno,'severity':'warning','message':message})
    return findings
