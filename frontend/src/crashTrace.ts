/** Browser-only parser. Never send a raw log, absolute path, free-form message,
 * function name from a trace, or an unmatched path to any API. */
import type {IndexedFile} from './api';

export const MAX_TRACE_CHARS=64_000;
export const MAX_FRAMES=50;
export const MAX_TRACE_LINE=2048;
export const MAX_OPTIONS=10;
export type MatchKind='relative-exact'|'suffix-candidate'|'basename-candidate'|'user-selected';
type CandidateMatch=MatchKind|'case-insensitive-candidate';
export type Language='python'|'node';
export type FrameStatus='mapped'|'choose'|'ambiguous'|'unmapped'|'out-of-range'|'unsupported';
export type TraceLocation={frame_no:number;path:string;line:number;language:Language;match:MatchKind};
export type FrameChoice={id:number;language:Language;line:number;status:FrameStatus;options:IndexedFile[];optionCount:number;match?:CandidateMatch};
export type ParsedTrace={frames:FrameChoice[];truncated:boolean;tooLarge:boolean};
const PY_FRAME=/^\s*File "([^"\r\n]{1,512})", line ([0-9]{1,8})(?:, in [^\r\n]+)?\s*$/;
const NODE_LOCATION=/^(.{1,512}):([0-9]{1,8}):([0-9]{1,8})$/;
const TRACE_EXT=/\.(?:pyw?|mjs|cjs|js|jsx|ts|tsx)$/i;
const EXTERNAL=new Set(['node_modules','site-packages','dist-packages','.venv','venv','__pycache__']);
type Candidate={path:string;line:number;language:Language;absolute:boolean;windows:boolean};

function decompose(raw:string):{path:string;absolute:boolean;windows:boolean}|null{
 let value=raw.trim();
 // Unsupported URIs, internal frames, eval, UNC, and traversal are not
 // resolved. This is string matching against the supplied inventory only.
 if(!value||value.length>512||/[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]/.test(value)||/^(?:<|node:|https?:|file:|data:|webpack:|eval\b|\\\\|\/\/)/i.test(value)||value.includes('://'))return null;
 const windows=/^[a-z]:[\\/]/i.test(value)||value.includes('\\');
 value=value.replaceAll('\\','/');
 const absolute=value.startsWith('/')||/^[a-z]:\//i.test(value);
 if(/^[a-z]:\//i.test(value))value=value.slice(3);
 if(value.startsWith('./'))value=value.slice(2);
 const parts=value.replace(/^\//,'').split('/');
 if(parts.some(p=>!p||p==='.'||p==='..'||p.includes(':')||EXTERNAL.has(p.toLowerCase()))||!TRACE_EXT.test(parts.at(-1)||''))return null;
 return {path:parts.join('/'),absolute,windows};
}
function nodeFrame(line:string):{path:string;line:number}|null{
 const candidate=line.match(/^\s*at\s+(.+?)\s*$/);
 if(!candidate)return null;
 let body=candidate[1];
 // V8 "at name (/path:line:col)" and "at /path:line:col".
 if(body.endsWith(')')){
   const i=body.lastIndexOf('(');
   if(i<0||body.startsWith('eval at'))return null;
   body=body.slice(i+1,-1);
 }else if(body.startsWith('async ')){body=body.slice(6);}
 const m=body.match(NODE_LOCATION);
 return m?{path:m[1],line:Number(m[2])}:null;
}
type InventoryIndex={
 exact:Map<string,IndexedFile>;
 byBase:Map<string,IndexedFile[]>;
 byLower:Map<string,IndexedFile[]>;
 byLowerBase:Map<string,IndexedFile[]>;
};
type CandidateOptions={choices:IndexedFile[];match:CandidateMatch};
function append(map:Map<string,IndexedFile[]>,key:string,file:IndexedFile){
 const previous=map.get(key);if(previous)previous.push(file);else map.set(key,[file]);
}
function indexInventory(inventory:IndexedFile[]):InventoryIndex{
 const index:InventoryIndex={exact:new Map(),byBase:new Map(),byLower:new Map(),byLowerBase:new Map()};
 for(const f of inventory){
   if(!f.path||decompose(f.path)?.path!==f.path||!Number.isSafeInteger(f.lines)||f.lines<0||index.exact.has(f.path))continue;
   const base=f.path.slice(f.path.lastIndexOf('/')+1);
   index.exact.set(f.path,f);append(index.byBase,base,f);
   append(index.byLower,f.path.toLowerCase(),f);append(index.byLowerBase,base.toLowerCase(),f);
 }
 return index;
}
function multiSuffixes(path:string){
 const parts=path.split('/'),suffixes:string[]=[];
 for(let i=0;i<parts.length-1;i++)suffixes.push(parts.slice(i).join('/'));
 return suffixes;
}
function candidateOptions(c:Candidate,index:InventoryIndex):CandidateOptions{
 const base=c.path.slice(c.path.lastIndexOf('/')+1);
 if(!c.absolute){
   const exact=index.exact.get(c.path);
   if(exact){const variants=c.windows?index.byLower.get(c.path.toLowerCase()):null;return variants&&variants.length>1?{choices:variants,match:'case-insensitive-candidate'}:{choices:[exact],match:'relative-exact'}};
 }
 const suffixes=multiSuffixes(c.path);
 // For an absolute path, the longest known multi-component suffix is
 // strongest. On Windows only, case-insensitive matches remain manual.
 if(c.absolute){
   for(const suffix of suffixes){
     const exact=index.exact.get(suffix);
     if(c.windows){
       const variants=index.byLower.get(suffix.toLowerCase());
       if(variants?.length&&(!exact||variants.length>1))return {choices:variants,match:'case-insensitive-candidate'};
     }
     if(exact)return {choices:[exact],match:'suffix-candidate'};
   }
 }else if(c.path.includes('/')){
   // A relative trace may be emitted from a nested working directory.
   // Preserve competing multi-component suffix relations in both directions
   // rather than choosing an exact-looking suffix over another plausible path.
   const candidates=new Map<string,IndexedFile>();
   let insensitive=false;
   for(const suffix of suffixes){
     const exact=index.exact.get(suffix);
     if(exact)candidates.set(exact.path,exact);
     if(c.windows){
       const variants=index.byLower.get(suffix.toLowerCase())||[];
       for(const v of variants){candidates.set(v.path,v);if(v.path!==suffix)insensitive=true;}
     }
   }
   for(const f of index.byBase.get(base)||[])if(f.path.endsWith('/'+c.path))candidates.set(f.path,f);
   if(c.windows)for(const f of index.byLowerBase.get(base.toLowerCase())||[]){
     if(f.path.toLowerCase().endsWith('/'+c.path.toLowerCase())){
       candidates.set(f.path,f);if(!f.path.endsWith('/'+c.path))insensitive=true;
     }
   }
   if(candidates.size)return {choices:[...candidates.values()],match:insensitive?'case-insensitive-candidate':'suffix-candidate'};
 }
 // A basename is weak evidence even if it is the only indexed path.
 if(c.windows){
   const choices=index.byLowerBase.get(base.toLowerCase())||[];
   if(choices.length)return {choices,match:'case-insensitive-candidate'};
 }
 return {choices:index.byBase.get(base)||[],match:'basename-candidate'};
}
function matchCandidate(c:Candidate,index:InventoryIndex,id:number,cache:Map<string,CandidateOptions>):FrameChoice{
 const base={id,language:c.language,line:c.line};
 const key=(c.absolute?'a':'r')+(c.windows?'w':'p')+':'+c.path;
 let selected=cache.get(key);
 if(!selected){selected=candidateOptions(c,index);cache.set(key,selected)}
 const {choices,match}=selected;
 if(!choices.length)return {...base,status:'unmapped',options:[],optionCount:0};
 if(choices.length>MAX_OPTIONS)return {...base,status:'ambiguous',options:[],optionCount:choices.length,match};
 // Do not guess among paths because only one of multiple candidates is long
 // enough. Preserve ambiguity. Out-of-range choices cannot be submitted.
 const eligible=choices.filter(f=>f.lines>=c.line);
 if(!eligible.length)return {...base,status:'out-of-range',options:[],optionCount:choices.length,match};
 if(choices.length>1||match==='basename-candidate'||match==='case-insensitive-candidate')return {...base,status:'choose',options:eligible,optionCount:choices.length,match};
 return {...base,status:'mapped',options:eligible,optionCount:choices.length,match};
}
export function parseTrace(raw:string,inventory:IndexedFile[]):ParsedTrace{
 if(raw.length>MAX_TRACE_CHARS)return {frames:[],truncated:true,tooLarge:true};
 // Inventory came from screened local snapshot; guard its format defensively.
 const index=indexInventory(inventory);const cache=new Map<string,CandidateOptions>();
 const frames:FrameChoice[]=[];let truncated=false;
 for(const ln of raw.split(/\r?\n/)){
   if(ln.length>MAX_TRACE_LINE){truncated=true;continue;}
   const py=ln.match(PY_FRAME);
   const node=py?null:nodeFrame(ln);
   if(!py&&!node)continue;
   if(frames.length>=MAX_FRAMES){truncated=true;break;}
   const language=py?'python':'node';
   const rawPath=py?py[1]:node!.path;
   const line=py?Number(py[2]):node!.line;
   const parts=decompose(rawPath);
   const id=frames.length+1;
   if(!parts||/\.pyw?$/i.test(parts.path)!==(language==='python')||!Number.isSafeInteger(line)||line<1||line>10_000_000){
     frames.push({id,language,line:Number.isSafeInteger(line)&&line>0&&line<=10_000_000?line:0,status:'unsupported',options:[],optionCount:0});
     continue;
   }
   frames.push(matchCandidate({...parts,line,language},index,id,cache));
 }
 return {frames,truncated,tooLarge:false};
}
export function defaultSelections(parsed:ParsedTrace):Record<number,string>{
 return Object.fromEntries(parsed.frames.filter(f=>f.status==='mapped'&&f.options.length===1).map(f=>[f.id,f.options[0].path]));
}
export function approvedLocations(parsed:ParsedTrace,selections:Record<number,string>):{locations:TraceLocation[];unresolved_count:number;truncated:boolean}{
 const locations:TraceLocation[]=[];
 for(const f of parsed.frames){
   // Whitelist the selected exact screened path again. Never use raw text.
   const chosen=f.options.find(o=>o.path===selections[f.id]);
   if(chosen&&f.match){
     locations.push({frame_no:f.id,path:chosen.path,line:f.line,language:f.language,match:f.status==='choose'||f.match==='case-insensitive-candidate'?'user-selected':f.match});
   }
 }
 return {locations,unresolved_count:parsed.frames.length-locations.length,truncated:parsed.truncated};
}
export const SAMPLE_TRACE='Traceback (most recent call last):\n  File "<string>", line 1, in <module>\n  File "/example/taskflow/service.py", line 4, in create_task\n    return add_task(title)\n           ^^^^^^^^^^^^^^^\nTypeError: add_task() missing 1 required positional argument: \'priority\'';
