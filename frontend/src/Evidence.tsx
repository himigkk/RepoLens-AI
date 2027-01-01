import React from 'react';
import {FileCode2,ShieldCheck,Check,AlertTriangle,Search} from 'lucide-react';
import {describeStrategy,type SearchResult,type Source,type PrivacyReport} from './api';

const exclusionLabels:Record<string,string>={
  'ignored':'Ignored by repository policy','secret-content':'Detected credential pattern','blocked-path':'Protected path',
  'unsupported-file-type':'Unsupported file type','symlink-or-reparse-point':'Link or reparse point',
  'too-large':'File exceeds size limit','binary-or-non-utf8':'Binary or non-UTF-8',
  'unsafe-ignore-rules':'Unsafe ignore rules','invalid-archive-path':'Invalid archive path',
  'duplicate-archive-path':'Duplicate archive path','unreadable':'Unreadable entry'
};
export function PrivacyDetails({report,showFiles=true}:{report:PrivacyReport;showFiles?:boolean}){
  const count=report.excluded_count||0;
  const excluded=report.excluded||[];
  const warnings=report.warnings||[];
  return <section className="privacy-details">
    <div className="privacy-summary"><ShieldCheck size={18}/><div><strong>{count} {count===1?'entry':'entries'} excluded</strong><small>Protected paths, ignore rules and detected credential patterns are filtered.</small></div></div>
    {warnings.length>0&&<div className="notice" role="status"><AlertTriangle size={16}/><div>{warnings.map((warning,i)=><div key={i}>{warning}</div>)}</div></div>}
    {showFiles&&excluded.length>0&&<details className="exclusions" open={count<=5}>
      <summary>Excluded paths · {excluded.length}{count>excluded.length?' shown':''}</summary>
      <ul>{excluded.map((item,i)=><li key={i}><code>{item.path}</code><span>{exclusionLabels[item.reason]||item.reason}</span></li>)}</ul>
    </details>}
    <p className="muted text-xs">No excluded file content is displayed. Pattern-based screening cannot guarantee that all secrets are detected.</p>
  </section>
}

type EvidenceProps={result:SearchResult;selectedKeys:Set<string>;onSelect:(keys:Set<string>)=>void;onOpen:(s:Source)=>void;compact?:boolean};
export function EvidenceList({result,selectedKeys,onSelect,onOpen,compact=false}:EvidenceProps){
  const keys=result.sources.flatMap(s=>s.key?[s.key]:[]);
  const selectedCount=keys.filter(k=>selectedKeys.has(k)).length;
  function toggle(key:string){const next=new Set(selectedKeys);if(next.has(key))next.delete(key);else next.add(key);onSelect(next)}
  if(!result.sources.length)return <div className="empty-evidence"><Search size={22}/><strong>No matching evidence</strong><p>{result.warning||'Try a symbol name, file path or a more specific query.'}</p></div>;
  return <section className={'evidence-list '+(compact?'compact-evidence':'')}>
    <div className="evidence-heading"><span className="retrieval-pill"><Search size={13}/>{describeStrategy(result.strategy)}</span><span>{result.sources.length} ranges · {selectedCount} selected</span></div>
    {result.warning&&<div className="notice" role="status"><AlertTriangle size={15}/><span>{result.warning}</span></div>}
    <div className="evidence-toolbar"><strong>Inspect the source before sharing context</strong>{keys.length>0&&<div><button type="button" onClick={()=>onSelect(new Set(keys))}>Select all</button><button type="button" onClick={()=>onSelect(new Set())}>Clear</button></div>}</div>
    <div className="evidence-rows">
      {result.sources.map((s,i)=><article className={'evidence-card '+(s.key&&selectedKeys.has(s.key)?'evidence-selected':'')} key={s.key||i}>
        <div className="evidence-title">{s.key&&<input type="checkbox" checked={selectedKeys.has(s.key)} onChange={()=>toggle(s.key!)} aria-label={'Include '+s.path+':'+s.start+'–'+s.end} title="Include in model context"/>}
          <button type="button" className="evidence-path" onClick={()=>onOpen(s)} title="Open indexed source"><FileCode2 size={16}/><span>{s.path}<small>Lines {s.start}–{s.end}</small></span></button>
          {s.key&&selectedKeys.has(s.key)&&<Check className="selected-icon" size={15}/>}
        </div>
        {s.excerpt&&<pre>{s.excerpt}</pre>}
      </article>)}
    </div>
  </section>
}
