"""Small, transparent Change Guard evaluation. No repository code is run.

Default: bundled controlled before/after case. --public explicitly downloads
two public RepoLens release commits and a public historical PR using the same
screened comparison entry point. --output writes metadata only.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from repolens.change_guard import Snapshot, compare
from repolens.change_sources import demo_pair, compare_commits, compare_pr

V020='be79babf9067d74d034b140b1cab7ddf4c8e91dd'
V021='f735b21c7eb9ac8381a8d54b90ffb7c9735fa8d5'
GOLD_BOUNDED={('repolens/__main__.py',29),('repolens/main.py',195),('repolens/store.py',157)}


def evaluate(before,after,ci=None):
    start=time.monotonic()
    report=compare(before,after,ci)
    seconds=round(time.monotonic()-start,3)
    return {
        'before':report['before'],'after':report['after'],'summary':report['summary'],'graph':report['graph'],
        'contract_locations':sorted([m['call']['path'],m['call']['line']] for m in report['contract_mismatches']),
        'changed_declarations':[{k:item['node'][k] for k in ('path','name','start')}|{'status':item['status'],'header_changed':item['signature_changed']} for item in report['changed_symbols']],
        'test_candidates':[{k:x['node'][k] for k in ('path','name','start')}|{'file_level':x['file_level'],'confidence':x['confidence']} for x in report['tests']],
        'dynamic_risks':report['dynamic_risks'],'ci':report['ci'],'analysis_seconds':seconds,
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public',action='store_true',help='Explicitly download pinned public GitHub revisions and the historical comparison PR.')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    a,b=demo_pair()
    result={'tested_at_utc':datetime.now(timezone.utc).isoformat(),'scope':'Small controlled cases and optionally real public changes, not a standardized benchmark or proof of coverage.',
            'demo':evaluate(a,b)}
    if args.public:
        start=time.monotonic()
        before,after,ci,context=compare_commits('https://github.com/himigkk/RepoLens-AI',V020,V021,True)
        actual=evaluate(before,after,ci);actual['context']=context;actual['end_to_end_seconds']=round(time.monotonic()-start,3)
        result['real_repolens_release_comparison']=actual
        # A controlled counterfactual on real published code: hand-checked
        # three actual plain calls in the eligible source at the pinned revision.
        text=after.files['repolens/indexer.py']
        assert text.count('def bounded(files):')==1
        mutant=Snapshot({**after.files,'repolens/indexer.py':text.replace('def bounded(files):','def bounded(files, required_scope):',1)},
                        'Counterfactual signature change',after.excluded_count,after.excluded)
        mutation=evaluate(after,mutant)
        predicted={tuple(x) for x in mutation['contract_locations']}
        mutation.update({'mutation':'Add one required parameter to bounded(files), do not modify any call site; no code was run.',
                         'hand_checked_plain_call_sites':[list(x) for x in sorted(GOLD_BOUNDED)],
                         'expected_hits':len(predicted&GOLD_BOUNDED),'expected_total':len(GOLD_BOUNDED),
                         'unexpected_locations':[list(x) for x in sorted(predicted-GOLD_BOUNDED)]})
        result['controlled_mutation_on_real_source']=mutation
        start=time.monotonic()
        left,right,checks,ctx=compare_pr('https://github.com/pallets/itsdangerous/pull/406',True)
        historical=evaluate(left,right,checks);historical['context']=ctx;historical['end_to_end_seconds']=round(time.monotonic()-start,3)
        historical['interpretation']='Historical merged PR removes a dynamic module export hook; static impact cannot certify downstream dynamic users. This is a limitation example, not a negative assessment of the PR.'
        result['real_historical_public_pr']=historical
    output=json.dumps(result,ensure_ascii=True,indent=2)
    if args.output:args.output.write_text(output+'\n',encoding='utf-8')
    else:print(output)
    if result['demo']['summary']['contract_mismatches']!=1:raise SystemExit(1)


if __name__=='__main__':main()
