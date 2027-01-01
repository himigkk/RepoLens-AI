"""Line-preserving, language-conservative chunks and evidence helpers."""
from __future__ import annotations

import ast
import hashlib
import heapq
import json
import re
from pathlib import PurePosixPath

CHUNK_LINES = 50
CHUNK_CHARS = 6000
EVIDENCE_BYTES = 20_000
MAX_SOURCES = 10

# Python symbols only; other languages get a line-based fallback.
def python_symbols(path: str, content: str) -> list[tuple[int, int, str]]:
    if PurePosixPath(path).suffix.lower() != '.py':
        return []
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError, RecursionError):
        return []
    result = []

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.ancestors = []

        def definition(self, node):
            first = min([node.lineno] + [n.lineno for n in node.decorator_list])
            end = node.end_lineno or node.lineno
            symbol = '.'.join(self.ancestors + [node.name])
            result.append((first, end, symbol))
            self.ancestors.append(node.name)
            self.generic_visit(node)
            self.ancestors.pop()

        visit_FunctionDef = definition
        visit_AsyncFunctionDef = definition
        visit_ClassDef = definition

    try:
        Visitor().visit(tree)
    except RecursionError:
        return []
    return result


def chunk_key(path: str, start: int, end: int, symbol: str, body: str) -> str:
    payload = json.dumps([path, start, end, symbol, body], ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def source_chunks(path: str, content: str):
    """Cover every source line. Split at Python definition boundaries when parseable."""
    lines = content.splitlines()
    if not lines:
        return
    symbols = python_symbols(path, content)
    boundaries = {1, len(lines) + 1}
    for start, end, _ in symbols:
        boundaries.add(max(1, start))
        boundaries.add(min(len(lines) + 1, end + 1))
    spans = sorted(boundaries)
    starts = {}
    for start, end, name in symbols:
        starts.setdefault(start, []).append((end-start,name,end))
    active = []
    for left, right in zip(spans, spans[1:]):
        if left >= right:
            continue
        for item in starts.get(left, ()):
            heapq.heappush(active, item)
        while active and active[0][2] < right - 1:
            heapq.heappop(active)
        symbol = active[0][1] if active else ''
        cursor = left
        while cursor < right:
            end = cursor
            size = len(lines[cursor - 1])
            while end + 1 < right and end - cursor + 1 < CHUNK_LINES:
                additional = len(lines[end]) + 1
                if size + additional > CHUNK_CHARS:
                    break
                size += additional
                end += 1
            body = '\n'.join(lines[cursor - 1:end])
            yield {
                'path': path, 'start': cursor, 'end': end, 'body': body,
                'symbol': symbol, 'key': chunk_key(path, cursor, end, symbol, body),
            }
            if end >= right - 1:
                break
            # A bounded overlap for natural flow, without crossing a symbol boundary.
            cursor = max(cursor + 1, end - 5) if end - cursor >= 12 else end + 1


def budget_sources(rows: list[dict], limit: int = MAX_SOURCES) -> list[dict]:
    """Build the exact excerpts used for preview and chat, with a byte-based cap."""
    chosen = []
    remaining = EVIDENCE_BYTES
    intervals: dict[str, list[tuple[int, int]]] = {}
    seen = set()
    for row in rows:
        path, key = row['path'], row['key']
        if key in seen:
            continue
        start, end = int(row['start']), int(row['end'])
        length = end - start + 1
        if any(max(0, min(end, b) - max(start, a) + 1) >= .65 * length for a, b in intervals.get(path, [])):
            continue
        # Very long single lines are clipped; line numbers stay anchored to the code.
        excerpt = row['body']
        shown = excerpt.encode('utf-8')[:CHUNK_CHARS].decode('utf-8', errors='ignore')
        if len(shown.encode('utf-8')) > remaining:
            continue
        if not shown.strip():
            continue
        shown_end = start + len(shown.splitlines()) - 1
        if shown.endswith('\n'):
            shown_end = min(end, shown_end)
        chosen.append({
            'id': len(chosen) + 1, 'key': key, 'path': path, 'start': start,
            'end': min(end, shown_end), 'excerpt': shown,
            'symbol': row.get('symbol', ''), 'truncated': shown != excerpt,
        })
        seen.add(key)
        intervals.setdefault(path, []).append((start, min(end, shown_end)))
        remaining -= len(shown.encode('utf-8'))
        if remaining < 64 or len(chosen) >= limit:
            break
    return chosen


def numbered_evidence(sources: list[dict]) -> str:
    blocks = []
    for source in sources:
        label = f"[{source['id']}] {source['path']}:{source['start']}-{source['end']}"
        if source.get('symbol'):
            label += f" ({source['symbol']})"
        lines = '\n'.join(f"{source['start'] + i}: {line}" for i, line in enumerate(source['excerpt'].splitlines()))
        if source.get('truncated'):
            lines += '\n[Excerpt clipped by the evidence budget.]'
        blocks.append(label + '\n' + lines)
    return '\n\n'.join(blocks)


_CITATION = re.compile(r'\[(\d{1,18}(?:\s*[,;–-]\s*\d{1,18})*)\]')


def citation_validation(answer: str, sources: list[dict]) -> dict:
    allowed = {s['id'] for s in sources}
    cited = {int(number) for group in _CITATION.findall(answer) for number in re.findall(r'\d+', group)}
    invalid = sorted(cited - allowed)
    return {'invalid_citations': invalid, 'citation_status': 'invalid' if invalid else 'valid' if cited else 'none'}
