import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ArrowLeft,ArrowRight,AlertTriangle,Check,ChevronDown,ChevronRight,Code2,Download,FileDiff,FileText,GitBranch,GitPullRequest,LoaderCircle,Network,ScanLine,ShieldCheck,TestTube2,X} from 'lucide-react';
import {api,type Project} from './api';
import {CopyButton} from './Workspace';
import LocalTestEvidence,{localTestPassport,type LocalTestReport} from './LocalTestEvidence';
import {useLanguage} from './i18n';
import ReviewGate,{type GateProfile,type GateReport} from './ReviewGate';
import './change-guard.css';

type Side='before'|'after';
type Confidence='resolved'|'candidate';
type ComparisonKind='demo'|'working'|'snapshots'|'folders'|'commits'|'pr';
type Node={id:string;name:string;path:string;kind:string;start:number;end:number;test:boolean};
type Line={line:number;text:string};
type Edge={source:string;target:string;path:string;line:number;kind:string;confidence:Confidence;reason:string;side:Side;from_node:Node;to_node:Node;excerpt:Line[];excerpt_withheld?:boolean};
type ChangedSymbol={node:Node;status:string;signature_changed:boolean;route_changed:boolean;side:Side;before_start?:number};
type Hunk={old_start:number;old_count:number;new_start:number;new_count:number;old:Line[];new:Line[];truncated:boolean};
type ChangedFile={path:string;status:string;before_lines:number;after_lines:number;other_side_excluded:boolean;other_side_uncertain?:boolean;graph_supported:boolean;added_lines:number|null;removed_lines:number|null;diff_limited:boolean;line_text_equal?:boolean;hunks:Hunk[]};
type Impact={node:Node;side:Side;distance:number;confidence:Confidence;chain:Edge[];status?:string;file_level?:boolean};
type Mismatch={kind:string;message:string;confidence:Confidence;call:Edge;before_declaration:Node;after_declaration:Node};
type Snap={label:string;files:number;excluded_count:number;fingerprint:string;commit?:string|null;revision?:string|null};
type Diagnostics={supported_files:number;parsed_files:number;unsupported_files:number;skipped_count:number;skipped:{path:string;reason:string}[];unresolved_calls:number;unresolved_imports:number;ambiguous_calls?:number;ambiguous_imports?:number;ambiguous_routes?:number;nodes:number;edges:number;limited:boolean};
export type ImpactReport={
 version:string;before:Snap;after:Snap;context:{kind:string;repository?:string;number?:number;merge_base?:string;head?:string};
 summary:{changed_files:number;modified:number;before_only:number;after_only:number;changed_symbols:number;signature_changes:number;route_changes:number;contract_mismatches:number;impacted_nodes:number;test_candidates:number;unknown_changed_files:number;dynamic_risks:number;limited:boolean};
 changed_files:ChangedFile[];changed_symbols:ChangedSymbol[];impact:Impact[];tests:Impact[];contract_mismatches:Mismatch[];dynamic_risks:{path:string;line:number;side:Side;kind:string;message:string}[];
 review_gate?:Record<GateProfile,GateReport>;syntax_regressions?:{path:string;line:number|null}[];
 graph:{before:Diagnostics;after:Diagnostics};ci:{status:string;checks:{name:string;status:string;conclusion?:string|null;id?:number;completed_at?:string}[];head_sha?:string;truncated?:boolean;note?:string};warnings:string[];passport:string;
};
const kindIcons={demo:ScanLine,working:FileDiff,snapshots:LayersIcon,folders:FileText,commits:GitBranch,pr:GitPullRequest};
function LayersIcon(props:{size?:number}){return <Network {...props}/>;}
const modes:{id:ComparisonKind;label:string;desc:string}[]=[
 {id:'demo',label:'Try Change Guard demo',desc:'See a real broken-call example'},
 {id:'working',label:'Working folder',desc:'Compare a saved snapshot to current files'},
 {id:'snapshots',label:'Indexed snapshots',desc:'Compare two saved projects'},
 {id:'folders',label:'Two local folders',desc:'Compare without creating an index'},
 {id:'commits',label:'GitHub commits',desc:'Compare two exact public commit SHAs'},
 {id:'pr',label:'Public GitHub PR',desc:'Compare merge base to exact PR head'}
];
const views=[['map','Impact map'],['changes','Changes'],['impact','Affected code'],['tests','Test plan'],['gate','Review Gate'],['passport','Passport']] as const;
type View=typeof views[number][0];
const short=(v:string|undefined|null)=>v?v.slice(0,12):'—';
function save(text:string,name:string){const url=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),500)}
function Badge({value}:{value:string}){const {t}=useLanguage();return <span className={'cg-badge cg-'+value.replaceAll(' ','-')}>{t(value==='resolved'?'Static link':value==='candidate'?'Candidate':value)}</span>}

function Trace({item,onEvidence}:{item:Impact;onEvidence:(e:Edge)=>void}){
 const {t}=useLanguage();
 return <div className="cg-trace">
  <div className="cg-trace-head"><div className="cg-trace-name"><strong>{item.node.name}</strong><code>{item.node.path}:{item.node.start}</code></div><Badge value={item.confidence}/>{item.status&&<Badge value={item.status}/>}{item.file_level&&<Badge value="File-level candidate"/>}</div>
  {item.chain.length===0?<small className="muted">{t(item.file_level?'Changed test file or helper':'Changed declaration itself')}</small>:<div className="cg-trace-steps">{item.chain.map((e,i)=><React.Fragment key={e.source+e.target+i}>{i>0&&<ArrowDownIcon/>}<button type="button" className="cg-trace-edge" onClick={()=>onEvidence(e)}><span><b>{e.from_node.name}</b> <ArrowRight size={12}/> <b>{e.to_node.name}</b></span><small>{e.path}:{e.line} · {t(e.kind)} · {t(e.side)}</small><Badge value={e.confidence}/></button></React.Fragment>)}</div>}
 </div>
}
function ArrowDownIcon(){return <span className="cg-down">↓</span>}
function Witness({edge,onClose}:{edge:Edge|null;onClose:()=>void}){
 const {t}=useLanguage();const panel=useRef<HTMLElement>(null);
 useEffect(()=>{if(edge&&window.innerWidth<=1100)panel.current?.scrollIntoView({block:'start',behavior:'smooth'})},[edge]);
 if(!edge)return null;
 return <aside ref={panel} className="cg-evidence" aria-label={t('Source evidence')}><div><div className="cg-eyebrow">{t('Source evidence')} · {t(edge.side)}</div><button className="icon-btn" type="button" onClick={onClose} aria-label={t('Close evidence')}><X size={17}/></button></div>
 <h3>{edge.from_node.name} → {edge.to_node.name}</h3><div className="cg-witness-meta"><code>{edge.path}:{edge.line}</code><Badge value={edge.confidence}/></div>
 <p>{t(edge.reason)}</p>{edge.excerpt.length?<div className="cg-code">{edge.excerpt.map(l=><div key={l.line} className={l.line===edge.line?'cg-line-focus':''}><span>{l.line}</span><code>{l.text}</code></div>)}</div>:<p className="muted">{t(edge.excerpt_withheld?'Excerpt withheld: the file is absent from the other screened snapshot.':'Source excerpt unavailable.')}</p>}
 <CopyButton text={edge.path+':'+edge.line+' ('+edge.side+')'} label={t('Copy reference')}/>
 <p className="muted">{t('Captured source lines, not a live runtime trace.')}</p></aside>
}
function ImpactMap({report,onEvidence}:{report:ImpactReport;onEvidence:(e:Edge)=>void}){
 const {t}=useLanguage();
 const [side,setSide]=useState<Side>(report.impact.some(x=>x.side==='after')?'after':'before');
 const links=useMemo(()=>{
   const items=[...report.tests,...report.impact].filter(x=>x.side===side&&x.chain.length);
   const edges:Edge[]=[];const seen=new Set<string>();const nodes=new Map<string,{node:Node;depth:number}>();
   for(const item of items){
     if(nodes.size>=16)break;
     const reversed=[...item.chain].reverse();
     for(let i=0;i<reversed.length;i++){
       const e=reversed[i];const key=e.source+'|'+e.target+'|'+e.kind;
       if(seen.has(key))continue;
       if(nodes.size>=16&&(!nodes.has(e.source)||!nodes.has(e.target)))continue;
       seen.add(key);edges.push(e);
       const prior=nodes.get(e.target);nodes.set(e.target,{node:e.to_node,depth:prior?Math.min(prior.depth,i):i});
       const next=nodes.get(e.source);nodes.set(e.source,{node:e.from_node,depth:next?Math.min(next.depth,i+1):i+1});
     }
   }
   const columns:Record<number,typeof nodes extends Map<string,infer V>?V[]:never>={};
   for(const n of nodes.values())(columns[n.depth]??=[]).push(n);
   const pos=new Map<string,{x:number;y:number;n:Node;depth:number}>();
   for(const [d,items] of Object.entries(columns)){
     items.sort((a,b)=>a.node.id.localeCompare(b.node.id));
     items.forEach((v,i)=>pos.set(v.node.id,{x:20+Number(d)*196,y:46+i*65,n:v.node,depth:Number(d)}));
   }
   return {edges,pos,width:Math.max(620,Math.max(0,...Array.from(pos.values()).map(p=>p.x))+192),height:Math.max(174,Math.max(0,...Array.from(pos.values()).map(p=>p.y))+56)};
 },[report,side]);
 const linkedSides=new Set([...report.impact,...report.tests].filter(x=>x.chain.length).map(x=>x.side));
 return <section className="cg-card cg-map">
  <div className="cg-section-head"><div><h3>{t('Potential impact paths')}</h3><p>{t('Follow references from changed declarations to callers and tests.')}</p></div><div className="cg-side-choice">{(['after','before'] as Side[]).map(s=><button type="button" key={s} disabled={!linkedSides.has(s)} onClick={()=>setSide(s)} className={side===s?'active':''}>{t(s)}</button>)}</div></div>
  <div className="cg-legend"><span><i/> {t('Static link')}</span><span><i className="dashed"/> {t('Candidate')}</span><span className="muted">{t('Select a node or edge to inspect evidence.')}</span></div>
  {links.edges.length?<div className="cg-graph-scroll"><svg width={links.width} height={links.height} viewBox={'0 0 '+links.width+' '+links.height} role="group" aria-label={t('Source dependency graph')}>
    {Array.from(new Set(Array.from(links.pos.values()).map(p=>p.depth))).map(d=><text x={20+d*196} y={24} className="cg-svg-column" key={d}>{d===0?t('Changed / root'):t('Step')+' '+d}</text>)}
    {links.edges.map((e,i)=>{
      const a=links.pos.get(e.source),b=links.pos.get(e.target);if(!a||!b)return null;
      const x1=a.x,y1=a.y+23,x2=b.x+164,y2=b.y+23;
      const path='M '+x1+' '+y1+' C '+(x1-25)+' '+y1+', '+(x2+25)+' '+y2+', '+x2+' '+y2;
      return <g key={i} role="button" aria-label={e.path+':'+e.line+' '+t(e.kind)} tabIndex={0} className="cg-svg-edge" onClick={()=>onEvidence(e)} onKeyDown={event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();onEvidence(e)}}}><title>{e.from_node.name+' → '+e.to_node.name+' · '+e.path+':'+e.line}</title><path d={path} fill="none" stroke="transparent" strokeWidth="13"/><path d={path} fill="none" className={e.confidence==='resolved'?'cg-wire':'cg-wire cg-wire-candidate'}/><path d={'M '+(x2+7)+' '+(y2-4)+' L '+x2+' '+y2+' L '+(x2+7)+' '+(y2+4)} fill="none" className={e.confidence==='resolved'?'cg-wire':'cg-wire cg-wire-candidate'}/></g>
    })}
    {Array.from(links.pos.values()).map(({x,y,n,depth})=>{
      const edge=links.edges.find(e=>e.source===n.id)||links.edges.find(e=>e.target===n.id);
      const name=n.kind==='module'?t('Module'):n.name;
      const label=name.length>22?name.slice(0,20)+'…':name;
      const filename=n.path.split('/').pop()||n.path;
      const file=filename.length>23?filename.slice(0,21)+'…':filename;
      return <g role="button" tabIndex={0} aria-label={n.name+' '+n.path} key={n.id} className={'cg-svg-node '+(depth===0?'cg-root':'')+(n.test?' cg-test':'')} onClick={()=>edge&&onEvidence(edge)} onKeyDown={event=>{if((event.key==='Enter'||event.key===' ')&&edge){event.preventDefault();onEvidence(edge)}}}><title>{n.path+':'+n.start+' · '+n.name}</title><rect x={x} y={y} width={164} height={46} rx={8}/><text x={x+10} y={y+18}>{label}</text><text x={x+10} y={y+33} className="cg-svg-path">{file}:{n.start}</text></g>
    })}
  </svg></div>:<div className="cg-empty">{t('No linked impact path was found in the supported source. This does not establish safety.')}</div>}
  <p className="cg-foot">{t('Arrows point from caller to dependency. Map shows up to 16 nodes from reported paths; browse affected code for more evidence.')}</p>
 </section>
}
function DiffLines({lines,side}:{lines:Line[];side:Side}){return <div className={'cg-code cg-diff-'+side}>{lines.map(l=><div key={l.line}><span>{l.line}</span><code>{l.text}</code></div>)}</div>}
function ChangedFiles({report}:{report:ImpactReport}){
 const {t}=useLanguage();const [filter,setFilter]=useState('');
 const visible=report.changed_files.filter(f=>f.path.toLowerCase().includes(filter.toLowerCase()));
 return <section className="cg-card"><div className="cg-section-head"><div><h3>{t('Screened source changes')}</h3><p>{t('Before-only and after-only are not confirmed filesystem deletions or additions.')}</p></div><input className="cg-filter" aria-label={t('Filter changes')} placeholder={t('Filter changes')} value={filter} onChange={e=>setFilter(e.target.value)}/></div>
 {report.changed_symbols.length>0&&<div className="cg-symbols"><h4>{t('Changed declarations')}</h4>{report.changed_symbols.slice(0,30).map(s=><div key={s.node.id} className="cg-symbol-row"><Code2 size={16}/><div><b>{s.node.name}</b><code>{s.node.path}:{s.node.start}</code></div><Badge value={s.status}/>{s.signature_changed&&<Badge value="Header changed"/>}{s.route_changed&&<Badge value="Route changed"/>}</div>)}{report.changed_symbols.length>30&&<p className="muted">{t('More declarations are included in the exported passport.')}</p>}</div>}
 <div className="cg-file-diffs">{visible.map(f=><details key={f.path}><summary><FileDiff size={17}/><code>{f.path}</code><Badge value={f.status}/>{f.added_lines!==null&&<span className="cg-added">+{f.added_lines}</span>}{f.removed_lines!==null&&<span className="cg-removed">−{f.removed_lines}</span>}<ChevronDown size={16}/></summary><div className="cg-file-body">{f.other_side_excluded&&<p className="cg-warning-text">{t('The other side was screened out; absence is not a deletion.')}</p>}{f.other_side_uncertain&&!f.other_side_excluded&&<p className="cg-warning-text">{t('The opposite exclusion scope is uncertain; absence does not establish a deletion or addition.')}</p>}{f.line_text_equal&&<p>{t('Text lines match, but file content fingerprint changed.')}</p>}{f.hunks.length?f.hunks.map((h,i)=><div className="cg-hunk" key={i}><header>@@ −{h.old_start},{h.old_count} +{h.new_start},{h.new_count} @@</header><div className="cg-diff-grid"><div><small>{t('before')}</small><DiffLines lines={h.old} side="before"/></div><div><small>{t('after')}</small><DiffLines lines={h.new} side="after"/></div></div>{h.truncated&&<small className="muted">{t('Excerpt limited.')}</small>}</div>):<p className="muted">{t('No inline line diff for this file. Compare the original screened snapshots.')}</p>}{f.diff_limited&&f.hunks.length>0&&<p className="muted">{t('Additional changes may be omitted by display limits.')}</p>}</div></details>)}</div>
 {!visible.length&&<div className="cg-empty">{t('No matching changed files.')}</div>}</section>
}
function ImpactList({items,onEvidence,title,desc}:{items:Impact[];onEvidence:(e:Edge)=>void;title:string;desc:string}){
 const {t}=useLanguage();const [filter,setFilter]=useState('');const [limit,setLimit]=useState(20);
 const visible=items.filter(x=>(x.node.name+' '+x.node.path).toLowerCase().includes(filter.toLowerCase()));
 return <section className="cg-card"><div className="cg-section-head"><div><h3>{t(title)}</h3><p>{t(desc)}</p></div><input className="cg-filter" aria-label={t('Filter paths')} placeholder={t('Filter paths')} value={filter} onChange={e=>{setFilter(e.target.value);setLimit(20)}}/></div>{visible.length?visible.slice(0,limit).map(x=><Trace key={x.node.id} item={x} onEvidence={onEvidence}/>):<div className="cg-empty">{t('No matching candidates. Unresolved dependencies may remain.')}</div>}{visible.length>limit&&<button type="button" className="secondary wide" onClick={()=>setLimit(n=>n+20)}>{t('Show more')}</button>}</section>
}
function CIReport({report}:{report:ImpactReport}){
 const {t}=useLanguage();return <section className="cg-card"><div className="cg-section-head"><div><h3>{t('Public CI evidence')}</h3><p>{t('Checks are reported for the exact head commit, not independent proof of test coverage.')}</p></div><Badge value={report.ci.status}/></div>{report.ci.head_sha&&<p className="muted">SHA: <code>{report.ci.head_sha}</code></p>}{report.ci.note&&<p className="muted">{t(report.ci.note)}</p>}{report.ci.checks.length?report.ci.checks.map((c,i)=><div className="cg-ci-row" key={i}><span>{c.name}{c.id&&<small className="muted"> · #{c.id}</small>}{c.completed_at&&<small className="muted"> · {c.completed_at}</small>}</span><Badge value={c.status}/><Badge value={c.conclusion||'unknown'}/></div>):<p className="muted">{t('No test execution or check result has been verified here.')}</p>}{report.ci.truncated&&<p>{t('Only the first public check page is shown.')}</p>}</section>
}

export default function ChangeGuard({projects,selected,onBack}:{projects:Project[];selected:number|null;onBack:()=>void}){
 const {t}=useLanguage();
 const ready=projects.filter(p=>!p.needs_reindex);
 const selectedProject=ready.find(p=>p.id===selected);
 const [mode,setMode]=useState<ComparisonKind>(selectedProject?.kind==='local'?'working':'demo');
 const [beforeId,setBeforeId]=useState(String(selectedProject?.id??ready[0]?.id??''));
 const [afterId,setAfterId]=useState(String(ready.find(p=>p.id!==Number(beforeId))?.id??''));
 const [beforePath,setBeforePath]=useState(''),[afterPath,setAfterPath]=useState('');
 const [githubUrl,setGithubUrl]=useState(''),[beforeSha,setBeforeSha]=useState(''),[afterSha,setAfterSha]=useState('');
 const [includeChecks,setIncludeChecks]=useState(false);
 const [loading,setLoading]=useState(false),[error,setError]=useState('');
 const [report,setReport]=useState<ImpactReport|null>(null);
 const [localTests,setLocalTests]=useState<LocalTestReport|null>(null);
 const [view,setView]=useState<View>('map');
 const [witness,setWitness]=useState<Edge|null>(null);
 const [configOpen,setConfigOpen]=useState(true);
 const abort=useRef<AbortController|null>(null);
 const resultHead=useRef<HTMLDivElement>(null);
 useEffect(()=>()=>abort.current?.abort(),[]);
 const before=ready.find(p=>p.id===Number(beforeId));const after=ready.find(p=>p.id===Number(afterId));
 const canRun=mode==='demo'||(mode==='working'&&before?.kind==='local')||(mode==='snapshots'&&!!before&&!!after&&before.id!==after.id)||(mode==='folders'&&!!beforePath.trim()&&!!afterPath.trim())||(mode==='commits'&&!!githubUrl.trim()&&/^[a-f0-9]{40}$/i.test(beforeSha.trim())&&/^[a-f0-9]{40}$/i.test(afterSha.trim()))||(mode==='pr'&&!!githubUrl.trim());
 async function run(kind:ComparisonKind=mode){
   if(loading)return;
   setLoading(true);setError('');setReport(null);setLocalTests(null);setWitness(null);setView('map');
   const controller=new AbortController();abort.current=controller;
   const body:Record<string,unknown>={kind};
   if(kind==='working'||kind==='snapshots'){body.before_id=before?.id;body.before_revision=before?.revision;if(kind==='snapshots'){body.after_id=after?.id;body.after_revision=after?.revision}}
   if(kind==='folders'){body.before_path=beforePath.trim();body.after_path=afterPath.trim()}
   if(kind==='commits'||kind==='pr'){body.github_url=githubUrl.trim();body.include_checks=includeChecks;if(kind==='commits'){body.before_sha=beforeSha.trim();body.after_sha=afterSha.trim()}}
   try{const r=await api<ImpactReport>('/change-guard','POST',body,controller.signal);setReport(r);setConfigOpen(false);setTimeout(()=>resultHead.current?.scrollIntoView({block:'start'}),0)}
   catch(e){if(!controller.signal.aborted)setError(e instanceof Error?e.message:String(e));else setError('Comparison dismissed. The local scan may finish in the background.')}
   finally{if(abort.current===controller){abort.current=null;setLoading(false)}}
 }
 function choose(k:ComparisonKind){setMode(k);setError('');if(k==='working'&&before?.kind!=='local')setBeforeId(String(ready.find(p=>p.kind==='local')?.id??''))}
 function selectWitness(e:Edge){setWitness(e)}
 const s=report?.summary;
 const passport=report?report.passport+localTestPassport(localTests,report.after.fingerprint):'';
 return <div className="cg-workspace">
  <div className="cg-header"><div><button type="button" className="cg-back" onClick={onBack}><ArrowLeft size={15}/>{t('Back to workspace')}</button><div className="cg-heading"><div className="cg-mark"><ShieldCheck size={26}/></div><div><div className="cg-eyebrow">REPOLENS / CHANGE GUARD</div><h1>{t('What could this change break?')}</h1></div></div><p>{t('Compare before and after, trace possible consequences, and prepare evidence for a review.')}</p></div><div className="cg-local"><ShieldCheck size={17}/><span>{t('Read-only · no model')}</span></div></div>
  <section className="cg-card cg-config">
   <button type="button" className="cg-config-toggle" onClick={()=>setConfigOpen(!configOpen)} aria-expanded={configOpen}><span><GitBranch size={19}/><strong>{t('Choose comparison')}</strong></span>{configOpen?<ChevronDown size={20}/>:<ChevronRight size={20}/>}</button>
   {configOpen&&<><div className="cg-mode-grid">{modes.map(m=>{const Icon=kindIcons[m.id];return <button key={m.id} type="button" className={'cg-mode '+(mode===m.id?'active':'')} aria-pressed={mode===m.id} onClick={()=>choose(m.id)} disabled={loading}><Icon size={20}/><span><strong>{t(m.label)}</strong><small>{t(m.desc)}</small></span>{mode===m.id&&<Check size={15}/>}</button>})}</div>
    <div className="cg-inputs">
    {(mode==='working'||mode==='snapshots')&&<><label>{t('Baseline snapshot')}<select value={beforeId} onChange={e=>setBeforeId(e.target.value)} disabled={loading}><option value="">{t('Select repository')}</option>{ready.filter(p=>mode==='snapshots'||p.kind==='local').map(p=><option value={p.id} key={p.id}>{p.name} · {short(p.revision)}</option>)}</select></label>{mode==='snapshots'&&<label>{t('Candidate snapshot')}<select value={afterId} onChange={e=>setAfterId(e.target.value)} disabled={loading}><option value="">{t('Select repository')}</option>{ready.filter(p=>p.id!==Number(beforeId)).map(p=><option value={p.id} key={p.id}>{p.name} · {short(p.revision)}</option>)}</select></label>}{mode==='working'&&<p className="cg-note">{t('Reads the current folder using the same privacy rules. The indexed baseline stays unchanged.')}</p>}</>}
    {mode==='folders'&&<><label>{t('Before folder (absolute path)')}<input value={beforePath} onChange={e=>setBeforePath(e.target.value)} disabled={loading} placeholder="/path/to/before"/></label><label>{t('After folder (absolute path)')}<input value={afterPath} onChange={e=>setAfterPath(e.target.value)} disabled={loading} placeholder="/path/to/after"/></label></>}
    {(mode==='commits'||mode==='pr')&&<><label className="cg-full">{mode==='pr'?t('Public pull request URL'):t('Public repository URL')}<input value={githubUrl} onChange={e=>setGithubUrl(e.target.value)} disabled={loading} placeholder={mode==='pr'?'https://github.com/owner/repo/pull/42':'https://github.com/owner/repo'}/></label>{mode==='commits'&&<><label>{t('Before commit SHA (40 hex characters)')}<input value={beforeSha} onChange={e=>setBeforeSha(e.target.value)} disabled={loading} maxLength={40}/></label><label>{t('After commit SHA (40 hex characters)')}<input value={afterSha} onChange={e=>setAfterSha(e.target.value)} disabled={loading} maxLength={40}/></label></>}<label className="cg-toggle cg-full"><input type="checkbox" checked={includeChecks} onChange={e=>setIncludeChecks(e.target.checked)} disabled={loading}/>{t('Include public GitHub check results for the head commit')}</label><p className="cg-note cg-full">{t('Only public GitHub metadata and pinned ZIP archives are downloaded. No source is uploaded.')}</p></>}
    {mode==='demo'&&<p className="cg-note cg-full">{t('The bundled before/after example adds a required parameter and leaves its caller unchanged. No demo repository is executed.')}</p>}
    </div><div className="cg-config-footer"><p>{t('Only screened source text is compared. Results are not stored as a new project.')}</p><button className="primary" type="button" disabled={!canRun||loading} onClick={()=>run()}>{loading?<LoaderCircle className="spin" size={18}/>:<ScanLine size={18}/>} {t(mode==='demo'?'Analyze demo':'Analyze change')}</button>{loading&&<button className="secondary" type="button" onClick={()=>abort.current?.abort()}>{t('Dismiss wait')}</button>}</div></>}
  </section>
  {error&&<div className="cg-alert cg-alert-error" role="alert"><AlertTriangle size={18}/><span>{t(error)}</span></div>}
  {loading&&<div className="cg-busy" role="status"><LoaderCircle className="spin" size={25}/><strong>{t('Screening snapshots and building static links…')}</strong><small>{t('No repository code or model is being run.')}</small></div>}
  {!report&&!loading&&<div className="cg-intro-grid"><div><FileDiff size={22}/><h3>{t('Detect contract changes')}</h3><p>{t('See declaration and route changes and supported call-shape mismatches.')}</p></div><div><Network size={22}/><h3>{t('Trace potential impact')}</h3><p>{t('Inspect real source locations across Python and JavaScript/TypeScript.')}</p></div><div><TestTube2 size={22}/><h3>{t('Review with evidence')}</h3><p>{t('Suggest test candidates and export a report without pretending tests ran.')}</p></div></div>}
  {report&&s&&<div className="cg-result" ref={resultHead}>
   <div className="cg-result-heading"><div><div className="cg-eyebrow">{t('COMPARISON COMPLETE')}</div><h2>{report.before.label} <ArrowRight size={21}/> {report.after.label}</h2><p>{t('Snapshot fingerprints')}: <code>{short(report.before.fingerprint)}</code> → <code>{short(report.after.fingerprint)}</code>{report.context.number&&<span> · PR #{report.context.number}</span>}</p></div><button type="button" className="primary" onClick={()=>save(passport,'repolens-change-passport.md')}><Download size={17}/>{t('Export passport')}</button></div>
   <div className={'cg-alert '+(s.contract_mismatches?'cg-alert-warn':'cg-alert-neutral')}><AlertTriangle size={21}/><div><strong>{s.contract_mismatches?t('Candidate call-binding regressions')+': '+s.contract_mismatches:t('No supported call-binding regression detected')}</strong><p>{t('This is not a safety verdict. Static links and tests are candidates for review.')}</p></div>{report.contract_mismatches.length>0&&<button type="button" className="secondary compact cg-inspect-alert" onClick={()=>{setView('map');selectWitness(report.contract_mismatches[0].call)}}>{t('Inspect first mismatch')} <ArrowRight size={14}/></button>}</div>
   <div className="cg-metrics">{[[s.changed_files,'Changed files',false],[s.signature_changes,'Header changes',false],[s.impacted_nodes,'Affected nodes',false],[s.test_candidates,'Test candidates',false],[s.contract_mismatches,'Contract candidates',s.contract_mismatches>0],[s.unknown_changed_files,'Unknown changed files',s.unknown_changed_files>0]].map(([v,k,warning])=><div key={String(k)} className={warning?'cg-metric-warn':''}><strong>{v}</strong><span>{t(String(k))}</span></div>)}</div>
   <div className="cg-result-nav" role="navigation" aria-label={t('Change report views')}>{views.map(([id,label])=><button key={id} type="button" className={view===id?'active':''} onClick={()=>{setView(id);setWitness(null)}}>{t(label)}</button>)}</div>
   <div className={'cg-report-layout '+(witness?'has-evidence':'')}><div className="cg-report-main">
    {view==='map'&&<><ImpactMap report={report} onEvidence={selectWitness}/>{report.contract_mismatches.length>0&&<section className="cg-card"><div className="cg-section-head"><div><h3>{t('Candidate contract regressions')}</h3><p>{t('Plain Python call arguments fit the old declaration but not the new one.')}</p></div></div>{report.contract_mismatches.map((m,i)=><button type="button" className="cg-mismatch" key={i} onClick={()=>selectWitness(m.call)}><AlertTriangle size={19}/><div><b>{m.call.from_node.name} → {m.after_declaration.name}</b><code>{m.call.path}:{m.call.line} → {m.after_declaration.path}:{m.after_declaration.start}</code><small>{t(m.message)}</small></div><ChevronRight size={18}/></button>)}</section>}<section className="cg-card cg-limits"><h3>{t('Coverage and limitations')}</h3><p>{report.graph.before.parsed_files} / {report.graph.before.supported_files} {t('supported files parsed before')} · {report.graph.after.parsed_files} / {report.graph.after.supported_files} {t('supported files parsed after')}</p><p>{t('Unresolved calls')}: {report.graph.before.unresolved_calls} → {report.graph.after.unresolved_calls}; {t('unresolved imports')}: {report.graph.before.unresolved_imports} → {report.graph.after.unresolved_imports}.</p>{(report.graph.before.ambiguous_calls||0)+(report.graph.before.ambiguous_imports||0)+(report.graph.before.ambiguous_routes||0)+(report.graph.after.ambiguous_calls||0)+(report.graph.after.ambiguous_imports||0)+(report.graph.after.ambiguous_routes||0)>0&&<p>{t('Ambiguous reference groups limited')}: {(report.graph.before.ambiguous_calls||0)+(report.graph.before.ambiguous_imports||0)+(report.graph.before.ambiguous_routes||0)} → {(report.graph.after.ambiguous_calls||0)+(report.graph.after.ambiguous_imports||0)+(report.graph.after.ambiguous_routes||0)}.</p>}{report.dynamic_risks.length>0&&<div className="cg-dynamic"><h4>{t('Unknown dynamic impact')}</h4>{report.dynamic_risks.map((r,i)=><div key={i}><AlertTriangle size={15}/><div><code>{r.path}:{r.line} · {t(r.side)}</code><p>{t(r.message)}</p></div></div>)}</div>}<ul>{report.warnings.map(w=><li key={w}>{t(w)}</li>)}</ul>{report.graph.after.skipped.length>0&&<details><summary>{t('Skipped parser files')}</summary>{report.graph.after.skipped.map(f=><p key={f.path}><code>{f.path}</code> · {t(f.reason)}</p>)}</details>}</section></>}
    {view==='changes'&&<ChangedFiles report={report}/>}
    {view==='impact'&&<ImpactList items={report.impact} onEvidence={selectWitness} title="Affected code candidates" desc="Each path exists in one captured snapshot. Static links are not runtime guarantees."/>}
    {view==='tests'&&<><ImpactList items={report.tests} onEvidence={selectWitness} title="Suggested test plan" desc="These tests may exercise changed paths. RepoLens has not run them."/><CIReport report={report}/><LocalTestEvidence value={localTests} setValue={setLocalTests} fingerprint={report.after.fingerprint}/></>}
    {view==='gate'&&(report.review_gate?<ReviewGate reports={report.review_gate} syntax={report.syntax_regressions||[]} onMap={()=>{setView('map');if(report.contract_mismatches.length)selectWitness(report.contract_mismatches[0].call)}} onChanges={()=>setView('changes')} onTests={()=>setView('tests')}/>:<div className="cg-empty">{t('A fresh comparison is required for Review Gate.')}</div>)}
    {view==='passport'&&<section className="cg-card"><div className="cg-section-head"><div><h3>{t('Change passport')}</h3><p>{t('Share a review aid, not an automatic approval. No code excerpts or absolute paths are included.')}</p></div><CopyButton text={passport} label={t('Copy passport')}/></div><pre className="cg-passport">{passport}</pre></section>}
   </div><Witness edge={witness} onClose={()=>setWitness(null)}/></div>
  </div>}
 </div>
}
