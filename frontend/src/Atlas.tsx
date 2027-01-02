import React,{useEffect,useMemo,useRef,useState} from 'react';
import {Network,ArrowDownLeft,ArrowUpRight,ArrowRight,Download,FileCode2,Filter,LoaderCircle,Search,ShieldCheck,AlertTriangle} from 'lucide-react';
import {api,type Project} from './api';
import {useLanguage} from './i18n';
import './atlas.css';

type AtlasFile={id:number;path:string;language:string;parsed:boolean;test:boolean;declarations:number;entry_hint:boolean;incoming:number;outgoing:number;static_incoming:number;static_outgoing:number;shown_incoming:number;shown_outgoing:number};
type Witness={line:number;kind:string;confidence:'resolved'|'candidate'};
type Relation={from_id:number;to_id:number;static_refs:number;candidate_refs:number;static_import:boolean;witnesses:Witness[];witnesses_omitted:number};
export type AtlasReport={version:string;revision:string;fingerprint:string;summary:{screened_files:number;supported_files:number;parsed_files:number;unparsed_supported:number;unsupported_files:number;excluded_entries:number;unsafe_names_omitted:number;represented_files:number;relations:number;static_relations:number;candidate_only_relations:number;shown_relations:number;cycle_groups:number;graph_limited:boolean;display_limited:boolean};files:AtlasFile[];relations:Relation[];cycles:{members:number[];total_members:number}[];diagnostics:{unresolved_calls:number;unresolved_imports:number;ambiguous_calls:number;ambiguous_imports:number;ambiguous_routes:number;skipped_count:number};warnings:string[];markdown:string};
type LinkMode='all'|'static'|'candidate';
type FilterMode='all'|'source'|'test'|'landmarks'|'unparsed';

function bestFile(report:AtlasReport|null){
 return report?[...report.files].sort((a,b)=>Number(b.parsed)-Number(a.parsed)||Number(a.test)-Number(b.test)||b.static_incoming-a.static_incoming||b.static_outgoing-a.static_outgoing||a.path.localeCompare(b.path))[0]:undefined;
}
export default function Atlas({project,onOpen,initialReport,onBuilt,onReload}:{project:Project;onOpen:(path:string,start:number,end:number,revision:string)=>void;initialReport:AtlasReport|null;onBuilt:(report:AtlasReport|null)=>void;onReload:()=>void}){
 const {t}=useLanguage();
 const [report,setReport]=useState<AtlasReport|null>(initialReport);
 const [loading,setLoading]=useState(false),[error,setError]=useState('');
 const [selected,setSelected]=useState<number|null>(()=>bestFile(initialReport)?.id??null);
 const [query,setQuery]=useState(''),[filter,setFilter]=useState<FilterMode>('all'),[linkMode,setLinkMode]=useState<LinkMode>('all');
 const [sort,setSort]=useState<'incoming'|'outgoing'|'path'>('incoming');
 const [fileLimit,setFileLimit]=useState(40),[incomingLimit,setIncomingLimit]=useState(20),[outgoingLimit,setOutgoingLimit]=useState(20);
 const request=useRef<AbortController|null>(null);
 const detail=useRef<HTMLDivElement>(null);
 const cyclePanel=useRef<HTMLElement>(null);
 useEffect(()=>()=>request.current?.abort(),[]);
 const inventory=useMemo(()=>new Map(report?.files.map(f=>[f.id,f])||[]),[report]);
 const adjacency=useMemo(()=>{
   const incoming=new Map<number,Relation[]>(),outgoing=new Map<number,Relation[]>();
   for(const r of report?.relations||[]){
    if(!incoming.has(r.to_id))incoming.set(r.to_id,[]);
    if(!outgoing.has(r.from_id))outgoing.set(r.from_id,[]);
    incoming.get(r.to_id)!.push(r);outgoing.get(r.from_id)!.push(r);
   }
   return {incoming,outgoing};
 },[report]);
 const visible=useMemo(()=>{
  const needle=query.trim().toLowerCase();
  return (report?.files||[]).filter(f=>(!needle||f.path.toLowerCase().includes(needle))&&(filter==='all'||filter==='source'&&!f.test||filter==='test'&&f.test||filter==='landmarks'&&f.entry_hint||filter==='unparsed'&&!f.parsed)).sort((a,b)=>sort==='path'?a.path.localeCompare(b.path):sort==='outgoing'?b.static_outgoing-a.static_outgoing||b.outgoing-a.outgoing||a.path.localeCompare(b.path):b.static_incoming-a.static_incoming||b.incoming-a.incoming||a.path.localeCompare(b.path));
 },[report,query,filter,sort]);
 const chosen=selected!==null?inventory.get(selected):undefined;
 const incoming=chosen?adjacency.incoming.get(chosen.id)||[]:[];
 const outgoing=chosen?adjacency.outgoing.get(chosen.id)||[]:[];
 const matching=(relations:Relation[])=>relations.filter(r=>linkMode==='all'||linkMode==='static'&&r.static_refs>0||linkMode==='candidate'&&r.static_refs===0).sort((a,b)=>Number(b.static_refs>0)-Number(a.static_refs>0)||b.static_refs-a.static_refs||b.candidate_refs-a.candidate_refs||a.from_id-b.from_id||a.to_id-b.to_id);
 const pick=(id:number,scroll=false)=>{
  setSelected(id);setIncomingLimit(20);setOutgoingLimit(20);
  if(scroll)window.setTimeout(()=>detail.current?.scrollIntoView({block:'start',behavior:'smooth'}),30);
 };
 async function build(){
  if(loading||!project.revision)return;
  const controller=new AbortController();request.current=controller;
  setLoading(true);setError('');setReport(null);onBuilt(null);setSelected(null);setQuery('');setFilter('all');setLinkMode('all');setFileLimit(40);
  try{
   const result=await api<AtlasReport>('/projects/'+project.id+'/atlas?revision='+encodeURIComponent(project.revision),'GET',undefined,controller.signal);
   if(controller.signal.aborted)return;
   setReport(result);onBuilt(result);
   const best=bestFile(result);
   if(best)pick(best.id);
  }catch(e){if(!controller.signal.aborted)setError(e instanceof Error?e.message:String(e))}
  finally{if(request.current===controller){request.current=null;setLoading(false)}}
 }
 function dismiss(){
  request.current?.abort();request.current=null;setLoading(false);setError('Atlas wait dismissed. Local analysis may finish in the background.');
 }
 function save(text:string,name:string,type:string){
  const url=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),500);
 }
 function evidence(path:string,line:number){if(report)onOpen(path,line,line,report.revision)}
 function pairCard(r:Relation,side:'incoming'|'outgoing'){
  const source=inventory.get(r.from_id),target=inventory.get(r.to_id);
  if(!source||!target)return null;
  const other=side==='incoming'?source:target;
  return <article className="atlas-relation" key={r.from_id+':'+r.to_id}>
    <button className="atlas-rel-title" type="button" onClick={()=>pick(other.id,true)}><FileCode2 size={16}/><code>{other.path}</code><ArrowRight size={14}/></button>
    <div className="atlas-badges">{r.static_refs>0&&<span className="atlas-tag atlas-static">{t('Static references')}: {r.static_refs}</span>}{r.candidate_refs>0&&<span className="atlas-tag atlas-candidate">{t('Candidate references')}: {r.candidate_refs}</span>}{!other.parsed&&<span className="atlas-tag atlas-candidate">{t('Not parsed')}</span>}</div>
    {r.witnesses.map(w=><button type="button" className="atlas-witness" key={w.kind+':'+w.confidence} onClick={()=>evidence(source.path,w.line)}><span><code>{source.path}:{w.line}</code><small>{t(w.kind)} · {t(w.confidence==='resolved'?'Static link':'Candidate')}</small></span><ArrowUpRight size={14}/></button>)}
    {r.witnesses_omitted>0&&<small className="muted">{t('Additional witness types omitted')}: {r.witnesses_omitted}</small>}
  </article>
 }
 const s=report?.summary;
 const hot=report?[...report.files].filter(f=>!f.test&&f.parsed&&f.static_incoming>0).sort((a,b)=>b.static_incoming-a.static_incoming||a.path.localeCompare(b.path)).slice(0,4):[];
 const landmarks=report?.files.filter(f=>f.entry_hint).slice(0,6)||[];
 const filteredIncoming=matching(incoming),filteredOutgoing=matching(outgoing);
 return <section className="atlas-view">
  <div className="atlas-head"><div className="hero-icon small"><Network size={26}/></div><div><h3>{t('Architecture Atlas')}</h3><p>{t('Explore an unfamiliar repository through actual file relationships and source locations. No model required.')}</p></div><div className="atlas-local"><ShieldCheck size={16}/>{t('Read-only · no model')}</div></div>
  {!report&&<div className="atlas-start"><h3>{t('Map this indexed snapshot')}</h3><p>{t('Build a bounded static map of Python, JavaScript and TypeScript imports, calls and route candidates. It reads only the captured index, not live files.')}</p><button className="primary" type="button" disabled={loading||!project.revision} onClick={build}>{loading?<LoaderCircle size={18} className="spin"/>:<Network size={18}/>} {t(loading?'Mapping screened source…':'Build architecture atlas')}</button>{loading&&<button className="secondary" type="button" onClick={dismiss}>{t('Dismiss wait')}</button>}</div>}
  {error&&<div className="cg-alert cg-alert-error" role="alert"><AlertTriangle size={18}/><span>{t(error)}</span>{error==='Project index changed. Build the atlas again.'&&<button type="button" className="secondary compact" onClick={onReload}>{t('Reload snapshot')}</button>}</div>}
  {report&&s&&<>
   <div className="atlas-toolbar"><p>{t('Snapshot revision')}: <code>{report.revision.slice(0,12)}</code></p><button className="secondary compact" type="button" onClick={build}>{t('Rebuild atlas')}</button><button className="secondary compact" type="button" onClick={()=>save(report.markdown,'repolens-architecture.md','text/markdown;charset=utf-8')}><Download size={15}/>{t('Export architecture Markdown')}</button><button className="secondary compact" type="button" onClick={()=>save(JSON.stringify({...report,markdown:undefined},null,2)+'\n','repolens-architecture.json','application/json')}><Download size={15}/>{t('Export architecture JSON')}</button></div>
   <div className="atlas-metrics">
    {[[s.parsed_files+' / '+s.supported_files,'Parsed supported files'],[s.static_relations,'Static file pairs'],[s.candidate_only_relations,'Candidate-only file pairs']].map(([value,label])=><div key={label}><strong>{value}</strong><span>{t(String(label))}</span></div>)}
    <button type="button" className="atlas-metric-link" aria-label={t('Jump to import-cycle groups')} onClick={()=>cyclePanel.current?.scrollIntoView({block:'start',behavior:'smooth'})}><strong>{s.cycle_groups}<ArrowRight size={16}/></strong><span>{t('Import-cycle groups')}</span></button>
   </div>
   {(s.graph_limited||s.display_limited||s.unparsed_supported>0)&&<div className="cg-alert cg-alert-warn"><AlertTriangle size={20}/><div><strong>{t('Atlas is partial')}</strong><p>{t('Some source was unparsed or relationship details were limited. Missing links do not establish independence.')}</p></div></div>}
   <div className="atlas-guide">
    <article><h4>{t('High fan-in files')}</h4><p>{t('Many distinct files have static references to these files. This is not a risk score.')}</p>{hot.length?hot.map(f=><button key={f.id} type="button" onClick={()=>pick(f.id,true)}><code>{f.path}</code><span>{f.static_incoming} <ArrowDownLeft size={13}/></span></button>):<small className="muted">{t('No supported static incoming relationship detected.')}</small>}</article>
    <article><h4>{t('Filename landmarks')}</h4><p>{t('Conventional names are starting suggestions, not verified entry points.')}</p>{landmarks.length?landmarks.map(f=><button key={f.id} type="button" onClick={()=>pick(f.id,true)}><code>{f.path}</code><ArrowRight size={14}/></button>):<small className="muted">{t('No conventional filename landmark found.')}</small>}</article>
   </div>
   <div className="atlas-grid">
    <div className="atlas-inventory">
     <h4>{t('Explore files')}</h4><div className="atlas-filter"><Search size={16}/><input aria-label={t('Filter architecture files')} placeholder={t('Filter architecture files')} value={query} onChange={e=>{setQuery(e.target.value);setFileLimit(40)}}/></div>
     <label className="atlas-select"><Filter size={14}/><select aria-label={t('Architecture file filter')} value={filter} onChange={e=>{setFilter(e.target.value as FilterMode);setFileLimit(40)}}><option value="all">{t('All represented files')}</option><option value="source">{t('Non-test files')}</option><option value="test">{t('Test files')}</option><option value="landmarks">{t('Filename landmarks')}</option><option value="unparsed">{t('Not parsed')}</option></select></label>
     <label className="atlas-select"><select aria-label={t('Sort architecture files')} value={sort} onChange={e=>{setSort(e.target.value as typeof sort);setFileLimit(40)}}><option value="incoming">{t('Most static incoming')}</option><option value="outgoing">{t('Most static outgoing')}</option><option value="path">{t('File path')}</option></select></label>
     <p className="atlas-tiny">{visible.length} / {s.represented_files} {t('represented files')}</p>
     {visible.slice(0,fileLimit).map(f=><button key={f.id} className={'atlas-file '+(f.id===selected?'active':'')} aria-pressed={f.id===selected} type="button" onClick={()=>pick(f.id,window.innerWidth<900)}><span><code>{f.path}</code><small>{f.language}{f.test?' · '+t('Test file'):''}{!f.parsed?' · '+t('Not parsed'):''}</small></span><span className="atlas-file-count" title={t('Static incoming / outgoing')}>{f.static_incoming} / {f.static_outgoing}</span></button>)}
     {!visible.length&&<p className="atlas-tiny">{t('No matching files.')}</p>}
     {visible.length>fileLimit&&<button type="button" className="secondary wide" onClick={()=>setFileLimit(n=>n+40)}>{t('Show more')}</button>}
    </div>
    <div className="atlas-detail" ref={detail}>
      {chosen?<><div className="atlas-chosen"><div><p>{t('Selected file')}</p><h4><code>{chosen.path}</code></h4><small>{chosen.declarations} {t('indexed declarations')} · {t(chosen.parsed?'Parsed':'Not parsed')}</small></div><button className="secondary compact" type="button" onClick={()=>evidence(chosen.path,1)}>{t('Open indexed file')} <ArrowUpRight size={15}/></button></div>
      <div className="atlas-direction"><span><ArrowDownLeft size={17}/>{chosen.incoming} {t('Incoming files')}</span><span>{chosen.outgoing} {t('Outgoing files')}<ArrowUpRight size={17}/></span></div>
      <label className="atlas-select"><select aria-label={t('Relationship filter')} value={linkMode} onChange={e=>{setLinkMode(e.target.value as LinkMode);setIncomingLimit(20);setOutgoingLimit(20)}}><option value="all">{t('All relationship pairs')}</option><option value="static">{t('Pairs with static references')}</option><option value="candidate">{t('Candidate-only pairs')}</option></select></label>
      <div className="atlas-links">
       <div><h4><ArrowDownLeft size={17}/>{t('Files that reference this file')}</h4><small className="muted">{chosen.shown_incoming} / {chosen.incoming} {t('available in report')}</small>{filteredIncoming.slice(0,incomingLimit).map(r=>pairCard(r,'incoming'))}{!filteredIncoming.length&&<p className="atlas-empty">{t('No matching displayed relationships.')}</p>}{filteredIncoming.length>incomingLimit&&<button className="secondary wide" type="button" onClick={()=>setIncomingLimit(n=>n+20)}>{t('Show more')}</button>}</div>
       <div><h4><ArrowUpRight size={17}/>{t('Files referenced by this file')}</h4><small className="muted">{chosen.shown_outgoing} / {chosen.outgoing} {t('available in report')}</small>{filteredOutgoing.slice(0,outgoingLimit).map(r=>pairCard(r,'outgoing'))}{!filteredOutgoing.length&&<p className="atlas-empty">{t('No matching displayed relationships.')}</p>}{filteredOutgoing.length>outgoingLimit&&<button className="secondary wide" type="button" onClick={()=>setOutgoingLimit(n=>n+20)}>{t('Show more')}</button>}</div>
      </div>
      {(!chosen.parsed||chosen.shown_incoming<chosen.incoming||chosen.shown_outgoing<chosen.outgoing)&&<p className="atlas-tiny">{t('Some relationships may be unavailable because of parser or display limits.')}</p>}
      </>:<p className="atlas-empty">{t('No graph modules represented. Check supported source and parser limits.')}</p>}
    </div>
   </div>
   <section className="atlas-section" ref={cyclePanel}><h4>{t('Import-cycle groups')}</h4><p>{t('These are unordered strongly connected groups of observed resolved imports, not runtime execution cycles.')}</p>{report.cycles.length?report.cycles.map((g,i)=><div className="atlas-cycle" key={i}><strong>{t('Group')} {i+1} · {g.total_members} {t('files')}</strong><div>{g.members.map(id=><button type="button" key={id} onClick={()=>pick(id,true)}><code>{inventory.get(id)?.path}</code><ArrowRight size={13}/></button>)}</div>{g.members.length<g.total_members&&<small className="muted">{t('Additional members omitted by display limits.')}</small>}</div>):<p className="atlas-empty">{t('No multi-file group detected in the observed resolved import graph; other cycles may exist.')}</p>}{report.cycles.length<s.cycle_groups&&<p className="atlas-tiny">{t('Additional groups omitted by display limits.')}</p>}</section>
   <details className="atlas-section atlas-limits"><summary>{t('Coverage and limitations')}</summary><p>{s.screened_files} {t('screened files')} · {s.unsupported_files} {t('unsupported files')} · {s.excluded_entries} {t('excluded entries')} · {s.unparsed_supported} {t('unparsed supported files')}</p>{s.unsafe_names_omitted>0&&<p>{s.unsafe_names_omitted} {t('unsafe legacy path labels omitted; reindex to apply the updated path policy.')}</p>}<p>{s.shown_relations}/{s.relations} {t('relationship pairs shown')} · {report.diagnostics.unresolved_imports} {t('unresolved imports')} · {report.diagnostics.unresolved_calls} {t('Unresolved calls')}</p><ul>{report.warnings.map(w=><li key={w}>{t(w)}</li>)}</ul><p>{t('Exports include relative paths and source locations, but not source excerpts. Review before sharing.')}</p></details>
  </>}
 </section>;
}
