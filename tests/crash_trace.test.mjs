import test from 'node:test';
import assert from 'node:assert/strict';
import {parseTrace,approvedLocations,defaultSelections,MAX_TRACE_CHARS,SAMPLE_TRACE} from '../frontend/src/crashTrace.ts';

const row=(path,lines=20)=>({path,lines});
const files=[row('service.py'),row('api/service.py'),row('pkg/worker.py'),row('frontend/client.ts'),row('pkg/index.js')];
const parse=(s,f=files)=>parseTrace(s,f);
test('synthetic Python traceback, basename ambiguity never guessed',()=>{
 const p=parse(SAMPLE_TRACE);assert.equal(p.frames.length,2);
 assert.equal(p.frames[0].status,'unsupported');assert.equal(p.frames[1].status,'choose');
 assert.deepEqual(defaultSelections(p),{});
 assert.equal(approvedLocations(p,{2:'service.py'}).locations[0].path,'service.py');
});
test('absolute single basename requires manual confirmation',()=>{
 const p=parse('  File "/example/taskflow/service.py", line 4, in f',[row('service.py')]);
 assert.equal(p.frames[0].status,'choose');assert.equal(p.frames[0].match,'basename-candidate');assert.deepEqual(defaultSelections(p),{});
});
test('longest absolute suffix and relative exact match',()=>{
 let p=parse(' File "/home/private/api/service.py", line 4, in secret_function');
 assert.equal(p.frames[0].status,'mapped');assert.equal(p.frames[0].options[0].path,'api/service.py');
 assert.equal(p.frames[0].match,'suffix-candidate');
 p=parse(' File "service.py", line 4, in f');
 assert.equal(p.frames[0].match,'relative-exact');
});
test('Windows path, no machine name in result',()=>{
 const p=parse('  File "C:\\Users\\private\\pkg\\worker.py", line 9, in f');
 assert.equal(p.frames[0].options[0].path,'pkg/worker.py');
 assert.ok(!JSON.stringify(p).includes('private'));
});
test('node nested and bare frames, both exact paths and suffix',()=>{
 const p=parse('Error: secret\n    at render (/home/private/frontend/client.ts:4:2)\n    at pkg/index.js:2:1\n    at run (node:internal/task_queues:95:5)');
 assert.equal(p.frames.length,3);assert.equal(p.frames[0].options[0].path,'frontend/client.ts');
 assert.equal(p.frames[1].match,'relative-exact');
 assert.equal(p.frames[2].status,'unsupported');
});
test('dependency path not interpreted as project basename',()=>{
 const p=parse(' at render (/app/node_modules/client.ts:4:2)\n File "/usr/lib/site-packages/service.py", line 4, in f');
 assert.ok(p.frames.every(f=>f.status==='unsupported'));
});
test('invalid path traversal, URI, UNC unknown; no leaked path',()=>{
 const p=parse(' File "../service.py", line 4, in f\n at f (https://private/client.ts:4:2)\n File "\\\\private\\service.py", line 4, in f');
 assert.ok(p.frames.every(f=>f.status==='unsupported'));
 assert.ok(!JSON.stringify(p).includes('private'));
});
test('unmapped path and out-of-range do not get options',()=>{
 const p=parse(' File "unseen.py", line 4, in f\n File "service.py", line 999, in f');
 assert.deepEqual(p.frames.map(f=>f.status),['unmapped','out-of-range']);
 assert.ok(!JSON.stringify(p).includes('unseen.py'));
});
test('no raw message or absolute path in serialized API payload',()=>{
 const p=parse(' File "/home/secret/api/service.py", line 4, in method_something\nTypeError: password=THIS_VALUE');
 const body=approvedLocations(p,defaultSelections(p));
 assert.deepEqual(body.locations,[{frame_no:1,path:'api/service.py',line:4,language:'python',match:'suffix-candidate'}]);
 for(const s of ['secret','method_something','password','THIS_VALUE','/home'])assert.ok(!JSON.stringify(body).includes(s));
});
test('forged choice cannot send a path absent from inventory',()=>{
 const p=parse(' File "service.py", line 4, in f');
 assert.equal(approvedLocations(p,{1:'../../secret'}).locations.length,0);
});
test('50 frame cap and long text limit',()=>{
 let p=parse((' File "service.py", line 4, in f\n').repeat(51));
 assert.equal(p.frames.length,50);assert.equal(p.truncated,true);
 p=parse('x'.repeat(MAX_TRACE_CHARS+1));assert.equal(p.tooLarge,true);
 p=parse('x'.repeat(2049));assert.equal(p.truncated,true);
});
test('relative basename fallback not auto-selected',()=>{
 const p=parse(' File "worker.py", line 1, in f');
 assert.equal(p.frames[0].match,'basename-candidate');assert.equal(p.frames[0].status,'choose');
});
test('too many possible paths require more specific trace',()=>{
 const many=Array.from({length:11},(_,i)=>row('pkg'+i+'/service.py'));
 const p=parse(' File "/app/service.py", line 1, in f',many);
 assert.equal(p.frames[0].status,'ambiguous');assert.equal(p.frames[0].options.length,0);
});

test('runtime and source extension must agree',()=>assert.equal(parse(' at f (service.py:4:1)').frames[0].status,'unsupported'));
test('weak multi-component relative path cannot auto-select root basename',()=>{
 const p=parse(' File "other/project/service.py", line 4, in f',[row('service.py')]);
 assert.equal(p.frames[0].status,'choose');assert.equal(p.frames[0].match,'basename-candidate');
 assert.deepEqual(defaultSelections(p),{});
});
test('Windows case mismatch is actionable but manual',()=>{
 const p=parse(' File "C:\\User\\PKG\\WORKER.PY", line 4, in f',[row('pkg/worker.py')]);
 assert.equal(p.frames[0].status,'choose');assert.equal(p.frames[0].match,'case-insensitive-candidate');
 assert.equal(approvedLocations(p,{1:'pkg/worker.py'}).locations[0].match,'user-selected');
});
test('Windows case collision never auto-selects an exact-looking suffix',()=>{
 const p=parse(' File "C:\\User\\pkg\\worker.py", line 4, in f',[row('pkg/worker.py'),row('pkg/Worker.py')]);
 assert.equal(p.frames[0].status,'choose');assert.equal(p.frames[0].optionCount,2);
});
test('case-insensitive fallback is not used for POSIX paths',()=>{
 const p=parse(' File "/home/user/PKG/WORKER.PY", line 4, in f',[row('pkg/worker.py')]);
 assert.equal(p.frames[0].status,'unmapped');
});
test('bidirectional controls and Unicode line breaks are not safe file locations',()=>{
 for(const bad of ['pkg/a\u202eb.py','pkg/a\u2028b.py','pkg/a\u0085b.py','pkg/a\u061cb.py','pkg/a\u200eb.py','pkg/a\u009fb.py']){
  const p=parse(' File "'+bad+'", line 4, in f',[row(bad)]);
  assert.equal(p.frames[0].status,'unsupported');
 }
});
test('competing relative multi-component suffixes require a choice',()=>{
 const p=parse(' File "root/pkg/worker.py", line 4, in f',[row('pkg/worker.py'),row('src/root/pkg/worker.py')]);
 assert.equal(p.frames[0].status,'choose');assert.equal(p.frames[0].optionCount,2);
});
test('stronger Windows case-insensitive suffix never loses to shorter exact suffix',()=>{
 const p=parse(' File "C:\\User\\PACK\\src\\worker.py", line 4, in f',[row('src/worker.py'),row('pack/src/worker.py')]);
 assert.equal(p.frames[0].status,'choose');assert.equal(p.frames[0].options[0].path,'pack/src/worker.py');
});
test('deterministic parser fuzz: 1000 mixed traces never escape screened inventory',()=>{
 let seed=1234567;
 const next=n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n};
 const list=[row('service.py'),row('pkg/worker.py'),row('pkg/Worker.py'),row('frontend/x.ts'),row('nested/service.py')];
 const allowed=new Set(list.map(x=>x.path));
 const possibilities=['service.py','/home/MARKER/pkg/worker.py','C:\\MARKER\\PKG\\WORKER.PY','../MARKER/service.py','https://MARKER/x.ts','frontend/x.ts','pkg/a\u202eb.py','node:internal/task_queues','root/service.py','x'.repeat(2200)];
 for(let iteration=0;iteration<1000;iteration++){
  let trace='TypeError: RAW_PRIVATE_MARKER\n';
  const lines=1+next(65);
  for(let i=0;i<lines;i++){
   const path=possibilities[next(possibilities.length)],line=next(50);
   trace+=next(2)?` File "${path}", line ${line}, in f\n`:` at call (${path}:${line}:1)\n`;
  }
  const parsed=parseTrace(trace,list), selected=defaultSelections(parsed);
  for(const frame of parsed.frames)if(frame.status==='choose'&&frame.options.length&&next(2))selected[frame.id]=frame.options[next(frame.options.length)].path;
  const out=approvedLocations(parsed,selected);
  assert.ok(out.locations.length+out.unresolved_count<=50);
  assert.ok(out.locations.every((x,i)=>allowed.has(x.path)&&x.line>0&&(i===0||x.frame_no>out.locations[i-1].frame_no)));
  assert.ok(!JSON.stringify(out).includes('MARKER'));
 }
});
