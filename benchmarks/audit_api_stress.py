"""Generate a near-limit synthetic repo and test the actual local HTTP API.

No source is executed; only the RepoLens-owned comparison worker processes
screened text. All files and the index live in a disposable temporary folder.
"""
from __future__ import annotations

import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import tempfile
import time

from fastapi.testclient import TestClient
from repolens.main import create_app

def write_fixture(root,files,padding):
    half=files//2;total=0
    for kind,count in [('python',half),('typescript',files-half)]:
        for i in range(count):
            if kind=='python':
                path=root/'pkg'/f'm{i:04}.py'
                text='def f0(x):\n    return x\n' if not i else f'from pkg.m{i-1:04} import f{i-1}\ndef f{i}(x):\n    return f{i-1}(x)\n'
                comment='# synthetic benchmark comment, no executable payload. '*2+'\n'
            else:
                path=root/'web'/f'm{i:04}.ts'
                text='export default function f0(x: number) { return x; }\n' if not i else f'import prev from "./m{i-1:04}";\nexport default function f{i}(x: number) {{ return prev(x); }}\n'
                comment='// synthetic benchmark comment, no executable payload. '*2+'\n'
            text+=comment*(padding//len(comment));path.parent.mkdir(exist_ok=True,parents=True)
            data=text.encode();path.write_bytes(data);total+=len(data)
    return total

def timed(client,method,path,body=None):
    start=time.perf_counter()
    r=client.request(method,path,**({'json':body} if body is not None else {}))
    return r,round(time.perf_counter()-start,3)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--files',type=int,default=2400)
    parser.add_argument('--padding-bytes',type=int,default=6000)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if not 10<=args.files<=2500 or not 0<=args.padding_bytes<=6500:
        raise SystemExit('Bounded synthetic fixture only.')
    with tempfile.TemporaryDirectory() as temp:
        base=Path(temp);root=base/'SyntheticRepo';root.mkdir()
        size=write_fixture(root,args.files,args.padding_bytes)
        with TestClient(create_app(base/'audit.sqlite3')) as c:
            r,t_preview=timed(c,'POST','/api/projects/preview',{'kind':'local','source':str(root)})
            assert r.status_code==200,r.text[:300]
            preview=r.json();assert preview['file_count']==args.files,preview.get('file_count')
            r,t_import=timed(c,'POST','/api/projects',{'kind':'local','source':str(root),'preview_key':preview['preview_key']})
            assert r.status_code==200,r.text[:300]
            project=r.json();assert project['file_count']==args.files
            f=root/'pkg/m0000.py';f.write_bytes(f.read_bytes().replace(b'def f0(x):',b'def f0(x, required):',1))
            s={'kind':'working','current_id':project['id']}
            r,t_prepare=timed(c,'POST','/api/crash-lens/prepare',s)
            assert r.status_code==200,r.text[:300]
            p=r.json();assert len(p['files'])==args.files
            payload={'selection':s,'prepared_key':p['prepared_key'],'locations':[
                {'frame_no':1,'path':'pkg/m0001.py','line':3,'language':'python','match':'relative-exact'}]}
            r,t_analyze=timed(c,'POST','/api/crash-lens/analyze',payload)
            assert r.status_code==200,r.text[:300]
            x=r.json();assert x['summary']['contract_candidates']==1
            r,t_none=timed(c,'POST','/api/crash-lens/analyze',{**payload,'locations':[],'unresolved_count':50})
            assert r.status_code==200,r.text[:300]
            assert not r.json()['contract_assessed']
            f=root/'web/m0000.ts';f.write_bytes(f.read_bytes()+b'\n// independent edit after prepare\n')
            r,t_stale=timed(c,'POST','/api/crash-lens/analyze',payload)
            assert r.status_code==409,r.text[:300]
            assert c.get('/api/projects').json()[0]['revision']==project['revision']
            health,t_health=timed(c,'GET','/api/health')
            assert health.status_code==200
            result={'tested_at_utc':datetime.now(timezone.utc).isoformat(),
                    'scope':'Actual local API, disposable generated code, no inference or source execution.',
                    'files':args.files,'source_bytes':size,'preview_seconds':t_preview,'import_seconds':t_import,
                    'prepare_seconds':t_prepare,'analyze_seconds':t_analyze,'empty_analysis_seconds':t_none,
                    'stale_rejection_seconds':t_stale,'health_seconds':t_health,'revision_preserved':True,
                    'summary':x['summary'],'stale_status':409}
            text=json.dumps(result,indent=2)+'\n'
            if args.output:args.output.write_text(text,encoding='utf-8')
            print(text)

if __name__=='__main__':main()
