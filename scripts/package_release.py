"""Build a reproducible RepoLens source+UI release ZIP, with a SHA-256 digest."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import stat
import tempfile
import zipfile

ROOT_FILES = (
    '.gitattributes', '.gitignore', 'AGENTS.md', 'CHANGELOG.md', 'CODE_OF_CONDUCT.md', 'CONTRIBUTING.md',
    'LICENSE', 'README.md', 'README.ru.md', 'ROADMAP.md', 'SECURITY.md', 'SUPPORT.md',
    'VERSION', 'requirements.txt', 'requirements-dev.txt', 'start.sh', 'start-windows.cmd',
)
ROOT_DIRS = ('.github', 'benchmarks', 'demo', 'docs', 'examples', 'repolens', 'scripts', 'tests')
UI_FILES = ('index.html', 'package.json', 'package-lock.json', 'postcss.config.js',
            'tailwind.config.js', 'tsconfig.json', 'vite.config.ts')
ALLOWED_SUFFIXES = {'.py', '.md', '.json', '.yaml', '.yml', '.txt', '.ts', '.tsx', '.js', '.mjs',
                    '.css', '.html', '.png', '.svg', '.webp'}
SKIP_DIRS = {'.git', '.venv', 'venv', '__pycache__', 'node_modules', '.cache', 'release'}


def members(root: Path):
    root = root.resolve()
    paths = [root / name for name in ROOT_FILES]
    paths.extend(root / 'frontend' / name for name in UI_FILES)
    for name in (*ROOT_DIRS, 'frontend/src', 'frontend/dist'):
        folder = root / name
        for path in folder.rglob('*'):
            rel = path.relative_to(root)
            if path.suffix.lower() not in ALLOWED_SUFFIXES or any(part in SKIP_DIRS for part in rel.parts):
                continue
            if any(part.startswith('.') for part in rel.parts if part != '.github'):
                continue
            if path.is_file():
                paths.append(path)
    for path in sorted(set(paths)):
        rel = path.relative_to(root)
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent != root and root in parent.parents):
            raise ValueError(f'Symbolic links are not release inputs: {rel.as_posix()}')
        if not path.is_file():
            raise ValueError(f'Missing release input: {rel.as_posix()}')
        if not path.resolve().is_relative_to(root):
            raise ValueError('Release input escapes the project.')
        yield path, rel


def build(root: Path, output: Path):
    root = root.resolve()
    if not (root / 'frontend/dist/index.html').is_file():
        raise ValueError('Build frontend/dist first with npm ci && npm run build.')
    items = list(members(root))
    if output.suffix.lower() != '.zip' or output.is_symlink() or any(output.resolve() == path.resolve() for path, _ in items):
        raise ValueError('Choose a separate .zip output, not a source file or link.')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix='.repolens-release-', suffix='.tmp', dir=output.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path, rel in items:
                info = zipfile.ZipInfo('RepoLens-AI/' + rel.as_posix(), date_time=(1980,1,1,0,0,0))
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | (0o755 if rel.as_posix() == 'start.sh' else 0o644)) << 16
                archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    with output.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    root = Path(__file__).resolve().parents[1]
    version = (root / 'VERSION').read_text(encoding='utf-8').strip()
    if not re.fullmatch(r'\d+\.\d+\.\d+',version):
        raise SystemExit('Invalid VERSION.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=root/'release'/f'RepoLens-AI-v{version}.zip')
    args = parser.parse_args()
    digest = build(root,args.output)
    print(f'{digest}  {args.output.name}')


if __name__ == '__main__':
    main()
