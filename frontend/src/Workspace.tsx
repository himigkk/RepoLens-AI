import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ChevronDown,ChevronRight,FileCode2,Folder,FolderOpen,Search,Code2,Copy,Check,AlertTriangle,X} from 'lucide-react';
import type {IndexedFile,Source,FullFile} from './api';
import {useLanguage} from './i18n';

type TreeNode={name:string;path:string;file?:IndexedFile;children:Map<string,TreeNode>};
function treeFor(files:IndexedFile[]){
 const root:TreeNode={name:'',path:'',children:new Map()};
 for(const file of files){
   let node=root;
   for(const name of file.path.split('/')){
     if(!node.children.has(name))node.children.set(name,{name,path:node.path?node.path+'/'+name:name,children:new Map()});
     node=node.children.get(name)!;
   }
   node.file=file;
 }
 return root;
}
export function FileTree({files,filter,active,onOpen}:{files:IndexedFile[];filter:string;active?:string;onOpen:(path:string)=>void}){
 const {t}=useLanguage();
 const tree=useMemo(()=>treeFor(files),[files]);
 const [expanded,setExpanded]=useState<Set<string>>(new Set());
 useEffect(()=>{
   if(!active)return;
   setExpanded(old=>{const next=new Set(old);const parts=active.split('/');parts.pop();for(let i=1;i<=parts.length;i++)next.add(parts.slice(0,i).join('/'));return next});
 },[active]);
 function toggle(path:string){setExpanded(old=>{const next=new Set(old);next.has(path)?next.delete(path):next.add(path);return next})}
 function render(node:TreeNode,level:number):React.ReactNode{
   const kids=Array.from(node.children.values()).sort((a,b)=>Number(!!a.file)-Number(!!b.file)||a.name.localeCompare(b.name));
   return kids.map(child=>child.file?<button key={child.path} style={{paddingLeft:8+level*14}} type="button" className={'file-link '+(active===child.path?'active':'')} aria-current={active===child.path?'true':undefined} title={child.path} onClick={()=>onOpen(child.path)}><FileCode2 size={15}/><span>{child.name}</span></button>:<React.Fragment key={child.path}><button type="button" className="file-link folder-link" style={{paddingLeft:8+level*14}} title={child.path} aria-expanded={expanded.has(child.path)} onClick={()=>toggle(child.path)}>{expanded.has(child.path)?<ChevronDown size={12}/>:<ChevronRight size={12}/>}{expanded.has(child.path)?<FolderOpen size={15}/>:<Folder size={15}/>}<span>{child.name}</span></button>{expanded.has(child.path)&&render(child,level+1)}</React.Fragment>);
 }
 if(filter.trim()){
   const matches=files.filter(f=>f.path.toLowerCase().includes(filter.trim().toLowerCase()));
   return <>{matches.length?matches.map(f=><button key={f.path} className={'file-link '+(active===f.path?'active':'')} onClick={()=>onOpen(f.path)} title={f.path}><FileCode2 size={15}/><span>{f.path}</span></button>):<small className="muted">{t('No matching files')}</small>}</>;
 }
 return <>{render(tree,0)}</>;
}
export type SymbolResult={path:string;name:string;start:number;end:number};
export function SymbolFinder({run,open,disabled}:{run:(q:string)=>Promise<{symbols:SymbolResult[];truncated:boolean}>;open:(s:SymbolResult)=>void;disabled:boolean}){
 const {t}=useLanguage();
 const [query,setQuery]=useState('');
 const [result,setResult]=useState<{symbols:SymbolResult[];truncated:boolean}|null>(null);
 const [loading,setLoading]=useState(false);
 const [error,setError]=useState('');
 async function find(e:React.FormEvent){e.preventDefault();setLoading(true);setError('');setResult(null);try{setResult(await run(query))}catch(e){setError(e instanceof Error?e.message:String(e))}finally{setLoading(false)}}
 return <div className="symbol-finder"><form onSubmit={find}><div className="file-search"><Code2 size={14}/><input aria-label={t('Find Python symbol')} placeholder={t('Class or function…')} maxLength={128} value={query} disabled={loading} onChange={e=>{setQuery(e.target.value);setResult(null)}}/><button type="submit" className="symbol-go" disabled={disabled||loading} aria-label={t('Find symbols')}><Search size={16}/></button></div></form><p className="muted text-xs">{t('Python declarations only · no code execution')}</p>{loading&&<p className="muted text-xs">{t('Finding symbols…')}</p>}{error&&<p role="alert" className="muted">{error}</p>}{result&&<div className="symbol-results">{result.symbols.length?result.symbols.map((s,i)=><button key={s.path+':'+s.start+':'+i} className="symbol-row" onClick={()=>open(s)}><Code2 size={14}/><span><strong>{s.name}</strong><small>{s.path}:{s.start}</small></span></button>):<p className="muted text-xs">{t('No matching Python symbols')}</p>}{result.truncated&&<p className="muted text-xs">{t('First 100 shown. Narrow your query.')}</p>}</div>}</div>
}
export function InlineCitations({text,sources,onOpen}:{text:string;sources:Source[];onOpen:(s:Source)=>void}){
 const {t}=useLanguage();
 return <>{text.split(/(\[\d{1,18}(?:\s*[,;–-]\s*\d{1,18})*\])/g).map((part,i)=>{
   if(i%2===0)return <React.Fragment key={i}>{part}</React.Fragment>;
   return <span key={i} className="citation-group">{part.split(/(\d{1,18})/g).map((n,j)=>{
     if(j%2===0)return <React.Fragment key={j}>{n}</React.Fragment>;
     const source=sources.find(s=>s.id===Number(n));
     return source?<button type="button" className="inline-citation" key={j} title={source.path+':'+source.start+'–'+source.end} aria-label={t('Open citation')+' '+n} onClick={()=>onOpen(source)}>{n}</button>:<span key={j} className="invalid-inline" title={t('Citation not in supplied evidence')}>{n}</span>;
   })}</span>;
 })}</>;
}
export function CopyButton({text,label}:{text:string;label:string}){
 const {t}=useLanguage();
 const [status,setStatus]=useState<'idle'|'copied'|'error'>('idle');
 useEffect(()=>setStatus('idle'),[text]);
 async function copy(){try{await navigator.clipboard.writeText(text);setStatus('copied')}catch{setStatus('error')}}
 return <button className="secondary compact copy-button" type="button" onClick={copy} aria-label={label} title={label}>{status==='copied'?<Check size={14}/>:status==='error'?<AlertTriangle size={14}/>:<Copy size={14}/>}<span aria-live="polite">{status==='copied'?t('Copied'):status==='error'?t('Copy failed'):label}</span></button>
}


// Match Python str.splitlines(), used by the index and its evidence ranges.
function splitLines(text:string){
 if(!text)return [];
 const result=text.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/);
 if(result[result.length-1]==='')result.pop();
 return result;
}
const WINDOW_LINES=350;
export const SourceViewer=React.memo(function SourceViewer({file,range,onClose}:{file:FullFile;range:[number,number];onClose:()=>void}){
 const {t}=useLanguage();
 const lines=useMemo(()=>splitLines(file.content),[file.content]);
 const first=Math.max(1,range[0]);
 const last=Math.max(first,Math.min(range[1],lines.length));
 const [page,setPage]=useState(Math.floor((first-1)/WINDOW_LINES));
 const [target,setTarget]=useState(first);
 const [jump,setJump]=useState(String(first));
 const lineRef=useRef<HTMLDivElement>(null);
 const content=useRef<HTMLDivElement>(null);
 const begin=page*WINDOW_LINES;
 const end=Math.min(lines.length,begin+WINDOW_LINES);
 useEffect(()=>{lineRef.current?.scrollIntoView({block:'center',inline:'nearest'})},[page,target]);
 function move(line:number){
   const value=Math.max(1,Math.min(lines.length,line));
   setTarget(value);setPage(Math.floor((value-1)/WINDOW_LINES));setJump(String(value));
 }
 return <div className="source-panel" aria-label={t('Indexed source viewer')}>
  <div className="source-head"><FileCode2 size={17}/><div><strong>{file.path}</strong><small>{file.lines} {t('lines · indexed snapshot')}</small></div><button className="icon-btn" onClick={onClose} aria-label={t('Close source')}><X size={18}/></button></div>
  <div className="source-tools"><span>{t('Lines')} {first}–{last}</span><div className="source-copy-actions"><CopyButton text={lines.slice(first-1,last).join('\n')} label={t('Copy range')}/><CopyButton text={file.path+':'+first+'–'+last} label={t('Copy reference')}/></div></div>
  <div className="source-nav"><form onSubmit={e=>{e.preventDefault();const n=Number(jump);if(Number.isInteger(n)&&n>=1&&n<=lines.length)move(n)}}><label>{t('Line')} <input type="number" min={1} max={Math.max(1,lines.length)} required value={jump} onChange={e=>setJump(e.target.value)} aria-label={t('Go to line')}/></label><button className="secondary compact" type="submit" disabled={!lines.length}>{t('Go')}</button></form>{lines.length>WINDOW_LINES&&<div className="source-pages"><button type="button" className="icon-btn" aria-label={t('Previous lines')} disabled={page===0} onClick={()=>move(begin-WINDOW_LINES+1)}><ChevronRight size={14} style={{transform:'rotate(180deg)'}}/></button><small>{begin+1}–{end} / {lines.length}</small><button type="button" className="icon-btn" aria-label={t('Next lines')} disabled={end>=lines.length} onClick={()=>move(end+1)}><ChevronRight size={14}/></button></div>}</div>
  <div className="source-content" ref={content}>{lines.slice(begin,end).map((text,i)=>{const number=begin+i+1;return <div ref={number===target?lineRef:undefined} key={number} className={number>=first&&number<=last?'highlight':''}><span>{number}</span><code>{text||' '}</code></div>})}{!lines.length&&<p className="muted text-xs p-3">{t('Empty file')}</p>}</div>
 </div>;
});
