"""Exploratory retrieval check on a known v0.1.0 source snapshot.
Prerequisite: a running local RepoLens v0.2 app and optional local embedding server.
This script intentionally imports a copy/snapshot chosen by the user; no source is executed.
"""
import argparse,json,time
from pathlib import Path
import httpx

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',required=True,type=Path,help='Path to extracted public RepoLens v0.1.0 source folder')
    parser.add_argument('--embedding-endpoint',help='Optional local embedding server base URL')
    parser.add_argument('--embedding-provider',choices=['ollama','openai'],default='openai')
    parser.add_argument('--embedding-model',help='Installed embedding model identifier')
    parser.add_argument('--out',type=Path,default=Path('retrieval-results.json'))
    args=parser.parse_args()
    if bool(args.embedding_endpoint)!=bool(args.embedding_model):
        parser.error('Specify both embedding endpoint and model, or neither.')
    source=args.source.expanduser().resolve(strict=True)
    cases=json.loads((Path(__file__).parent/'questions-v0.1.json').read_text(encoding='utf-8'))
    cfg={'provider':args.embedding_provider,'endpoint':args.embedding_endpoint,'model':args.embedding_model} if args.embedding_endpoint else None
    with httpx.Client(base_url='http://127.0.0.1:8765/api',timeout=250,trust_env=False,follow_redirects=False) as c:
        def req(method,path,data=None):
            r=c.request(method,path,json=data,headers={'X-RepoLens-Client':'1'})
            r.raise_for_status();return r.json()
        def hit(rows,case):
            return next((i+1 for i,s in enumerate(rows) if s['path']==case['path'] and any(s['start']<=n<=s['end'] for n in case['lines'])),None)
        payload={'kind':'local','source':str(source)}
        t=time.perf_counter();preview=req('POST','/projects/preview',payload)
        print('Preview:',preview['file_count'],'eligible files;',preview['excluded_count'],'excluded entries')
        p=req('POST','/projects',{**payload,'preview_key':preview['preview_key']})
        pid=p['id']
        # The input snapshot must contain exactly the expected file/ranges. It is
        # still the user's responsibility to use the published v0.1.0 release.
        files={f['path']:f['lines'] for f in req('GET',f'/projects/{pid}/files')}
        for case in cases:
            if case['path'] not in files or files[case['path']]<max(case['lines']):
                raise ValueError(f'Target not indexed: {case["path"]}; check the v0.1.0 snapshot and screening report.')
            r=req('POST',f'/projects/{pid}/search',{'query':case['ru'],'limit':10})
            case['lexical_rank']=hit(r['sources'],case)
        lexical_seconds=time.perf_counter()-t
        summary={'lexical':{f'hit@{n}':sum(x['lexical_rank'] is not None and x['lexical_rank']<=n for x in cases) for n in (1,5,10)}}
        out={'source':'user-selected v0.1.0 source snapshot','questions':len(cases),'eligible_files':p['file_count'],'lexical_index_plus_queries_seconds':lexical_seconds,'cases':cases,'summary':summary}
        if cfg:
            t=time.perf_counter();req('POST',f'/projects/{pid}/embeddings',cfg)
            for i in range(900):
                r=c.get(f'/projects/{pid}/embeddings',params=cfg);r.raise_for_status();status=r.json()
                if i%10==0:print('Embedding index:',status,flush=True)
                if status['state']=='ready':break
                if status['state'] in ('error','cancelled'):raise RuntimeError(status)
                time.sleep(2)
            else:raise RuntimeError('Index not ready within timeout')
            out['chunks']=status['total'];out['embedding_index_seconds']=time.perf_counter()-t
            t=time.perf_counter()
            for case in cases:
                r=req('POST',f'/projects/{pid}/search',{'query':case['ru'],'embedding':cfg,'limit':10})
                case['semantic_rank']=hit(r['sources'],case);case['strategy']=r['strategy']
                print(case['ru'],'=>',case['semantic_rank'],r['strategy'],flush=True)
            out['semantic_queries_seconds']=time.perf_counter()-t
            summary['semantic']={f'hit@{n}':sum(x['semantic_rank'] is not None and x['semantic_rank']<=n for x in cases) for n in (1,5,10)}
        args.out.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(summary,ensure_ascii=False,indent=2))
        print(f'Temporary benchmark project #{pid} can be removed in the UI when you no longer need it.')
if __name__=='__main__':main()
