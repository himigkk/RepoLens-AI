"""Change Guard: deterministic comparison of screened source snapshots."""
from __future__ import annotations

import difflib
import hashlib
import inspect
import heapq
from functools import lru_cache
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from . import __version__
from .change_graph import CodeGraph, Edge, PY_EXT, JS_EXT, suffix
from .indexer import bounded, local_files, MAX_FILES, MAX_TOTAL
from .privacy import contains_secret
from .review import _code, _text

MAX_CHANGED_FILES = 160
MAX_DIFF_FILES = 70
MAX_DIFF_LINES = 2500
MAX_DIFF_WORK = 6_000_000
MAX_HUNKS = 12
MAX_CHANGED_SYMBOLS = 240
MAX_IMPACT = 160
MAX_TESTS = 100
MAX_DEPTH = 4
MAX_LINE_TEXT = 240
MAX_CHECKS = 100


@dataclass
class Snapshot:
    files: dict[str, str]
    label: str
    excluded_count: int = 0
    excluded: list[dict] = field(default_factory=list)
    revision: str | None = None
    commit: str | None = None

    def fingerprint(self):
        h=hashlib.sha256()
        for path,body in sorted(self.files.items()):
            # Delimit path and content hash; no absolute paths or secrets.
            h.update(json.dumps([path,hashlib.sha256(body.encode('utf-8')).hexdigest()],ensure_ascii=True,separators=(',',':')).encode())
            h.update(b'\n')
        h.update(str(self.excluded_count).encode())
        return h.hexdigest()

    def public(self):
        return {'label':self.label,'files':len(self.files),'excluded_count':self.excluded_count,
                'fingerprint':self.fingerprint(),'revision':self.revision,'commit':self.commit}


def local_snapshot(path: Path, label: str = 'Local folder') -> Snapshot:
    report={}
    files=dict(bounded(local_files(path, report=report)))
    return Snapshot(files,label,report.get('excluded_count',0),report.get('excluded',[]))


def _scope_uncertain(snap):
    # The importer retains only a bounded, possibly redacted exclusion list.
    # An equal count is not evidence that the underlying scope is equal.
    return (snap.excluded_count != len(snap.excluded)
            or any('<redacted' in row.get('path','') or row.get('path') in {'<unreadable directory>','<invalid archive path>'}
                   or '?' in row.get('path','') for row in snap.excluded))


def _excluded_paths(snap):
    # Index captured directory/file labels once rather than re-scanning up to
    # 200 entries for every one-sided file in a large comparison.
    return {row['path'].rstrip('/') for row in snap.excluded if row.get('path')}


def _known_exclusion(path, excluded):
    # Excluded entries can include pruned directories, including the root.
    if '<root>' in excluded:return True
    while path:
        if path in excluded:return True
        path=path.rpartition('/')[0]
    return False


def _manifest(snap):
    return sorted((row.get('path',''),row.get('reason','')) for row in snap.excluded)


def _check_snapshot(s):
    if len(s.files)>MAX_FILES or sum(len(body.encode('utf-8')) for body in s.files.values())>MAX_TOTAL:
        raise ValueError('Snapshot exceeds comparison limits.')


def _line_count(body):
    return len(body.splitlines()) if body is not None else 0


def _short(text):
    return text if len(text)<=MAX_LINE_TEXT else text[:MAX_LINE_TEXT]+'…'


def _diff(before, after, with_hunks):
    # Exact file equality is checked before calling this. The work bound avoids
    # pathological quadratic SequenceMatcher inputs on large repetitive files.
    a=before.splitlines();b=after.splitlines()
    if not with_hunks or len(a)>MAX_DIFF_LINES or len(b)>MAX_DIFF_LINES or len(a)*len(b)>MAX_DIFF_WORK:
        return {'added_lines':None,'removed_lines':None,'hunks':[],'diff_limited':True}
    matcher=difflib.SequenceMatcher(None,a,b,autojunk=True)
    ops=matcher.get_opcodes()
    added=sum(j2-j1 for tag,i1,i2,j1,j2 in ops if tag in {'replace','insert'})
    removed=sum(i2-i1 for tag,i1,i2,j1,j2 in ops if tag in {'replace','delete'})
    changes=[x for x in ops if x[0]!='equal']
    hunks=[]
    truncated=len(changes)>MAX_HUNKS
    for tag,i1,i2,j1,j2 in changes[:MAX_HUNKS]:
        old=[{'line':i+1,'text':_short(a[i])} for i in range(i1,min(i2,i1+8))]
        new=[{'line':i+1,'text':_short(b[i])} for i in range(j1,min(j2,j1+8))]
        clipped=(i2-i1>8 or j2-j1>8)
        truncated|=clipped
        hunks.append({'old_start':i1+1,'old_count':i2-i1,'new_start':j1+1,'new_count':j2-j1,
                      'old':old,'new':new,'truncated':clipped})
    # Whitespace/line-ending changes may affect a digest but not line splitting.
    return {'added_lines':added,'removed_lines':removed,'hunks':hunks,
            'diff_limited':truncated,'line_text_equal':not changes and before!=after}


def _contracts(graph,node):
    return sorted(graph.routes_by_target.get(node,()))


def _node_change(before,after,old,new):
    a=old.nodes.get(before) if before else None
    b=new.nodes.get(after) if after else None
    if a is None:
        return {'node':b.public(),'status':'after-only','signature_changed':False,'route_changed':False,'side':'after'}
    if b is None:
        return {'node':a.public(),'status':'before-only','signature_changed':False,'route_changed':False,'side':'before'}
    sig=a.signature!=b.signature
    route=_contracts(old,a.id)!=_contracts(new,b.id)
    if a.body==b.body and not sig and not route:
        return None
    return {'node':b.public(),'status':'modified','signature_changed':sig,'route_changed':route,'side':'after',
            'before_start':a.start,'before_end':a.end}


def _edge_public(edge: Edge, side: str, graphs, lines):
    g=graphs[side]
    n1=g.nodes[edge.source]
    n2=g.nodes[edge.target]
    # A missing opposite-side file may have been screened out. Retain the
    # static location but withhold raw snippets in one-sided graph witnesses.
    withheld=edge.path not in graphs['after' if side=='before' else 'before'].files
    body=[] if withheld else lines(side,edge.path)
    lo=max(0,edge.line-2);hi=min(len(body),edge.line+1)
    excerpt=[{'line':i+1,'text':_short(body[i])} for i in range(lo,hi)]
    return {**edge.public(),'side':side,'from_node':n1.public(),'to_node':n2.public(),'excerpt':excerpt,'excerpt_withheld':withheld}


def _path_confidence(chain):
    # A resolved import identifies a real static dependency, but impact of a
    # whole module on an importer remains a potential rather than runtime fact.
    return 'candidate' if any(e.confidence!='resolved' or e.kind=='import' for e,_ in chain) else 'resolved'


def compare(before: Snapshot, after: Snapshot, ci: dict | None = None, *, after_only: bool = False):
    """Report what changed and bounded, source-linked potential impact.

    Imports/calls/routes are retained from both sides; old references matter
    for removed declarations. Nothing runs, no model is called, and no
    screened code is written to a new database.
    """
    _check_snapshot(before);_check_snapshot(after)
    old=CodeGraph(before.files)
    # Identical screened source can share a read-only graph. Exclusion metadata
    # still belongs to each snapshot separately.
    new=old if before.files==after.files else CodeGraph(after.files)
    graphs={'before':old,'after':new}
    @lru_cache(maxsize=4)
    def source_lines(side,path):
        return graphs[side].files.get(path,'').splitlines()
    before_uncertain=_scope_uncertain(before);after_uncertain=_scope_uncertain(after)
    scope_uncertain=before_uncertain or after_uncertain
    scope_changed=(before.excluded_count!=after.excluded_count or _manifest(before)!=_manifest(after))
    excluded_before=_excluded_paths(before);excluded_after=_excluded_paths(after)
    before_only=before.files.keys()-after.files.keys();after_only_paths=after.files.keys()-before.files.keys()
    known_before={p for p in after_only_paths if _known_exclusion(p,excluded_before)}
    known_after={p for p in before_only if _known_exclusion(p,excluded_after)}
    uncertain_before=set(after_only_paths) if before_uncertain else known_before
    uncertain_after=set(before_only) if after_uncertain else known_after
    known_absences=known_before | known_after
    uncertain_absences=uncertain_before | uncertain_after
    changed_paths=sorted(p for p in set(before.files)|set(after.files) if before.files.get(p)!=after.files.get(p))
    statuses=Counter()
    changed_files=[]
    for index,path in enumerate(changed_paths):
        a,b=before.files.get(path),after.files.get(path)
        status='modified' if a is not None and b is not None else 'before-only' if b is None else 'after-only'
        statuses[status]+=1
        if index>=MAX_CHANGED_FILES:continue
        row={'path':path,'status':status,'before_lines':_line_count(a),'after_lines':_line_count(b),
             'other_side_excluded':path in known_absences,
             'other_side_uncertain':path in uncertain_absences,
             'graph_supported':path in old.modules or path in new.modules}
        if a is not None and b is not None:
            row.update(_diff(a,b,index<MAX_DIFF_FILES))
        else:
            # One side may be screened out. Do not copy its old/raw body into a diff.
            row.update({'added_lines':None,'removed_lines':None,'hunks':[],'diff_limited':True})
        changed_files.append(row)
    changed_set=set(changed_paths)
    changed_symbols=[]
    seeds=set()
    # Do not mark missing symbols as deletions if the parser skipped that side.
    old_parsed={x.path for x in old.scans}
    new_parsed={x.path for x in new.scans}
    for path in changed_paths:
        if path in old.modules:seeds.add(old.modules[path])
        if path in new.modules:seeds.add(new.modules[path])
    for id in sorted(set(old.nodes)|set(new.nodes)):
        n=old.nodes.get(id) or new.nodes[id]
        if n.kind=='module' or n.path not in changed_set:continue
        if (n.path in uncertain_absences
            or n.path in before.files and n.path not in old_parsed
            or n.path in after.files and n.path not in new_parsed):
            continue
        change=_node_change(id if id in old.nodes else None,id if id in new.nodes else None,old,new)
        if change:
            changed_symbols.append(change)
            seeds.add(id)
    # Follow each snapshot independently, never fabricate a chain by combining
    # one old edge and one new edge that did not coexist in either revision.
    best={}
    for side,g in ([('after',new)] if after_only else [('after',new),('before',old)]):
        reverse=defaultdict(list)
        for edge in g.edges:
            reverse[edge.target].append(edge)
        local={}
        queue=[]
        counter=0
        for seed in sorted(seeds.intersection(g.nodes)):
            priority=1 if g.nodes[seed].kind=='module' else 0
            local[seed]=(priority,0,[])
            heapq.heappush(queue,(priority,0,counter,seed));counter+=1
        while queue:
            weak,depth,_,node=heapq.heappop(queue)
            current=local[node]
            if (weak,depth)!=(current[0],current[1]) or depth>=MAX_DEPTH:continue
            for edge in reverse.get(node,()):
                if edge.source in seeds:continue
                candidate=max(weak,int(edge.confidence!='resolved' or edge.kind=='import'))
                nd=depth+1
                prev=local.get(edge.source)
                if prev is not None and (prev[0],prev[1])<=(candidate,nd):continue
                chain=[*current[2],(edge,side)]
                local[edge.source]=(candidate,nd,chain)
                heapq.heappush(queue,(candidate,nd,counter,edge.source));counter+=1
        for id,value in local.items():
            previous=best.get(id)
            if previous is None or value[:2]<previous[:2]:
                best[id]=value
    impacted=[(n,v) for n,v in best.items() if n not in seeds]
    impacted.sort(key=lambda pair:(pair[1][0],pair[1][1],pair[0]))
    def item(id,v):
        side=v[2][0][1] if v[2] else 'after'
        node=graphs[side].nodes.get(id) or new.nodes.get(id) or old.nodes[id]
        return {'node':node.public(),'side':side,'distance':v[1],'confidence':'candidate' if v[0] else 'resolved',
                'chain':[_edge_public(edge,side,graphs,source_lines) for edge,side in reversed(v[2])]}
    # Distinguish discoverable test functions/cases from helper declarations.
    # An impacted helper may justify a file-level test candidate, not an
    # invented runnable test name.
    def is_specific_test(n):
        return n.kind=='test' or (n.kind in {'function','method'} and n.name.rsplit('.',1)[-1].startswith('test'))
    candidates={}
    fallback={}
    def add_test(id,v):
        node=new.nodes.get(id) or old.nodes[id]
        if not node.test:return
        if is_specific_test(node):
            existing=candidates.get(id)
            if existing is None or v[:2]<existing[:2]:candidates[id]=v
        else:
            module=new.modules.get(node.path) or old.modules.get(node.path)
            if module:
                existing=fallback.get(node.path)
                if existing is None or v[:2]<existing[1][:2]:fallback[node.path]=(module,v)
    for id,v in impacted:add_test(id,v)
    for changed in changed_symbols:
        if changed['node']['test'] and changed['side']=='after':
            add_test(changed['node']['id'],(1,0,[]))
    for path in changed_paths:
        mod=new.modules.get(path)
        if mod and new.nodes[mod].test:
            fallback.setdefault(path,(mod,(1,0,[])))
    named_paths={(new.nodes.get(i) or old.nodes[i]).path for i in candidates}
    tests=list(candidates.items())
    tests.extend((i,v) for p,(i,v) in fallback.items() if p not in named_paths)
    tests.sort(key=lambda p:(0 if p[1][1]==0 else 1,p[1][0],p[1][1],p[0]))
    test_items=[item(n,v) for n,v in tests[:MAX_TESTS]]
    for x in test_items:
        x['status']=('not indexed after' if x['node']['id'] not in new.nodes else
                     'not run' if x['node']['path'] in new_parsed else 'not parsed after')
        if x['node']['kind']=='module':
            x['confidence']='candidate'
            x['file_level']=True
        else:x['file_level']=False
    changed_headers={c['node']['id'] for c in changed_symbols if c['signature_changed']}
    mismatch_edges=[]
    mismatch_seen=set()
    @lru_cache(maxsize=256)
    def signature(params):
        if params is None:return None
        try:
            return inspect.Signature([inspect.Parameter(name,getattr(inspect.Parameter,kind),
                default=inspect.Parameter.empty if required else None)
                for name,kind,required in params])
        except (TypeError,ValueError,AttributeError):return None
    @lru_cache(maxsize=4096)
    def accepts(params,count,names):
        sig=signature(params)
        if sig is None:return None
        try:
            sig.bind(*([None]*count),**dict.fromkeys(names))
            return True
        except TypeError:return False
    for edge,count,names in new.call_shapes:
        if edge.target not in changed_headers or edge.target not in old.nodes:continue
        if accepts(old.nodes[edge.target].parameters,count,names) is True and accepts(new.nodes[edge.target].parameters,count,names) is False:
            key=(edge.path,edge.line,edge.target)
            if key in mismatch_seen:continue
            mismatch_seen.add(key)
            mismatch_edges.append(edge)
    mismatch_edges.sort(key=lambda e:(e.path,e.line,new.nodes[e.target].name))
    mismatch_count=len(mismatch_edges)
    mismatches=[{'kind':'python-call-binding','message':'Call shape matched the prior declaration but does not bind to the new declaration.',
                 'confidence':'resolved','call':_edge_public(edge,'after',graphs,source_lines),
                 'before_declaration':old.nodes[edge.target].public(),'after_declaration':new.nodes[edge.target].public()}
                for edge in mismatch_edges[:100]]
    # Dynamic export/attribute hooks can affect users without a syntactic
    # caller. Surface this blind spot rather than showing "no impact" as safe.
    dynamic_risks=[]
    hook_names={'__getattr__','__getattribute__','__setattr__','__delattr__','__import__'}
    for change in changed_symbols:
        node=change['node']
        if node['name'].rsplit('.',1)[-1] in hook_names:
            dynamic_risks.append({'path':node['path'],'line':node['start'],'side':change['side'],
                'kind':'dynamic-hook','message':'Dynamic export or attribute hook changed. Downstream references may be invisible to static analysis.'})
    changed_ids={c['node']['id'] for c in changed_symbols}
    seen_risks={(x['path'],x['line'],x['side']) for x in dynamic_risks}
    for side,g in [('after',new),('before',old)]:
        for scan in g.scans:
            if scan.path not in changed_set:continue
            for call in scan.calls:
                if call.attr not in {'getattr','setattr','delattr','__import__','import_module','eval','exec'} or call.scope not in changed_ids:continue
                key=(scan.path,call.line,side)
                if key in seen_risks:continue
                seen_risks.add(key)
                dynamic_risks.append({'path':scan.path,'line':call.line,'side':side,'kind':'dynamic-call',
                    'message':'Dynamic call inside a changed declaration; static links may miss its targets.'})
    unknown_paths={p for p in changed_paths if p in uncertain_absences
                         or (p in before.files and p not in old_parsed)
                         or (p in after.files and p not in new_parsed)}
    # Report newly detected parser syntax errors only where the prior eligible
    # file parsed successfully or was absent from a sufficiently known scope.
    syntax_regressions=[{'path':p,'line':new.syntax_errors[p]}
                        for p in changed_paths if p in new.syntax_errors
                        and (p in old_parsed or p not in before.files and p not in uncertain_before)]
    current_test_candidates=sum(id in new.nodes and new.nodes[id].path in new_parsed for id,_ in tests)
    unknown_paths.update(x['path'] for x in dynamic_risks)
    changed_unparsed=len(unknown_paths)
    warnings=[
        'Impact is a static candidate analysis, not a proof of runtime behavior or safety.',
        'Before-only/after-only entries reflect screened snapshots, not confirmed filesystem deletions or additions.',
        'Imports, names, HTTP route templates and annotations can miss dynamic or generated dependencies.',
        'Tests are suggestions only. RepoLens did not execute any repository code.',
    ]
    if after_only:warnings.append('Crash Lens follows only current-snapshot impact paths; before-only links do not replace them.')
    if before.excluded_count or after.excluded_count:
        warnings.append('Some entries were excluded by privacy rules or scope; missing evidence is not proof of no impact.')
    if scope_changed or scope_uncertain:
        warnings.append('Screened exclusion scope differs or cannot be fully compared. Review scope before interpreting absence.')
    if changed_unparsed:warnings.append('Some changed files are unsupported, unparsed or contain changed dynamic behavior; their downstream impact is unknown.')
    limited=(old.limited or new.limited or len(changed_paths)>MAX_CHANGED_FILES or len(changed_symbols)>MAX_CHANGED_SYMBOLS
             or len(syntax_regressions)>100 or len(impacted)>MAX_IMPACT or len(tests)>MAX_TESTS or mismatch_count>100 or len(dynamic_risks)>100 or any(x['diff_limited'] for x in changed_files if x['status']=='modified'))
    if limited:warnings.append('Analysis or display limits were reached. The report is partial.')
    if any(v[1]>=MAX_DEPTH for _,v in impacted):warnings.append('Transitive impact is bounded to four graph steps.')
    result={'version':__version__,'before':before.public(),'after':after.public(),'summary':{
         'changed_files':len(changed_paths),'changed_code_files':sum(suffix(p) in PY_EXT|JS_EXT for p in changed_paths),'modified':statuses['modified'],'before_only':statuses['before-only'],'after_only':statuses['after-only'],
         'changed_symbols':len(changed_symbols),'signature_changes':sum(x['signature_changed'] for x in changed_symbols),
         'route_changes':sum(x['route_changed'] for x in changed_symbols),'contract_mismatches':mismatch_count,
         'impacted_nodes':len(impacted),'test_candidates':len(tests),'current_test_candidates':current_test_candidates,
         'new_syntax_errors':len(syntax_regressions),'scope_changed':scope_changed,'scope_uncertain':scope_uncertain,
         'unknown_changed_files':changed_unparsed,'dynamic_risks':len(dynamic_risks),'limited':bool(limited)},
         'changed_files':changed_files,'changed_symbols':changed_symbols[:MAX_CHANGED_SYMBOLS],
         'impact':[item(n,v) for n,v in impacted[:MAX_IMPACT]],'tests':test_items,'contract_mismatches':mismatches,'dynamic_risks':dynamic_risks[:100],
         'syntax_regressions':syntax_regressions[:100],
         'graph':{'before':old.diagnostics(),'after':new.diagnostics()},
         'ci':ci or {'status':'not requested','checks':[],'head_sha':after.commit},
         'warnings':warnings}
    return result


def _comparison_worker(connection, before: Snapshot, after: Snapshot, ci, after_only=False):
    """Fixed RepoLens worker, never a command or module from analyzed code."""
    try:
        connection.send(('ok', compare(before,after,ci,after_only=after_only)))
    except Exception:
        # Worker diagnostics can contain untrusted text; do not echo it.
        try:connection.send(('error',None))
        except (OSError, IOError):pass
    finally:
        connection.close()


def compare_isolated(before: Snapshot, after: Snapshot, ci: dict | None = None, timeout: float = 35.0, *, after_only: bool = False):
    """Isolate native parsing and enforce a wall-clock budget on analysis.

    Spawn an owned process using only already screened text and our fixed
    comparison function. A parser crash or time limit cannot take down
    the long-lived HTTP application. Does not launch repository code.
    """
    import multiprocessing as mp
    _check_snapshot(before);_check_snapshot(after)
    context=mp.get_context('spawn')
    read,write=context.Pipe(duplex=False)
    worker=context.Process(target=_comparison_worker,args=(write,before,after,ci,after_only),daemon=True)
    try:
        worker.start()
        write.close()
        if not read.poll(timeout):
            raise ValueError('Static comparison exceeded the 35-second analysis limit. Select a smaller change.')
        try:status,result=read.recv()
        except (EOFError,OSError) as exc:
            raise ValueError('Static comparison worker stopped unexpectedly; no safety verdict was produced.') from None
        if status!='ok':
            raise ValueError('Static comparison worker could not finish; no safety verdict was produced.')
        return result
    except (OSError, RuntimeError) as exc:
        raise ValueError('Static comparison worker could not start or communicate.') from None
    finally:
        write.close()
        read.close()
        if worker.pid is not None:
            worker.join(timeout=1)
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=3)
                if worker.is_alive():
                    worker.kill()
                    worker.join(timeout=1)
            worker.close()


def metadata_report(report: dict):
    """Recursively remove excerpts and diff bodies. Keep verified locations."""
    def clean(x):
        if isinstance(x,list):return [clean(value) for value in x]
        if isinstance(x,dict):return {k:clean(v) for k,v in x.items() if k not in {'excerpt','old','new','hunks'}}
        return x
    return clean(report)


def markdown_passport(report: dict):
    r=metadata_report(report);s=r['summary']
    lines=['# RepoLens AI — Change Guard passport','',
           f'- Version: {r["version"]}',
           f'- Before fingerprint: {_code(r["before"]["fingerprint"])}',
           f'- After fingerprint: {_code(r["after"]["fingerprint"])}',
           f'- Screened files: {r["before"]["files"]} → {r["after"]["files"]}; excluded entries: {r["before"]["excluded_count"]} → {r["after"]["excluded_count"]}',
           f'- Changed files: {s["changed_files"]}; declaration changes: {s["changed_symbols"]}; header changes: {s["signature_changes"]}; route changes: {s["route_changes"]}',
           f'- Impact candidates: {s["impacted_nodes"]}; test candidates: {s["test_candidates"]}; changed files with unknown impact: {s["unknown_changed_files"]}',
           '- Repository code executed by RepoLens: **no**',
           '- Runtime safety/approval: **not established**','']
    context=r.get('context',{})
    if context.get('repository'):
        lines.append('- GitHub repository: '+_code(str(context['repository'])))
    if context.get('number'):
        lines.append('- Pull request: #'+str(context['number']))
    for side in ['before','after']:
        if r[side].get('commit'):lines.append(f'- {side.title()} GitHub commit: {_code(r[side]["commit"])}')
    lines += ['','## Changed files (screened view)','']
    for f in r['changed_files']:
        lines.append(f'- {_code(f["path"])} — {_text(f["status"])}'+(' (other side excluded)' if f['other_side_excluded'] else ' (other side uncertain)' if f.get('other_side_uncertain') else ''))
    lines += ['','## Changed declarations','']
    for c in r['changed_symbols']:
        n=c['node']
        flags=('; header changed' if c['signature_changed'] else '')+('; HTTP route changed' if c['route_changed'] else '')
        lines.append(f'- {_code(n["path"]+":"+str(n["start"]))} {_code(n["name"])} — {_text(c["status"])}{flags}')
    lines += ['','## Candidate contract regressions','']
    for m in r.get('contract_mismatches',[]):
        e=m['call'];d=m['after_declaration']
        lines.append(f'- {_code(e["path"]+":"+str(e["line"]))}: {_text(m["message"])} New declaration {_code(d["path"]+":"+str(d["start"]))}.')
    if not r.get('contract_mismatches'):lines.append('No supported new call-binding mismatch detected; other regressions may exist.')
    if r.get('syntax_regressions'):
        lines += ['','## Newly detected parser syntax errors','']
        for finding in r['syntax_regressions']:
            loc=finding['path']+(':'+str(finding['line']) if finding['line'] is not None else '')
            lines.append('- '+_code(loc)+' — supported parser rejected the after source.')
    if r.get('dynamic_risks'):
        lines += ['','## Unknown dynamic impact','']
        for d in r['dynamic_risks']:
            lines.append(f'- {_code(d["path"]+":"+str(d["line"]))} ({_text(d["side"])}): {_text(d["message"])}')
    lines += ['','## Candidate impact paths','']
    def route_string(x):
        chain=x['chain']
        if not chain:return 'changed itself'
        return ' → '.join(f'{_code(e["path"]+":"+str(e["line"]))} ({_text(e["kind"])}, {_text(e["side"])}, {_text(e["confidence"])})' for e in chain)
    for x in r['impact'][:80]:
        n=x['node'];lines.append(f'- {_code(n["path"]+":"+str(n["start"]))} {_code(n["name"])} — {_text(x["confidence"])}: {route_string(x)}')
    lines += ['','## Test candidates (not executed)','']
    for x in r['tests']:
        n=x['node']
        status={'not run':'not run by RepoLens','not indexed after':'not indexed in after snapshot','not parsed after':'not parsed in after snapshot'}[x['status']]
        lines.append(f'- {_code(n["path"]+":"+str(n["start"]))} {_code(n["name"])}'+(' (file-level candidate)' if x.get('file_level') else '')+f': {route_string(x)} — **{status}**')
    lines += ['','## CI evidence','',f'- Status: {_text(r["ci"]["status"])}']
    for c in r['ci'].get('checks',[]):
        lines.append(f'- {_code(c["name"])} — {_text(c["status"])} / {_text(c.get("conclusion") or "unknown")}'+(f' (check #{c["id"]})' if c.get('id') else ''))
    lines += ['','## Limits and sharing','',*['- '+_text(w) for w in r['warnings']],
              '- No source excerpts, absolute paths or model prompts included. Relative filenames, symbols and CI labels can still be sensitive; inspect before sharing.','']
    return '\n'.join(lines)
