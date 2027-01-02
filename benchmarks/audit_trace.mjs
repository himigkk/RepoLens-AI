/** Source-only trace parser load test. Node's time measurements are medians. */
import {performance} from 'node:perf_hooks';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
const path=process.argv[2]||'frontend/src/crashTrace.ts';
const {parseTrace,defaultSelections}=await import(pathToFileURL(resolve(path)).href);
const files=Array.from({length:2500},(_,i)=>({path:`packages/pkg${i}/src/file${i}.ts`,lines:50}));
const raw=Array.from({length:50},(_,i)=>`    at call (/workspace/packages/pkg${i*49}/src/file${i*49}.ts:10:2)`).join('\n');
const dup=Array.from({length:2500},(_,i)=>({path:`packages/pkg${i}/service.py`,lines:50}));
const ambiguous=Array.from({length:50},()=> ' File "/private/service.py", line 4, in f').join('\n');
function bench(trace,inventory,verify){
 for(let i=0;i<5;i++)parseTrace(trace,inventory);
 const samples=[];
 for(let i=0;i<60;i++){let start=performance.now();const p=parseTrace(trace,inventory);samples.push(performance.now()-start);verify(p)}
 return +samples.sort((a,b)=>a-b)[samples.length>>1].toFixed(3);
}
console.log(JSON.stringify({files:2500,frames:50,samples:60,unique_ms:bench(raw,files,p=>assert.equal(Object.keys(defaultSelections(p)).length,50)),ambiguous_ms:bench(ambiguous,dup,p=>assert.ok(p.frames.every(x=>x.status==='ambiguous')))},null,2));
