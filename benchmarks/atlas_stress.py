"""Actual near-limit Atlas API benchmark using only generated source text."""
from __future__ import annotations

import argparse,hashlib,json,statistics,tempfile,time
from pathlib import Path
from datetime import datetime,timezone

from fastapi.testclient import TestClient
from repolens.main import create_app
from audit_api_stress import write_fixture


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--files',type=int,default=2400)
    parser.add_argument('--padding-bytes',type=int,default=6000)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if not 10<=args.files<=2500 or not 0<=args.padding_bytes<=6500:raise SystemExit('Bounded synthetic fixture only.')
    with tempfile.TemporaryDirectory() as temp:
        base=Path(temp);root=base/'SyntheticRepo';root.mkdir()
        size=write_fixture(root,args.files,args.padding_bytes)
        with TestClient(create_app(base/'atlas.sqlite3')) as client:
            start=time.perf_counter()
            response=client.post('/api/projects',json={'kind':'local','source':str(root)})
            assert response.status_code==200,response.text[:300]
            project=response.json()
            assert project['file_count']==args.files
            imported=round(time.perf_counter()-start,3)
            url=f'/api/projects/{project["id"]}/atlas?revision={project["revision"]}'
            times=[];result=None;payload_bytes=[]
            for _ in range(3):
                start=time.perf_counter();response=client.get(url)
                times.append(round(time.perf_counter()-start,3))
                assert response.status_code==200,response.text[:300]
                payload_bytes.append(len(response.content))
                parsed=response.json()
                assert parsed['summary']['parsed_files']==args.files
                assert parsed['summary']['relations']==args.files-2
                assert parsed['summary']['cycle_groups']==0
                assert 'synthetic benchmark comment' not in response.text
                assert str(root) not in response.text
                if result is not None:assert result==parsed
                result=parsed
            assert client.get('/api/projects').json()[0]['revision']==project['revision']
            stale=client.get(f'/api/projects/{project["id"]}/atlas?revision=stale')
            assert stale.status_code==409
            data={'tested_at_utc':datetime.now(timezone.utc).isoformat(),'scope':'Actual local API with 2,400 generated Python/TypeScript files; no source execution or model.',
                  'files':args.files,'source_bytes':size,'import_seconds':imported,'atlas_seconds':times,
                  'atlas_median_seconds':statistics.median(times),'response_bytes':payload_bytes,'summary':result['summary'],
                  'deterministic_exact_reports':True,'revision_preserved':True,'stale_status':stale.status_code,
                  'engine_source_sha256':{name:hashlib.sha256((Path(__file__).resolve().parents[1]/'repolens'/name).read_bytes()).hexdigest() for name in ('atlas.py','change_graph.py','indexer.py','privacy.py')}}
            text=json.dumps(data,indent=2)+'\n'
            if args.output:args.output.write_text(text,encoding='utf-8')
            print(text)

if __name__=='__main__':main()
