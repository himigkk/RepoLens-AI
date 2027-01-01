"""Shared, deterministic, model-free review for the UI and maintainer CLI."""
from __future__ import annotations

import html
import re
from collections import Counter
from pathlib import PurePosixPath
from typing import Iterable

from . import __version__
from .indexer import python_findings

MAX_FINDINGS = 250


def summarize(files: Iterable[tuple[str, str]]) -> dict:
    """Collect counts and bounded findings from already screened text."""
    languages = Counter()
    folders = Counter()
    severity = Counter()
    findings = []
    file_count = line_count = 0
    for path, content in files:
        file_count += 1
        line_count += len(content.splitlines())
        languages[PurePosixPath(path).suffix.lower() or '(no extension)'] += 1
        folders[path.split('/')[0] if '/' in path else '(root)'] += 1
        current = sorted(python_findings(path, content), key=lambda f: (f['line'], f['severity'], f['message']))
        severity.update(f['severity'] for f in current)
        if len(findings) < MAX_FINDINGS:
            findings.extend(current[:MAX_FINDINGS - len(findings)])
    return {
        'files': file_count, 'lines': line_count,
        'languages': dict(languages.most_common()), 'folders': dict(folders.most_common()),
        'findings': findings, 'findings_total': sum(severity.values()),
        'severity_counts': dict(severity),
    }


def _code(text: str) -> str:
    """Markdown code span with a safe delimiter even for unusual file names."""
    runs = re.findall(r'`+', text)
    fence = '`' * (1 + max(map(len, runs), default=0))
    return f'{fence} {text} {fence}'


def _text(text: str) -> str:
    # Escape markup; never interpret untrusted filenames or diagnostic text.
    text = html.escape(text, quote=False)
    return re.sub(r'([\\`*_{}\[\]#|])', r'\\\1', text)


def markdown_report(report: dict, revision: str | None = None) -> str:
    """Metadata/findings only. No raw excerpts, absolute path, prompts or models."""
    total = report['findings_total']
    counts = report['severity_counts']
    lines = [
        '# RepoLens AI static review',
        '',
        f'- RepoLens version: {__version__}',
        f'- Eligible files: {report["files"]}',
        f'- Lines: {report["lines"]}',
        f'- Excluded entries: {report.get("excluded_count", 0)}',
        f'- Python findings: {total} ({counts.get("error", 0)} errors, {counts.get("warning", 0)} warnings)',
    ]
    if revision:
        lines.append(f'- Indexed snapshot revision: {_code(revision)}')
    else:
        lines.append('- Source: screened local files at scan time (not a stored snapshot)')
    lines.extend([
        '', '## Findings',
        '',
        'These are heuristic Python checks, not a proof of a defect or a complete security audit. '
        'Repository code was not executed. Confirm each item in context before opening an issue or pull request.',
        '',
    ])
    if not report['findings']:
        lines.append('No supported static checks flagged in the eligible files.')
    for f in report['findings']:
        lines.append(f'- **{_text(f["severity"])}** — {_code(f["path"] + ":" + str(f["line"]))}: {_text(f["message"])}')
    if total > len(report['findings']):
        lines.append(f'- Showing {len(report["findings"])} of {total} findings.')
    lines.extend([
        '', '## Sharing and scope', '',
        'This report omits source excerpts, excluded paths, absolute paths and model prompts. '
        'Included relative paths and diagnostics may still be sensitive; inspect before sharing. '
        'Ignore rules and credential screening are heuristic, and unsupported languages or excluded code are not reviewed.',
        '',
    ])
    return '\n'.join(lines)
