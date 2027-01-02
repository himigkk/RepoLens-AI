"""Model-free architecture atlas from screened text; no repository execution."""
from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath
from . import __version__
from .change_graph import CodeGraph, PY_EXT, JS_EXT, suffix, is_test
from .change_guard import Snapshot, _check_snapshot
from .review import _code
from .privacy import has_unsafe_path_controls

MAX_RELATIONS = 6000
MAX_WITNESSES = 4
MAX_CYCLE_GROUPS = 50
MAX_CYCLE_MEMBERS = 32
IMPORT_KINDS = {'import', 'import-symbol'}
ENTRY_NAMES = {'__main__.py','main.py','app.py','server.py','manage.py',
               'index.js','index.ts','index.tsx','main.js','main.ts','main.tsx',
               'server.js','server.ts','app.js','app.ts'}


def strongly_connected(vertices, edges):
    """Deterministic iterative Kosaraju; no recursion on long import chains."""
    forward={v:[] for v in vertices}
    reverse={v:[] for v in vertices}
    for a,b in edges:
        if a==b or a not in forward or b not in forward:continue
        forward[a].append(b);reverse[b].append(a)
    for v in forward:
        forward[v]=sorted(set(forward[v]));reverse[v]=sorted(set(reverse[v]))
    seen=set();order=[]
    for root in sorted(forward):
        if root in seen:continue
        seen.add(root);stack=[(root,0)]
        while stack:
            v,i=stack[-1]
            if i==len(forward[v]):
                order.append(v);stack.pop();continue
            nxt=forward[v][i];stack[-1]=(v,i+1)
            if nxt not in seen:
                seen.add(nxt);stack.append((nxt,0))
    seen.clear();groups=[]
    for root in reversed(order):
        if root in seen:continue
        seen.add(root);stack=[root];group=[]
        while stack:
            v=stack.pop();group.append(v)
            for nxt in reversed(reverse[v]):
                if nxt not in seen:
                    seen.add(nxt);stack.append(nxt)
        if len(group)>1:groups.append(sorted(group))
    return sorted(groups,key=lambda g:(-len(g),g))


def build_atlas(snapshot: Snapshot):
    _check_snapshot(snapshot)
    # A legacy saved index may predate the current Unicode path policy.
    # Omit unsafe labels here without modifying the user's stored snapshot.
    screened={p:body for p,body in snapshot.files.items() if not has_unsafe_path_controls(p)}
    unsafe_names=len(snapshot.files)-len(screened)
    graph=CodeGraph(screened)
    parsed={scan.path for scan in graph.scans}
    # All represented graph modules have bounded paths. Files not represented
    # at all due to graph limits remain in the explicit unparsed count.
    paths=sorted(graph.modules)
    ids={path:i for i,path in enumerate(paths)}
    files=[]
    for i,path in enumerate(paths):
        lang='python' if suffix(path) in PY_EXT else 'javascript' if suffix(path) in {'.js','.jsx','.mjs','.cjs'} else 'typescript'
        files.append({'id':i,'path':path,'language':lang,'parsed':path in parsed,
                      'test':is_test(path),'declarations':max(0,len(graph.by_path[path])-1),
                      'entry_hint':path in parsed and not is_test(path) and PurePosixPath(path).name.lower() in ENTRY_NAMES,
                      'incoming':0,'outgoing':0,'static_incoming':0,'static_outgoing':0,
                      'shown_incoming':0,'shown_outgoing':0})
    pairs={}
    for edge in graph.edges:
        # The evidence line belongs to the source file, never to the target.
        source=graph.nodes[edge.source].path;target=graph.nodes[edge.target].path
        if source==target or source not in ids or target not in ids or edge.path!=source:continue
        a,b=ids[source],ids[target]
        key=(a,b)
        row=pairs.get(key)
        if row is None:
            row={'from_id':a,'to_id':b,'static_refs':0,'candidate_refs':0,'static_import':False,'witnesses':{}}
            pairs[key]=row
        if edge.confidence=='resolved':
            row['static_refs']+=1
            if edge.kind in IMPORT_KINDS and source in parsed and target in parsed:
                row['static_import']=True
        else:row['candidate_refs']+=1
        wkey=(edge.confidence,edge.kind)
        old=row['witnesses'].get(wkey)
        if old is None or edge.line<old['line']:
            row['witnesses'][wkey]={'line':edge.line,'kind':edge.kind,'confidence':edge.confidence}
    # Keep full counts even when the displayed pair list is limited.
    for row in pairs.values():
        a,b=row['from_id'],row['to_id']
        files[a]['outgoing']+=1;files[b]['incoming']+=1
        if row['static_refs']:
            files[a]['static_outgoing']+=1;files[b]['static_incoming']+=1
    cycle_groups=strongly_connected(range(len(files)),[(r['from_id'],r['to_id']) for r in pairs.values() if r['static_import']])
    # Resolved imports and static references are shown first. Candidate-only
    # relations are still counted; all omissions are visible by file.
    ranked=sorted(pairs.values(),key=lambda r:(not r['static_import'],not bool(r['static_refs']),r['from_id'],r['to_id']))
    relations=[]
    for row in ranked[:MAX_RELATIONS]:
        witnesses=sorted(row['witnesses'].values(),key=lambda w:(w['confidence']!='resolved',w['kind'] not in IMPORT_KINDS,w['line'],w['kind']))
        relations.append({**row,'witnesses':witnesses[:MAX_WITNESSES],
                          'witnesses_omitted':max(0,len(witnesses)-MAX_WITNESSES)})
        files[row['from_id']]['shown_outgoing']+=1
        files[row['to_id']]['shown_incoming']+=1
    relations.sort(key=lambda r:(r['from_id'],r['to_id']))
    supported_total=sum(suffix(path) in PY_EXT|JS_EXT for path in snapshot.files)
    diagnostics=graph.diagnostics()
    return {'version':__version__,'revision':snapshot.revision,'fingerprint':snapshot.fingerprint(),
            'summary':{'screened_files':len(snapshot.files),'supported_files':supported_total,'parsed_files':len(parsed),
                       'unparsed_supported':supported_total-len(parsed),'unsupported_files':len(snapshot.files)-supported_total,
                       'excluded_entries':snapshot.excluded_count,'unsafe_names_omitted':unsafe_names,'represented_files':len(files),'relations':len(pairs),
                       'static_relations':sum(bool(r['static_refs']) for r in pairs.values()),
                       'candidate_only_relations':sum(not r['static_refs'] for r in pairs.values()),
                       'shown_relations':len(relations),'cycle_groups':len(cycle_groups),
                       'graph_limited':diagnostics['limited'] or bool(unsafe_names),'display_limited':len(pairs)>MAX_RELATIONS or len(cycle_groups)>MAX_CYCLE_GROUPS or any(len(g)>MAX_CYCLE_MEMBERS for g in cycle_groups) or any(r['witnesses_omitted'] for r in relations)},
            'files':files,'relations':relations,
            'cycles':[{'members':g[:MAX_CYCLE_MEMBERS],'total_members':len(g)} for g in cycle_groups[:MAX_CYCLE_GROUPS]],
            'diagnostics':{k:diagnostics[k] for k in ('unresolved_calls','unresolved_imports','ambiguous_calls','ambiguous_imports','ambiguous_routes','skipped_count')},
            'warnings':['Static references describe screened source, not runtime control flow.',
                        'Candidate-only relationships can be wrong or incomplete.',
                        'Import-cycle groups are strongly connected components, not execution order.',
                        'Filename landmarks are suggestions, not verified application entry points.',
                        'No incoming references does not prove a file is unused.',
                        'Repository code and models were not run.']}


def _worker(connection,snapshot):
    try:connection.send(('ok',build_atlas(snapshot)))
    except Exception:
        try:connection.send(('error',None))
        except (OSError, IOError):pass
    finally:connection.close()


def atlas_isolated(snapshot:Snapshot,timeout:float=35.0):
    """Use a fixed RepoLens worker and cap wall time, as for Change Guard."""
    import multiprocessing as mp
    _check_snapshot(snapshot)
    context=mp.get_context('spawn')
    read,write=context.Pipe(duplex=False)
    worker=context.Process(target=_worker,args=(write,snapshot),daemon=True)
    try:
        worker.start();write.close()
        if not read.poll(timeout):raise ValueError('Architecture analysis exceeded the 35-second limit. Select a smaller repository.')
        try:status,result=read.recv()
        except (EOFError,OSError):raise ValueError('Architecture analysis worker stopped unexpectedly.') from None
        if status!='ok':raise ValueError('Architecture analysis worker could not finish.')
        return result
    except (OSError,RuntimeError):raise ValueError('Architecture analysis worker could not start or communicate.') from None
    finally:
        write.close();read.close()
        if worker.pid is not None:
            worker.join(timeout=1)
            if worker.is_alive():
                worker.terminate();worker.join(timeout=3)
                if worker.is_alive():worker.kill();worker.join(timeout=1)
            worker.close()


def markdown_atlas(report):
    """Explicit local architecture export: locations, no code or symbol bodies."""
    s=report['summary'];files=report['files']
    lines=['# RepoLens AI — Architecture Atlas','',f'- Version: {report["version"]}',
           f'- Screened files: {s["screened_files"]}; parsed supported files: {s["parsed_files"]}/{s["supported_files"]}; exclusions: {s["excluded_entries"]}',
           f'- Cross-file relationship pairs: {s["relations"]} ({s["static_relations"]} with static references; {s["candidate_only_relations"]} candidate-only)',
           f'- Shown relationship pairs: {s["shown_relations"]}; import-cycle groups: {s["cycle_groups"]}',
           f'- Unsafe legacy path labels omitted: {s["unsafe_names_omitted"]}',
           '- Scope: screened snapshot; repository code and models not run.','',
           '## High fan-in files (static references)','']
    ranked=sorted((f for f in files if f['parsed'] and not f['test'] and f['static_incoming']),key=lambda f:(-f['static_incoming'],f['path']))
    lines.extend(f'- {_code(f["path"])} — {f["static_incoming"]} distinct incoming files with static references' for f in ranked[:20])
    if not ranked:lines.append('No supported static incoming relationship detected.')
    lines.extend(['','## Filename landmarks (not verified entry points)',''])
    hints=[f for f in files if f['entry_hint']]
    lines.extend('- '+_code(f['path']) for f in hints[:30])
    if not hints:lines.append('No conventional filename landmark found.')
    lines.extend(['','## Import-cycle groups (unordered static candidates)',''])
    for group in report['cycles']:
        names='; '.join(_code(files[i]['path']) for i in group['members'])
        lines.append(f'- {group["total_members"]} files: {names}'+(' (members omitted)' if len(group['members'])<group['total_members'] else ''))
    if not report['cycles']:lines.append('No multi-file group detected in the observed resolved import graph; other cycles may exist.')
    lines.extend(['','## Relationship evidence (first 200 shown pairs)',''])
    for r in report['relations'][:200]:
        a,b=files[r['from_id']],files[r['to_id']]
        refs=', '.join(f'{_code(a["path"]+":"+str(w["line"]))} ({w["kind"]}, {w["confidence"]})' for w in r['witnesses'])
        lines.append(f'- {_code(a["path"])} → {_code(b["path"])}: {refs}')
    if s['shown_relations']>200:lines.append('- Further relationships are available in the local UI/JSON.')
    lines.extend(['','## Limits and sharing','',*['- '+w for w in report['warnings']],
                  '- Graph or display limits reached: '+str(s['graph_limited'] or s['display_limited']),
                  '- Relative file names and source locations can be sensitive. No source excerpts included. Review before sharing.',''])
    return '\n'.join(lines)
