"""Measure screened exclusion lookup in a controlled 2,400-file comparison.

Pass only a trusted RepoLens engine checkout to --engine-root. The synthetic
inputs are tiny Markdown strings; no input is executed. Output reports timings
and result digest, not a general performance claim.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine-root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--repeats',type=int,default=9)
    parser.add_argument('--reference-scan',action='store_true',help='Use a linear exclusion-label scan instead of the final prefix-set lookup.')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if not 3<=args.repeats<=20:raise SystemExit('Choose 3–20 samples.')
    root=args.engine_root.resolve();sys.path.insert(0,str(root))
    from repolens.change_guard import Snapshot,compare
    if args.reference_scan:
        # Equivalent, intentionally slower algorithm for reproducible paired
        # measurement on the final source; not a product configuration.
        import repolens.change_guard as engine
        def linear_lookup(path, excluded):
            return any(p=='<root>' or path==p or path.startswith(p+'/') for p in excluded)
        engine._known_exclusion=linear_lookup
    from repolens.review_gate import evaluate
    # 1,200 before-only and 1,200 after-only paths, 200 labels per side.
    # A mix of known directory exclusions and unmatched labels.
    old={f'old/g{i//6:03}/doc{i:04}.md':'before\n' for i in range(1200)}
    new={f'new/g{i//6:03}/doc{i:04}.md':'after\n' for i in range(1200)}
    old_excluded=[{'path':f'new/g{i:03}' if i%2 else f'unused/g{i:03}','reason':'ignored'} for i in range(200)]
    new_excluded=[{'path':f'old/g{i:03}' if i%2 else f'unused/g{i:03}','reason':'ignored'} for i in range(200)]
    a=Snapshot(old,'before',len(old_excluded),old_excluded)
    b=Snapshot(new,'after',len(new_excluded),new_excluded)
    def once():
        report=compare(a,b)
        assert report['summary']['changed_files']==2400
        assert report['summary']['scope_changed']
        assert evaluate(report,'strict')['status']=='review-needed'
        return {'comparison':report,'gate':evaluate(report,'strict')}
    once()
    times=[];result=None
    for _ in range(args.repeats):
        start=time.perf_counter();result=once();times.append((time.perf_counter()-start)*1000)
    encoded=json.dumps(result,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode()
    report={'scope':'synthetic one-sided path comparison; not end-to-end app speed',
            'changed_files':2400,'excluded_labels_per_side':200,'algorithm':'reference-linear' if args.reference_scan else 'prefix-set','samples_ms':[round(t,3) for t in times],
            'median_ms':round(statistics.median(times),3),
            'result_sha256':hashlib.sha256(encoded).hexdigest(),
            'engine_sha256':hashlib.sha256((root/'repolens/change_guard.py').read_bytes()).hexdigest()}
    text=json.dumps(report,indent=2)+'\n'
    if args.output:args.output.write_text(text,encoding='utf-8')
    print(text)


if __name__=='__main__':main()
