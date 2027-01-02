"""Crash Lens: correlate selected trace locations with screened source snapshots.

Raw traces are parsed in the browser, never accepted by this module or API.
A location and static finding are evidence, not proof of a runtime cause.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict, OrderedDict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from . import __version__
from .change_guard import Snapshot, MAX_LINE_TEXT
from .privacy import contains_secret, has_unsafe_path_controls
from .review import _code, _text

MAX_FRAMES = 50
MAX_FINDINGS = 80
MAX_RELATED_TESTS = 60
MAX_CACHED_SOURCE_FILES = 4
TRACE_EXTENSIONS = ('.py', '.pyw', '.js', '.jsx', '.ts', '.tsx', '.mjs', '.cjs')


class CrashBodyLimit:
    """Bound JSON bodies before parsing, including chunked local requests."""
    def __init__(self, app):
        self.app=app

    async def __call__(self, scope, receive, send):
        if scope['type']!='http' or scope['method']!='POST' or not scope['path'].startswith('/api/crash-lens/'):
            return await self.app(scope,receive,send)
        declared=dict(scope['headers']).get(b'content-length')
        if declared and (not declared.isdigit() or len(declared)>8 or int(declared)>65536):
            return await JSONResponse({'detail':'Crash Lens request is too large.'},status_code=413)(scope,receive,send)
        data=bytearray()
        while True:
            msg=await receive()
            if msg['type']=='http.disconnect':
                return
            body=msg.get('body',b'')
            if len(data)+len(body)>65536:
                return await JSONResponse({'detail':'Crash Lens request is too large.'},status_code=413)(scope,receive,send)
            data.extend(body)
            if not msg.get('more_body',False):
                break
        delivered=False
        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered=True
            return {'type':'http.request','body':bytes(data),'more_body':False}
        return await self.app(scope,replay,send)



class StrictModel(BaseModel):
    # Unknown fields (e.g. raw messages, source snippets) are rejected.
    model_config = ConfigDict(extra='forbid', strict=True)


class CrashSelection(StrictModel):
    kind: Literal['demo', 'snapshot', 'working'] = 'demo'
    demo_stage: Literal['broken', 'repaired'] = 'broken'
    current_id: int | None = Field(default=None, ge=1, le=9_223_372_036_854_775_807)
    baseline_id: int | None = Field(default=None, ge=1, le=9_223_372_036_854_775_807)


class TraceLocation(StrictModel):
    frame_no: int = Field(ge=1, le=MAX_FRAMES)
    path: str = Field(min_length=1, max_length=512)
    line: int = Field(ge=1, le=10_000_000)
    language: Literal['python', 'node']
    match: Literal['relative-exact', 'suffix-candidate', 'basename-candidate', 'user-selected']


class CrashRequest(StrictModel):
    selection: CrashSelection
    prepared_key: str = Field(pattern=r'^[a-f0-9]{64}$')
    locations: list[TraceLocation] = Field(default_factory=list, max_length=MAX_FRAMES)
    unresolved_count: int = Field(default=0, ge=0, le=MAX_FRAMES)
    truncated: bool = False
    snapshot_attested: bool = False


def supported_path(path: str) -> bool:
    # Never resolve a supplied trace-derived path against the filesystem.
    # This is an exact dictionary key only, with conservative canonical rules.
    if not path or len(path) > 512 or path.startswith('/') or '\\' in path:
        return False
    if has_unsafe_path_controls(path) or ':' in path:
        return False
    if any(part in ('', '.', '..') for part in path.split('/')):
        return False
    return path.lower().endswith(TRACE_EXTENSIONS) and not contains_secret(path)


def inventory(snapshot: Snapshot):
    return [{'path': path, 'lines': len(body.splitlines())}
            for path, body in sorted(snapshot.files.items()) if supported_path(path)]


def _prepared_key(selection, current, baseline, current_meta, baseline_meta):
    # A content fingerprint deliberately omits exclusion path/reason details.
    # Preparation must also bind that screened manifest so an exclusion swap
    # with the same count cannot silently change comparison semantics.
    def identity(snapshot, meta):
        if snapshot is None:
            return None
        excluded=sorted(json.dumps(row,sort_keys=True,ensure_ascii=True,separators=(',',':')) for row in snapshot.excluded)
        return [meta['fingerprint'],snapshot.revision,snapshot.commit,excluded]
    fields=[selection.model_dump(),identity(current,current_meta),identity(baseline,baseline_meta)]
    return hashlib.sha256(json.dumps(fields,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def prepared_key(selection: CrashSelection, current: Snapshot, baseline: Snapshot | None) -> str:
    return _prepared_key(selection,current,baseline,current.public(),baseline.public() if baseline else None)


def prepared_view(selection: CrashSelection, current: Snapshot, baseline: Snapshot | None):
    current_meta=current.public()
    baseline_meta=baseline.public() if baseline else None
    return {'prepared_key': _prepared_key(selection,current,baseline,current_meta,baseline_meta),
            'current':current_meta,'baseline':baseline_meta,'files':inventory(current)}


class SourceView:
    """Small request-local line cache; never opens paths or persists snippets."""
    def __init__(self,snapshot:Snapshot):
        self.snapshot=snapshot
        self._rows=OrderedDict()

    def rows(self,path):
        if path in self._rows:
            self._rows.move_to_end(path)
            return self._rows[path]
        if path not in self.snapshot.files or not supported_path(path):
            return None
        # Keep only a handful of files: splitting a large text into individual
        # Python strings costs substantially more RAM than its original bytes.
        if len(self._rows)>=MAX_CACHED_SOURCE_FILES:self._rows.popitem(last=False)
        rows=self.snapshot.files[path].splitlines()
        self._rows[path]=rows
        return rows

    def excerpt(self,path,line,radius=2,end=None):
        rows=self.rows(path)
        if rows is None:return []
        start=max(1,line-radius)
        finish=min(len(rows),end if end is not None else line+radius,start+7)
        return [{'line':i,'text':rows[i-1][:MAX_LINE_TEXT]+('…' if len(rows[i-1])>MAX_LINE_TEXT else '')}
                for i in range(start,finish+1)]


def excerpt(snapshot: Snapshot, path: str, line: int, radius=2, end: int | None=None):
    return SourceView(snapshot).excerpt(path,line,radius,end)


def _node_at(node, location):
    return (node and node.get('kind') != 'module' and node.get('path') == location.path
            and node.get('start', 0) <= location.line <= node.get('end', -1))


def _edge_at(edge, loc):
    return (edge.get('path') == loc.path and edge.get('line') == loc.line
            or _node_at(edge.get('from_node'), loc) or _node_at(edge.get('to_node'), loc))


def _safe_ref(node):
    return {'path': node['path'], 'line': node['start'], 'name': node['name']}


def _related_tests(report, locations, linked_ids):
    result=[]
    seen=set()
    for item in report.get('tests', []):
        if item.get('side') != 'after' or item.get('status') != 'not run':
            continue
        node=item['node']
        chain=item.get('chain', [])
        ids={node.get('id')} | {e.get('source') for e in chain} | {e.get('target') for e in chain}
        # Test relevance is tied to a trace frame or the exact matched static
        # finding's nodes, rather than all tests in an unrelated file diff.
        if not (ids & linked_ids or any(_node_at(node, l) or any(_edge_at(e,l) for e in chain) for l in locations)):
            continue
        key=(node['path'],node['start'],node['name'])
        if key in seen:
            continue
        seen.add(key)
        result.append({**_safe_ref(node),'status':'not run','confidence':item.get('confidence','candidate'),
                       'file_level':bool(item.get('file_level')),
                       'chain':[{'path':e['path'],'line':e['line'],'kind':e['kind'],'confidence':e['confidence'],
                                 'from':_safe_ref(e['from_node']),'to':_safe_ref(e['to_node'])} for e in chain]})
    return result[:MAX_RELATED_TESTS],len(result)>MAX_RELATED_TESTS


def validate_locations(request: CrashRequest,current: Snapshot,view:SourceView | None=None):
    """Validate metadata before invoking the isolated graph worker."""
    if len(request.locations)+request.unresolved_count>MAX_FRAMES:
        raise ValueError('Too many trace frames.')
    if view is None:view=SourceView(current)
    if view.snapshot is not current:raise ValueError('The source view must match the captured snapshot.')
    total_frames=len(request.locations)+request.unresolved_count
    previous=0
    for loc in request.locations:
        if loc.frame_no>total_frames or loc.frame_no<=previous:
            raise ValueError('Invalid trace frame numbering.')
        previous=loc.frame_no
        python_path=loc.path.lower().endswith(('.py','.pyw'))
        rows=view.rows(loc.path)
        if python_path!=(loc.language=='python') or rows is None:
            raise ValueError('Unknown or invalid indexed trace location.')
        if loc.line>len(rows):
            raise ValueError('Trace line is outside the indexed source.')
    return view


def diagnose(request: CrashRequest, current: Snapshot, baseline: Snapshot | None, comparison: dict | None, *, current_view:SourceView | None=None):
    current_view=validate_locations(request,current,current_view)
    baseline_view=SourceView(baseline) if baseline else None
    locations=request.locations

    findings=[]; seen={}; frames=[]; linked_ids=set(); relation_limited=False
    matched_contract=set()
    report=comparison or {}
    changed_files={f['path']:f for f in report.get('changed_files', [])}
    contracts_by_line=defaultdict(list)
    symbols_by_path=defaultdict(list)
    impact_by_path=defaultdict(list)
    for m in report.get('contract_mismatches',[]):
        e=m['call']
        if e.get('side')=='after':contracts_by_line[(e['path'],e['line'])].append(m)
    for item in report.get('changed_symbols',[]):
        if item.get('side')=='after':symbols_by_path[item['node']['path']].append(item)
    for item in report.get('impact',[]):
        if item.get('side')=='after':impact_by_path[item['node']['path']].append(item)
    for loc in locations:
        ids=[]
        def record(key, value):
            nonlocal relation_limited
            if key not in seen:
                if len(findings)>=MAX_FINDINGS:
                    relation_limited=True
                    return
                ident=len(findings)+1
                seen[key]=ident
                findings.append({'id':ident,**value})
            if seen[key] not in ids:
                ids.append(seen[key])

        for m in contracts_by_line.get((loc.path,loc.line),()):
            edge=m['call']; decl=m['after_declaration']; old=m['before_declaration']
            if (edge.get('side')=='after' and edge['path']==loc.path and edge['line']==loc.line):
                key=('contract',loc.path,loc.line,decl['path'],decl['start'])
                matched_contract.add(key)
                linked_ids.update(x for x in (edge.get('source'),edge.get('target')) if x)
                record(key, {'kind':'call-binding','path':loc.path,'line':loc.line,
                             'declaration':_safe_ref(decl),'baseline_declaration':_safe_ref(old),
                             'before_excerpt':baseline_view.excerpt(old['path'],old['start'],0,old['end']) if baseline_view else [],
                             'after_excerpt':current_view.excerpt(decl['path'],decl['start'],0,decl['end'])})
        for item in symbols_by_path.get(loc.path,()):
            node=item['node']
            if item.get('side')!='after' or item.get('status') in ('before only','removed') or not _node_at(node,loc):
                continue
            linked_ids.add(node['id'])
            # Declaration-level correlation supports review but does not prove root cause.
            record(('declaration',node['path'],node['start'],node['name']),
                   {'kind':'changed-declaration','path':node['path'],'line':node['start'],
                    'declaration':_safe_ref(node),'header_changed':bool(item.get('signature_changed'))})
        diff=changed_files.get(loc.path)
        if diff and not diff.get('other_side_excluded'):
            if any(row['line']==loc.line for h in diff.get('hunks', []) for row in h.get('new', [])):
                record(('line',loc.path,loc.line),{'kind':'changed-line','path':loc.path,'line':loc.line})
        for item in impact_by_path.get(loc.path,()):
            if item.get('side')!='after' or not _node_at(item['node'],loc):
                continue
            node=item['node']
            linked_ids.add(node['id'])
            record(('impact',node['path'],node['start'],node['name']),
                   {'kind':'affected-declaration','path':node['path'],'line':node['start'],
                    'declaration':_safe_ref(node),'confidence':item.get('confidence','candidate'),
                    'chain':[{'path':e['path'],'line':e['line'],'kind':e['kind'],'confidence':e['confidence'],
                              'from':_safe_ref(e['from_node']),'to':_safe_ref(e['to_node'])}
                             for e in item.get('chain', [])]})
        frames.append({'id':loc.frame_no,'path':loc.path,'line':loc.line,'language':loc.language,'match':loc.match,
                       'excerpt':current_view.excerpt(loc.path,loc.line),'finding_ids':ids})

    contract_assessed=baseline is not None and any(l.language=='python' and l.path.lower().endswith('.py') for l in locations)
    tests,test_limited=_related_tests(report,locations,linked_ids)
    limited=bool(report.get('summary',{}).get('limited') or relation_limited or test_limited or request.truncated)
    warnings=[
        'Trace locations are user-selected candidates; neither path alignment nor a matching static finding proves this source produced the error.',
        'Runtime root cause, successful execution and test coverage are not established. RepoLens did not execute code or tests.',
        'No raw trace, absolute log path, exception message or code excerpt is included in the exported report.',
    ]
    if baseline is not None and not contract_assessed:
        warnings.append('Python call-binding checks are not assessed for non-Python or unselected trace locations.')
    if not locations:
        warnings.append('No trace locations selected: no change correlation or test analysis was run.')
    elif baseline is None:
        warnings.append('No baseline snapshot selected: change correlation and test paths unavailable.')
    else:
        warnings.extend(report.get('warnings', []))
    if request.selection.kind=='demo' and request.selection.demo_stage=='repaired':
        warnings.append('This demo reuses a trace captured before the repair. Repeat the runtime scenario independently.')
    if limited:
        warnings.append('Some results were limited or truncated; do not infer safety from absent findings.')
    result={'version':__version__,'kind':request.selection.kind,'demo_stage':request.selection.demo_stage if request.selection.kind=='demo' else None,
            'current':current.public(),'baseline':baseline.public() if baseline else None,
            'snapshot_attested':request.snapshot_attested,'contract_assessed':contract_assessed,'proven_cause':False,'tests_executed':False,
            'summary':{'mapped_frames':len(frames),'unresolved_frames':request.unresolved_count,
                       'contract_candidates':len(matched_contract),'related_findings':len(findings),
                       'test_candidates':len(tests),'limited':limited,
                       'unknown_changed_files':report.get('summary',{}).get('unknown_changed_files')},
            'frames':frames,'findings':findings,'tests':tests,'warnings':warnings}
    result['passport']=markdown_report(result)
    return result


def markdown_report(r):
    s=r['summary']
    lines=['# RepoLens AI — Crash Lens evidence', '',
           f'- Version: {_code(r["version"])}',
           f'- Current screened snapshot: {_code(r["current"]["fingerprint"])}',
           '- Baseline: '+(_code(r['baseline']['fingerprint']) if r['baseline'] else 'not selected'),
           '- User attests trace corresponds to current snapshot: '+('yes (not independently verified)' if r['snapshot_attested'] else 'no'),
           f'- Selected trace locations: {s["mapped_frames"]}; unresolved: {s["unresolved_frames"]}',
           '- Related supported call-binding candidates: '+(str(s['contract_candidates']) if r['contract_assessed'] else 'not assessed'),
           f'- Related test candidates: {s["test_candidates"]}; analysis limited: {str(s["limited"]).lower()}',
           '- Root cause or runtime success: **not established**',
           '- Tests or repository code executed by RepoLens: **no**','',
           '## Selected trace locations','']
    for frame in r['frames']:
        lines.append(f'- Frame #{frame["id"]}: {_code(frame["path"]+":"+str(frame["line"]))} — {_text(frame["match"])}; candidate findings: '+(', '.join(str(x) for x in frame['finding_ids']) or 'none'))
    lines += ['','## Related static findings','']
    for f in r['findings']:
        line=f'- #{f["id"]} {_code(f["path"]+":"+str(f["line"]))} — {_text(f["kind"])}'
        if f.get('declaration'):
            d=f['declaration'];line+='; declaration '+_code(d['path']+':'+str(d['line']))
        lines.append(line)
    if not r['findings']:
        lines.append('No related supported finding reported. Other causes may exist.')
    lines += ['','## Related test candidates (not executed)','']
    for t in r['tests']:
        lines.append(f'- {_code(t["path"]+":"+str(t["line"]))} {_code(t["name"])} — {_text(t["confidence"])}; not run by RepoLens')
        for e in t['chain']:
            lines.append(f'  - {_code(e["path"]+":"+str(e["line"]))} — {_text(e["kind"])} ({_text(e["confidence"])})')
    lines+=['','## Limitations','',*['- '+_text(w) for w in r['warnings']],
            '- Relative paths and names may still be sensitive. Inspect before sharing.','']
    return '\n'.join(lines)
