import React,{useEffect,useRef,useState} from 'react';
import {AlertTriangle,ArrowLeft,Check,ClipboardCheck,Download,FileCode2,LoaderCircle,Search,ShieldCheck,TestTube2} from 'lucide-react';
import {api,ApiError,type IndexedFile,type Project} from './api';
import {CopyButton} from './Workspace';
import LocalTestEvidence,{localTestPassport,type LocalTestReport} from './LocalTestEvidence';
import {useLanguage} from './i18n';
import {approvedLocations,defaultSelections,MAX_TRACE_CHARS,parseTrace,SAMPLE_TRACE,type ParsedTrace,type FrameChoice,type TraceLocation} from './crashTrace';
import './crash-lens.css';

type Selection={kind:'demo'|'snapshot'|'working';demo_stage:'broken'|'repaired';current_id:number|null;baseline_id:number|null};
type Snap={label:string;files:number;excluded_count:number;fingerprint:string;revision?:string|null;commit?:string|null};
type Prepared={prepared_key:string;current:Snap;baseline:Snap|null;files:IndexedFile[]};
type Line={line:number;text:string};
type Ref={path:string;line:number;name:string};
type Chain={path:string;line:number;kind:string;confidence:string;from:Ref;to:Ref};
type Finding={id:number;kind:'call-binding'|'changed-declaration'|'changed-line'|'affected-declaration';path:string;line:number;declaration?:Ref;baseline_declaration?:Ref;before_excerpt?:Line[];after_excerpt?:Line[];header_changed?:boolean;confidence?:string;chain?:Chain[]};
type FrameResult=Omit<TraceLocation,'frame_no'>&{id:number;excerpt:Line[];finding_ids:number[]};
type Test=Ref&{status:string;confidence:string;file_level:boolean;chain:Chain[]};
type Report={version:string;kind:Selection['kind'];demo_stage:Selection['demo_stage']|null;current:Snap;baseline:Snap|null;snapshot_attested:boolean;contract_assessed:boolean;proven_cause:false;tests_executed:false;summary:{mapped_frames:number;unresolved_frames:number;contract_candidates:number;related_findings:number;test_candidates:number;limited:boolean;unknown_changed_files:number|null};frames:FrameResult[];findings:Finding[];tests:Test[];warnings:string[];passport:string};
const demoSelection=(stage:'broken'|'repaired'='broken'):Selection=>({kind:'demo',demo_stage:stage,current_id:null,baseline_id:null});
const short=(f:string)=>f.slice(0,12);
function saveReport(text:string){const url=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='repolens-crash-lens.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),500)}
function matchingLocations(r:Report){return r.frames.map(f=>f.path+':'+f.line).sort().join('\n')}
function comparable(old:Report|null,next:Report){
 return !!old&&old.contract_assessed&&next.contract_assessed&&!!old.baseline&&!!next.baseline&&old.baseline.fingerprint===next.baseline.fingerprint&&
  old.current.fingerprint!==next.current.fingerprint&&matchingLocations(old)===matchingLocations(next)&&
  old.summary.unresolved_frames===next.summary.unresolved_frames&&!old.summary.limited&&!next.summary.limited;
}
function CodeLines({lines,line}:{lines:Line[];line?:number}){
 return <div className="cl-code" aria-label="Source lines">{lines.map(l=><div key={l.line} className={line===l.line?'cl-code-focus':''}><span>{l.line}</span><code>{l.text}</code></div>)}</div>
}
function SnapshotRef({snap,label}:{snap:Snap|null;label:string}){
 const {t}=useLanguage();return <div className="cl-snap"><small>{label}</small>{snap?<><strong>{snap.label}</strong><code>{short(snap.fingerprint)}</code></>:<strong className="muted">{t('Not selected')}</strong>}</div>
}
function FramePreview({frame,chosen,onChoice,disabled}:{frame:FrameChoice;chosen:string;onChoice:(path:string)=>void;disabled:boolean}){
 const {t}=useLanguage();
 return <div className={'cl-frame-preview '+(chosen?'cl-frame-selected':'')}>
  <div className="cl-frame-title"><span>#{frame.id} · {frame.language==='python'?'Python':'Node/V8'}{frame.line?':'+frame.line:''}</span><span className={'cl-badge '+(chosen?'cl-good':'cl-dim')}>{t(frame.status==='mapped'?frame.match!:frame.status)}</span></div>
  {frame.options.length>0?<label><span className="sr-only">{t('Select indexed source for frame')} {frame.id}</span><select aria-label={t('Select indexed source for frame')+' '+frame.id} value={chosen} disabled={disabled} onChange={e=>onChoice(e.target.value)}>
    <option value="">{t('Do not link this frame')}</option>{frame.options.map(f=><option key={f.path} value={f.path}>{f.path}:{frame.line}</option>)}
  </select></label>:<p className="muted">{t(frame.status==='ambiguous'?'Too many matching paths; use a more specific trace.':frame.status==='out-of-range'?'Reported line is outside the current indexed file.':'No safe location selected from this frame.')}</p>}
  {frame.status==='choose'&&<small className="muted">{frame.match==='case-insensitive-candidate'?t('Windows-style case match: choose the actual indexed path.'):t('Choose the matching path yourself; no automatic basename guess.')}</small>}
 </div>
}
function FindingCard({finding}:{finding:Finding}){
 const {t}=useLanguage();
 const headings:Record<Finding['kind'],string>={'call-binding':'Matching call-binding candidate','changed-declaration':'Changed declaration at this location','changed-line':'Changed source line at this location','affected-declaration':'Location in an affected declaration'};
 return <section className="cl-finding"><div className="cl-finding-head"><span className={'cl-badge '+(finding.kind==='call-binding'?'cl-warn':'cl-dim')}>{t('Static candidate')}</span><code>{finding.path}:{finding.line}</code></div>
 <h3>{t(headings[finding.kind])}</h3>
 {finding.kind==='call-binding'?<><p>{t('The captured call shape matched the prior function but not the new declaration. Verify this against the real failing run.')}</p><div className="cl-diff-grid"><div><small>{t('Before declaration')}</small><code>{finding.baseline_declaration?.path}:{finding.baseline_declaration?.line}</code><CodeLines lines={finding.before_excerpt||[]}/></div><div><small>{t('After declaration')}</small><code>{finding.declaration?.path}:{finding.declaration?.line}</code><CodeLines lines={finding.after_excerpt||[]}/></div></div></>:<p>{t('This is a static relationship to a change, not a confirmed cause.')}</p>}
 {finding.declaration&&finding.kind!=='call-binding'&&<p><code>{finding.declaration.path}:{finding.declaration.line} · {finding.declaration.name}</code>{finding.header_changed?' · '+t('Declaration header changed'):''}</p>}
 {finding.chain?.length?<details><summary>{t('Static relationship path')}</summary>{finding.chain.map((e,i)=><div key={i} className="cl-chain"><code>{e.path}:{e.line}</code><span>{e.from.name} → {e.to.name} · {t(e.kind)} · {t(e.confidence)}</span></div>)}</details>:null}
 </section>
}
function CrashResult({r,previous,onRetry,onNew}:{r:Report;previous:Report|null;onRetry:()=>void;onNew:()=>void}){
 const {t}=useLanguage();const [active,setActive]=useState(r.frames.find(f=>f.finding_ids.some(id=>r.findings.some(x=>x.id===id&&x.kind==='call-binding')))?.id||r.frames[0]?.id||0);
 const [testReport,setTestReport]=useState<LocalTestReport|null>(null);
 const [exportOpen,setExportOpen]=useState(false);
 const detail=useRef<HTMLElement>(null);
 const frame=r.frames.find(f=>f.id===active);
 const delta=comparable(previous,r);
 const difference=delta?r.summary.contract_candidates-previous!.summary.contract_candidates:null;
 const priorText=delta?'\n## Recomparison (same baseline and selected locations)\n\n- Prior snapshot: '+previous!.current.fingerprint+'\n- New snapshot: '+r.current.fingerprint+'\n- Related supported call-binding candidates: '+previous!.summary.contract_candidates+' → '+r.summary.contract_candidates+'\n- This comparison does not establish a successful runtime fix. The trace may be stale.\n':'';
 const reportText=r.passport+priorText+localTestPassport(testReport,r.current.fingerprint);
 const heading=r.frames.length===0?'No source locations selected':delta&&difference!==null&&difference<0?'Fewer related call-binding candidates':!r.baseline?'Trace linked to indexed source':!r.contract_assessed?(r.summary.related_findings?'Related source change evidence':'No related source change reported'):r.summary.contract_candidates?'Related static mismatch candidate':'No related supported call-binding candidate reported';
 return <div className="cl-result">
  <div className="cl-title"><div><div className="cl-eyebrow">{t(delta?'RECOMPARISON':'TRACE CORRELATION')}</div><h2>{t(heading)}</h2><p>{t('A matching frame and static evidence do not establish the root cause or runtime success.')}</p></div><button className="secondary compact" type="button" onClick={onNew}><ArrowLeft size={16}/>{t('New analysis')}</button></div>
  <div className="cl-snapshot-row cl-card"><SnapshotRef snap={r.current} label={t('Current snapshot')}/><SnapshotRef snap={r.baseline} label={t('Baseline snapshot')}/><div className="cl-snap"><small>{t('Trace provenance')}</small><strong className="cl-warn-text">{t(r.snapshot_attested?'User-attested, not verified':'Not verified')}</strong></div></div>
  {previous&&<div className="cl-notice" role="status">{delta?<><strong>{t('Related call-binding candidates:')} <span data-testid="crash-delta">{previous.summary.contract_candidates} → {r.summary.contract_candidates}</span></strong><p>{t('Same baseline and locations in two different snapshots. The original trace may be stale; repeat the runtime scenario independently.')}</p></>:<p>{t('Baseline, location selection, or completeness differs; do not compare counts directly.')}</p>}</div>}
  {r.demo_stage==='repaired'&&<div className="cl-notice"><AlertTriangle size={18}/><span>{t('The demo trace was captured before the repair. RepoLens has not repeated the failing run.')}</span></div>}
  <div className="cl-stats">
   <div className="cl-card"><strong data-testid="crash-mapped">{r.summary.mapped_frames}</strong><span>{t('Selected source frames')}</span><small>{r.summary.unresolved_frames} {t('unresolved or omitted')}</small></div>
   <div className="cl-card"><strong className={r.summary.contract_candidates?'cl-warn-text':''} data-testid="crash-contracts">{r.contract_assessed?r.summary.contract_candidates:'—'}</strong><span>{t('Related Python call-binding candidates')}</span><small>{t(r.contract_assessed?'Static comparison only':r.baseline?'Python call binding not assessed':'No baseline selected')}</small></div>
   <div className="cl-card"><strong data-testid="crash-tests">{r.baseline&&r.summary.mapped_frames?r.summary.test_candidates:'—'}</strong><span>{t('Related test candidates')}</span><small>{t(r.baseline&&r.summary.mapped_frames?'Tests not run':'Not assessed')}</small></div>
  </div>
  {r.summary.limited&&<div role="status" className="cl-notice"><AlertTriangle size={18}/>{t('Analysis or input is limited. Missing findings do not mean safety.')}</div>}
  <div className="cl-evidence-grid">
   <aside className="cl-card cl-stack" aria-label={t('Stack to source')}><h3>{t('Stack to source')}</h3>
    {r.frames.map(f=><button type="button" key={f.id} className={'cl-frame-button '+(active===f.id?'active':'')} onClick={()=>{setActive(f.id);if(window.innerWidth<900)detail.current?.scrollIntoView({block:'start',behavior:'smooth'})}}>
      <small>#{f.id} · {t(f.match)}</small><code>{f.path}:{f.line}</code><span>{f.finding_ids.length} {t('related findings')}</span>
    </button>)}
    {r.summary.unresolved_frames>0&&<div className="cl-unresolved"><small>{t('Unresolved or omitted')}</small><strong>{r.summary.unresolved_frames}</strong><p>{t('No raw path or message is included for these frames.')}</p></div>}
    <p className="muted">{t('A path match does not establish that the selected snapshot generated this trace.')}</p>
   </aside>
   <section ref={detail} className="cl-card cl-detail" aria-label={t('Source evidence')}>
    {frame?<><div className="cl-detail-top"><div><span className="cl-badge cl-dim">{t(frame.match)}</span><h3>{t('Captured source location')}</h3><code>{frame.path}:{frame.line}</code></div><CopyButton text={frame.path+':'+frame.line} label={t('Copy reference')}/></div><CodeLines lines={frame.excerpt} line={frame.line}/>
    {frame.finding_ids.length?r.findings.filter(f=>frame.finding_ids.includes(f.id)).map(f=>f.kind==='call-binding'?<FindingCard finding={f} key={f.id}/>:<details className="cl-secondary-finding" key={f.id}><summary><span>{t('Additional static relationship')}</span><code>{f.path}:{f.line}</code></summary><FindingCard finding={f}/></details>):<p className="muted">{t(r.baseline?'No related static finding reported for this location. This is not a safety verdict.':'Select a baseline to assess recent changes.')}</p>}</>:<p>{t('No source location could be safely linked. Try a more specific trace and check the selected snapshot.')}</p>}
   </section>
  </div>
  <section className="cl-card"><div className="cl-section-head"><div><h3>{t('Related test candidates')}</h3><p>{t('Only candidate tests connected to selected trace locations in the after graph. No tests were executed.')}</p></div><TestTube2 size={21}/></div>
    {r.tests.length?r.tests.map((test,i)=><details className="cl-test" key={test.path+':'+test.line+':'+i}><summary><code>{test.path}:{test.line} · {test.name}</code><span className="cl-badge cl-dim">{t('not run')}</span></summary><p>{t('Candidate test path')}</p>{test.chain.map((e,j)=><div className="cl-chain" key={j}><code>{e.path}:{e.line}</code><span>{e.from.name} → {e.to.name} · {t(e.kind)} · {t(e.confidence)}</span></div>)}</details>):<p className="muted">{t('No related test candidate reported; this is not a coverage finding.')}</p>}
  </section>
  <LocalTestEvidence value={testReport} setValue={setTestReport} fingerprint={r.current.fingerprint}/>
  <details className="cl-card cl-limits"><summary>{t('Analysis limits and warnings')}</summary>{r.warnings.map((w,i)=><p key={i}>{t(w)}</p>)}</details>
  <section className="cl-card cl-report"><div className="cl-report-actions"><button className="primary" onClick={()=>setExportOpen(!exportOpen)}><Download size={17}/>{t('Review export')}</button><button className="secondary" onClick={onRetry}>{t(r.kind==='demo'&&r.demo_stage==='broken'?'Compare demo repair':'Prepare after fix')}</button><span className="muted">{t('Metadata only · no raw trace or source excerpts')}</span></div>
   {exportOpen&&<div className="cl-export"><label>{t('Review the report before sharing.')}<textarea readOnly value={reportText} rows={10} aria-label={t('Crash Lens export preview')}/></label><div className="cl-report-actions"><button className="primary" onClick={()=>saveReport(reportText)}><Download size={16}/>{t('Download report')}</button><CopyButton label={t('Copy report')} text={reportText}/></div></div>}
  </section>
 </div>
}
export default function CrashLens({projects,selected,onBack}:{projects:Project[];selected:number|null;onBack:()=>void}){
 const {t}=useLanguage();const ready=projects.filter(p=>!p.needs_reindex);
 const project=ready.find(p=>p.id===selected);
 const [selection,setSelection]=useState<Selection>(()=>project?{kind:project.kind==='local'?'working':'snapshot',demo_stage:'broken',current_id:project.id,baseline_id:null}:demoSelection());
 const [raw,setRaw]=useState(''),[prepared,setPrepared]=useState<Prepared|null>(null),[parsed,setParsed]=useState<ParsedTrace|null>(null);
 const [choices,setChoices]=useState<Record<number,string>>({});
 const [attested,setAttested]=useState(false);
 const [report,setReport]=useState<Report|null>(null),[previous,setPrevious]=useState<Report|null>(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const abort=useRef<AbortController|null>(null);
 const workspace=useRef<HTMLDivElement>(null);
 useEffect(()=>()=>abort.current?.abort(),[]);
 function clearReview(){setPrepared(null);setParsed(null);setChoices({});setAttested(false);setError('')}
 function setMode(kind:Selection['kind']){
   clearReview();setReport(null);
   if(kind==='demo')setSelection(demoSelection());
   else setSelection({kind,demo_stage:'broken',current_id:(kind==='working'?ready.find(p=>p.id===selected&&p.kind==='local')||ready.find(p=>p.kind==='local'):project||ready[0])?.id||null,baseline_id:null});
 }
 function setTrace(text:string){
   if(text.length>MAX_TRACE_CHARS){setError('Trace exceeds 64,000 characters. Shorten it before analysis.');return}
   setRaw(text);clearReview();setPrevious(null);setReport(null);
 }
 function errorMessage(e:unknown){return e instanceof ApiError&&e.status===409?'Crash Lens snapshot changed. Prepare again.':e instanceof ApiError&&e.status===429?'A local comparison is already running.':e instanceof ApiError&&e.status===413?'Crash Lens request is too large.':'Crash Lens could not finish. Check the snapshot selection and try again.'}
 async function withOperation(fn:(signal:AbortSignal)=>Promise<void>){
   if(abort.current)return;const controller=new AbortController();abort.current=controller;setBusy(true);setError('');
   try{await fn(controller.signal)}catch(e){if(!controller.signal.aborted){setError(errorMessage(e));if(e instanceof ApiError&&e.status===409){setPrepared(null);setParsed(null);setChoices({});setAttested(false)}}}
   finally{if(abort.current===controller){abort.current=null;if(!controller.signal.aborted)setBusy(false)}}
 }
 async function collect(s:Selection,trace:string,signal:AbortSignal){
   const p=await api<Prepared>('/crash-lens/prepare','POST',s,signal);const frames=parseTrace(trace,p.files);const defaults=defaultSelections(frames);
   if(signal.aborted)return null;
   setPrepared(p);setParsed(frames);setChoices(defaults);setAttested(false);
   return {p,frames,defaults};
 }
 async function resolve(){await withOperation(async signal=>{setReport(null);await collect(selection,raw,signal)})}
 async function analyze(){
   if(!prepared||!parsed)return;
   await withOperation(async signal=>{
     const selectedFrames=approvedLocations(parsed,choices);
     const r=await api<Report>('/crash-lens/analyze','POST',{selection,prepared_key:prepared.prepared_key,...selectedFrames,snapshot_attested:attested},signal);
     if(!signal.aborted){setReport(r);workspace.current?.scrollTo({top:0});}
   });
 }
 async function demo(stage:'broken'|'repaired'){
   const s=demoSelection(stage);const old=stage==='repaired'?report:null;
   clearReview();setReport(null);setPrevious(old);setSelection(s);setRaw(SAMPLE_TRACE);
   await withOperation(async signal=>{
     const p=await collect(s,SAMPLE_TRACE,signal);if(!p)return;
     // This is the shipped synthetic log, never a user-provided raw trace. The
     // demo's known unique fixture location is selected explicitly.
     const selectedFrames={...p.defaults};
     for(const f of p.frames.frames)if(f.options.length===1&&f.options[0].path==='service.py')selectedFrames[f.id]='service.py';
     const r=await api<Report>('/crash-lens/analyze','POST',{selection:s,prepared_key:p.p.prepared_key,...approvedLocations(p.frames,selectedFrames),snapshot_attested:false},signal);
     if(!signal.aborted){setReport(r);workspace.current?.scrollTo({top:0});}
   });
 }
 function retry(){
   if(report?.kind==='demo'&&report.demo_stage==='broken'){
     if(raw===SAMPLE_TRACE){void demo('repaired');return}
     setSelection(demoSelection('repaired'));
   }
   setPrevious(report);setReport(null);clearReview();workspace.current?.scrollTo({top:0});
 }
 function newAnalysis(){setPrevious(null);setRaw('');setReport(null);clearReview();workspace.current?.scrollTo({top:0})}
 const eligible=selection.kind==='working'?ready.filter(p=>p.kind==='local'):ready;
 const canPrepare=selection.kind==='demo'||eligible.some(x=>x.id===selection.current_id);
 const selectedCount=parsed?approvedLocations(parsed,choices).locations.length:0;
 return <div ref={workspace} className="cl-workspace">
  <div className="cl-header"><button type="button" className="secondary compact" onClick={onBack}><ArrowLeft size={16}/>{t('Back to workspace')}</button><span className="cl-badge cl-good"><ShieldCheck size={13}/>{t('Local only · no model required')}</span></div>
  {error&&<div role="alert" className="cl-notice cl-error"><AlertTriangle size={18}/>{t(error)}</div>}
  {busy&&<div className="cl-notice" role="status"><LoaderCircle className="spin" size={18}/>{t('Preparing screened source and static evidence…')}</div>}
  {report?<CrashResult key={report.current.fingerprint+':'+report.summary.mapped_frames} r={report} previous={previous} onRetry={retry} onNew={newAnalysis}/>:<>
  <div className="cl-title"><div><div className="cl-eyebrow">01 / 03 · {t('TRACE INPUT')}</div><h2>{t('From error to source evidence')}</h2><p>{t('Paste a Python traceback or a Node/V8 stack. Link recognized locations to the selected source snapshot and recent changes.')}</p></div><button type="button" className="secondary" disabled={busy} onClick={()=>demo('broken')}>{t('Analyze crash demo')}</button></div>
  {previous&&<div className="cl-notice"><span>{t('Preparing a new comparison with the same trace. Recheck candidate locations because source lines may have moved.')}</span></div>}
  <section className="cl-card cl-config"><div className="cl-mode-switch" aria-label={t('Crash Lens source mode')}>
   {([['demo','Bundled demo'],['snapshot','Indexed snapshot'],['working','Working folder']] as const).map(([id,label])=><button type="button" key={id} disabled={busy} className={selection.kind===id?'active':''} onClick={()=>setMode(id)}>{t(label)}</button>)}
  </div>
  <div className="cl-config-grid">
   {selection.kind==='demo'?<div><small>{t('Current snapshot')}</small><strong>{t(selection.demo_stage==='repaired'?'TaskFlow repaired':'TaskFlow broken')}</strong></div>:<label>{t(selection.kind==='working'?'Indexed local project (baseline)':'Current indexed snapshot')}<select aria-label={t('Current indexed snapshot')} value={selection.current_id??''} disabled={busy} onChange={e=>{clearReview();const n=Number(e.target.value)||null;setSelection(s=>({...s,current_id:n,baseline_id:s.baseline_id===n?null:s.baseline_id}))}}><option value="">{t('Select project')}</option>{eligible.map(p=><option key={p.id} value={p.id}>{p.name} · {p.file_count} {t('files')}</option>)}</select></label>}
   {selection.kind==='snapshot'?<label>{t('Optional baseline snapshot')}<select aria-label={t('Optional baseline snapshot')} value={selection.baseline_id??''} disabled={busy} onChange={e=>{clearReview();setSelection(s=>({...s,baseline_id:Number(e.target.value)||null}))}}><option value="">{t('No baseline')}</option>{ready.filter(p=>p.id!==selection.current_id).map(p=><option key={p.id} value={p.id}>{p.name} · {p.file_count} {t('files')}</option>)}</select></label>:<div><small>{t('Baseline snapshot')}</small><strong>{selection.kind==='demo'?'TaskFlow before':t('Saved indexed revision')}</strong></div>}
   <div><small>{t('Trace provenance')}</small><strong className="cl-warn-text">{t('Not verified')}</strong></div>
  </div>
  {selection.kind==='working'&&<p className="muted">{t('Compare the screened current working folder to its saved index without changing either.')}</p>}
  {selection.kind==='snapshot'&&!selection.baseline_id&&<p className="muted">{t('Without a baseline, only source locations are available; recent change correlation is not assessed.')}</p>}
  </section>
  <div className="cl-input-grid">
   <section className="cl-card cl-input"><h3>{t('Stack trace')}</h3><label className="cl-eyebrow" htmlFor="cl-log">{t('PYTHON / NODE.JS')}</label><textarea id="cl-log" rows={8} spellCheck={false} autoComplete="off" disabled={busy} placeholder={t('Paste the stack trace here…')} value={raw} onChange={e=>setTrace(e.target.value)} onPaste={e=>{if(raw.length-(e.currentTarget.selectionEnd-e.currentTarget.selectionStart)+e.clipboardData.getData('text').length>MAX_TRACE_CHARS){e.preventDefault();setError('Trace exceeds 64,000 characters. Shorten it before analysis.')}}}/>
    <div className="cl-report-actions"><button type="button" className="primary" disabled={busy||!canPrepare||!raw.trim()} onClick={resolve}><Search size={16}/>{t('Resolve trace locations')}</button><button type="button" className="secondary" disabled={busy} onClick={()=>{setMode('demo');setTrace(SAMPLE_TRACE)}}>{t('Load demo trace')}</button>{raw&&<button type="button" className="secondary compact" disabled={busy} onClick={()=>setTrace('')}>{t('Clear trace')}</button>}</div>
    <p className="muted">{raw.length.toLocaleString()} / 64,000 · {t('Raw trace stays in this browser session and is discarded when leaving Crash Lens.')}</p>
   </section>
   <section className="cl-card cl-privacy"><h3>{t('Privacy first')}</h3><div className="cl-private-box"><ShieldCheck size={20}/><div><strong>{t('Local parsing only')}</strong><p>{t('No raw log is sent to the server or model.')}</p></div></div>
    <div><Check size={15}/><span>{t('Only selected indexed relative paths and line numbers sent locally.')}</span></div><div><Check size={15}/><span>{t('Absolute log paths and free-form error messages are discarded by the parser.')}</span></div><div><Check size={15}/><span>{t('Ambiguous paths require your choice.')}</span></div><div><AlertTriangle size={15}/><span>{t('No repository code, tests, or commands are executed.')}</span></div>
    <p className="muted">{t('Logs may contain secrets. The parser does not interpret exception messages; unsupported frames and moved lines may remain unknown.')}</p>
   </section>
  </div>
  {prepared&&parsed&&<section className="cl-card cl-preview">
    <div className="cl-section-head"><div><h3>{t('Review selected trace locations')}</h3><p>{t('Only the locations below will be sent to the local analysis API. Review correctness before proceeding.')}</p></div><ClipboardCheck size={21}/></div>
    <div className="cl-snapshot-row"><SnapshotRef snap={prepared.current} label={t('Current snapshot')}/><SnapshotRef snap={prepared.baseline} label={t('Baseline snapshot')}/></div>
    {parsed.truncated&&<div className="cl-notice"><AlertTriangle size={17}/>{t('Input truncated: at most 50 frames; long lines are ignored.')}</div>}
    {!parsed.frames.length&&<p className="muted">{t('No supported trace frames found. Try a standard Python traceback or Node/V8 stack.')}</p>}
    {parsed.frames.map(f=><FramePreview key={f.id} frame={f} chosen={choices[f.id]||''} disabled={busy} onChoice={path=>setChoices(c=>({...c,[f.id]:path}))}/>)}
    <label className="cl-attest"><input type="checkbox" checked={attested} disabled={busy} onChange={e=>setAttested(e.target.checked)}/>{t('I state this trace came from the selected snapshot (not independently verified).')}</label>
    <div className="cl-report-actions"><button type="button" className="primary" disabled={busy||!parsed.frames.length} onClick={analyze}>{t('Analyze selected frames')} ({selectedCount})</button><small>{t('Unresolved frames:')} {parsed.frames.length-selectedCount}</small></div>
  </section>}
  <section className="cl-card cl-next"><strong>{t('What comes next')}</strong><p>{t('Trace location → Change Guard evidence → related test candidates → metadata-only report.')}</p></section>
  </>}
 </div>
}
