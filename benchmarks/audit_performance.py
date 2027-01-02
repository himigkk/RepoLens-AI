"""Reproducible, source-only stress benchmark; never execute synthetic files.

Run with an installed RepoLens environment. Optionally compare an explicitly
selected *RepoLens engine checkout*, not an analyzed project, using --engine-root.
Timings are medians, not general guarantees.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time

def timed(fn,repeats):
    elapsed=[];out=None
    for _ in range(repeats):
        start=time.perf_counter();out=fn();elapsed.append(time.perf_counter()-start)
    return out,round(statistics.median(elapsed)*1000,3)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine-root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--files',type=int,default=2400)
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--padding-bytes',type=int,default=0,help='Safe synthetic comment padding per source file (0–6500).')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if not 10<=args.files<=2500 or not 1<=args.repeats<=10 or not 0<=args.padding_bytes<=6500:raise SystemExit('Bounded benchmark only (10–2500 files, 1–10 repeats).')
    root=args.engine_root.resolve();sys.path.insert(0,str(root))
    from repolens.change_guard import Snapshot,compare
    from repolens.crash_lens import CrashRequest,CrashSelection,diagnose,prepared_key
    src={}
    half=args.files//2
    for i in range(half):
        path=f'pkg/m{i:04}.py'
        src[path]='def f0(x):\n    return x\n' if not i else f'from pkg.m{i-1:04} import f{i-1}\ndef f{i}(x):\n    return f{i-1}(x)\n'
    for i in range(args.files-half):
        path=f'web/m{i:04}.ts'
        src[path]='export default function f0(x: number) { return x; }\n' if not i else f'import prev from "./m{i-1:04}";\nexport default function f{i}(x: number) {{ return prev(x); }}\n'
    if args.padding_bytes:
        for path,body in src.items():
            comment=('# ' if path.endswith('.py') else '// ')+'synthetic benchmark comment, no executable payload. '*2+'\n'
            src[path]=body+comment*(args.padding_bytes//len(comment))
    updated=dict(src);updated['pkg/m0000.py']=src['pkg/m0000.py'].replace('def f0(x):','def f0(x, required):',1)
    before=Snapshot(src,'Synthetic baseline');after=Snapshot(updated,'Synthetic change')
    # Avoid execution of generated source. Exercise the exact comparison engine.
    a,t=timed(lambda:compare(before,after),args.repeats)
    b,u=timed(lambda:compare(before,before),args.repeats)
    assert a['summary']['contract_mismatches']==1 and b['summary']['changed_files']==0
    body='x=1\n'*110000
    big=Snapshot({'big.py':body},'Repeated frame workload')
    s=CrashSelection(kind='snapshot',current_id=1)
    r=CrashRequest(selection=s,prepared_key=prepared_key(s,big,None),locations=[
        {'frame_no':i+1,'path':'big.py','line':1000+i,'language':'python','match':'relative-exact'} for i in range(50)])
    # Small repeated runs isolate Crash Lens correlation/excerpt overhead.
    c,v=timed(lambda:diagnose(r,big,None,None),args.repeats*3)
    assert c['summary']['mapped_frames']==50
    result={'engine_source_sha256':{name:hashlib.sha256((root/'repolens'/name).read_bytes()).hexdigest() for name in ('change_guard.py','change_graph.py','crash_lens.py')},
            'files':len(src),'source_bytes':sum(len(v.encode()) for v in src.values()),'samples':args.repeats,'padding_bytes_per_file':args.padding_bytes,
            'mixed_comparison_ms':t,'unchanged_comparison_ms':u,'50_frame_correlation_ms':v,
            'mixed_summary':a['summary'],'unchanged_summary':b['summary'],'correlation_summary':c['summary'],
            'large_frame_file_bytes':len(body.encode())}
    text=json.dumps(result,indent=2)+'\n'
    if args.output:args.output.write_text(text,encoding='utf-8')
    print(text)
if __name__=='__main__':main()
