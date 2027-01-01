import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {ScanLine,FolderOpen,Github,Plus,Sun,Moon,Settings2,Terminal,ChevronRight,RefreshCw,ShieldCheck,FileCode2,MessageSquare,Network,ScanSearch,FileText,ArrowUp,LoaderCircle,Trash2,X,Download,Check,Search,Menu,AlertTriangle,Layers,Square} from 'lucide-react';
import {api,ApiError,chatStream,defaults,describeStrategy,getConfig,idleStatus,statusUrl,type ChatEvent,type CitationStatus,type Config,type EmbeddingStatus,type FullFile,type HistoryEntry,type IndexedFile,type Mode,type Preview,type PrivacyReport,type Project,type ProjectKind,type SearchResult,type Source,type Strategy} from './api';
import {EvidenceList,PrivacyDetails} from './Evidence';
import './style.css';

type Finding={path:string;line:number;severity:string;message:string};
type Report=PrivacyReport&{files:number;lines:number;languages:Record<string,number>;folders:Record<string,number>;findings:Finding[];findings_total:number};
type Message={id:string;role:'user'|'assistant';text:string;sources?:Source[];mode?:Mode;strategy?:Strategy;warning?:string;invalidCitations?:number[];citationStatus?:CitationStatus;status?:'streaming'|'done'|'stopped'|'failed'};
type SearchSnapshot={query:string;mode:Mode;result:SearchResult};
type ContextPreview=SearchSnapshot&{selectedKeys:Set<string>};
const MODES=[
  {id:'chat',name:'Ask code',icon:MessageSquare,desc:'Find answers in your source',prompt:''},
  {id:'architecture',name:'Architecture',icon:Network,desc:'Understand modules and data flow',prompt:'Explain this repository’s architecture and data flow.'},
  {id:'review',name:'Code review',icon:ScanSearch,desc:'Surface potential bugs and risks',prompt:'Review this repository for potential bugs and risks.'},
  {id:'documentation',name:'Documentation',icon:FileText,desc:'Generate a Markdown guide',prompt:'Generate a clear Markdown guide to this repository.'}
] as const;
const msgId=()=>Date.now().toString(36)+Math.random().toString(36).slice(2);
const allKeys=(result:SearchResult)=>new Set(result.sources.flatMap(s=>s.key?[s.key]:[]));
const errorText=(e:unknown)=>e instanceof Error?e.message:String(e);
function endpointFor(provider:Config['provider']){return provider==='ollama'?'http://127.0.0.1:11434':'http://127.0.0.1:1234/v1'}
function download(text:string){const url=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='repolens-documentation.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function StrategyPill({strategy}:{strategy?:Strategy}){return <span className="retrieval-pill"><Search size={12}/>{describeStrategy(strategy)}</span>}

function App(){
 const [theme,setTheme]=useState(localStorage.getItem('repolens-theme')||'dark');
 const [projects,setProjects]=useState<Project[]>([]);
 const [selected,setSelected]=useState<number|null>(null);
 const [files,setFiles]=useState<IndexedFile[]>([]);
 const [report,setReport]=useState<Report|null>(null);
 const [config,setConfig]=useState<Config>(()=>getConfig('repolens-config'));
 const [embeddingConfig,setEmbeddingConfig]=useState<Config>(()=>getConfig('repolens-embedding-config'));
 const [embeddingStatus,setEmbeddingStatus]=useState<EmbeddingStatus>(idleStatus);
 const [semanticOn,setSemanticOn]=useState(()=>localStorage.getItem('repolens-semantic-on')==='true');
 const [models,setModels]=useState<string[]>([]);
 const [embeddingModels,setEmbeddingModels]=useState<string[]>([]);
 const [modelStatus,setModelStatus]=useState('');
 const [embeddingModelStatus,setEmbeddingModelStatus]=useState('');
 const [settings,setSettings]=useState(false);
 const [settingsTab,setSettingsTab]=useState<'chat'|'embedding'>('chat');
 const [importOpen,setImportOpen]=useState(false);
 const [reindexTarget,setReindexTarget]=useState<Project|null>(null);
 const [kind,setKind]=useState<'local'|'github'>('local');
 const [source,setSource]=useState('');
 const [preview,setPreview]=useState<Preview|null>(null);
 const [busy,setBusy]=useState('');
 const [error,setError]=useState('');
 const [mode,setMode]=useState<Mode>('chat');
 const [question,setQuestion]=useState('');
 const [searchQuery,setSearchQuery]=useState('');
 const [searchResult,setSearchResult]=useState<SearchSnapshot|null>(null);
 const [searchKeys,setSearchKeys]=useState<Set<string>>(new Set());
 const [context,setContext]=useState<ContextPreview|null>(null);
 const [messagesByProject,setMessagesByProject]=useState<Record<number,Message[]>>({});
 const [file,setFile]=useState<FullFile|null>(null);
 const [range,setRange]=useState<[number,number]>([1,1]);
 const [filter,setFilter]=useState('');
 const [sidebar,setSidebar]=useState(false);
 const [tab,setTab]=useState<'chat'|'search'|'overview'>('chat');
 const [confirmDelete,setConfirmDelete]=useState(false);
 const end=useRef<HTMLDivElement>(null);
 const lineRef=useRef<HTMLDivElement>(null);
 const chatAbort=useRef<AbortController|null>(null);
 const embeddingAction=useRef(0);
 const sourceRequest=useRef(0);
 const activeProject=useRef(selected);
 activeProject.current=selected;
 const project=projects.find(p=>p.id===selected);
 const messages=selected===null?[]:(messagesByProject[selected]||[]);
 const embedBuilding=embeddingStatus.state==='building';
 const semanticReady=embeddingStatus.state==='ready'&&!!embeddingConfig.model.trim()&&(!embeddingStatus.model||embeddingStatus.model===embeddingConfig.model);
 const effectiveEmbedding=semanticOn&&semanticReady?embeddingConfig:undefined;

 useEffect(()=>{document.documentElement.dataset.theme=theme;localStorage.setItem('repolens-theme',theme)},[theme]);
 useEffect(()=>{localStorage.setItem('repolens-config',JSON.stringify(config));setModelStatus('')},[config]);
 useEffect(()=>{localStorage.setItem('repolens-embedding-config',JSON.stringify(embeddingConfig));setEmbeddingModelStatus('');setContext(null);setSearchResult(null)},[embeddingConfig]);
 useEffect(()=>{localStorage.setItem('repolens-semantic-on',String(semanticOn));setContext(null);setSearchResult(null)},[semanticOn]);
 useEffect(()=>{api<Project[]>('/projects').then(p=>{setProjects(p);if(p.length)setSelected(p[0].id)}).catch(e=>setError(errorText(e)))},[]);
 useEffect(()=>{
   let active=true;
   sourceRequest.current++;setFile(null);setReport(null);setFiles([]);setFilter('');setContext(null);setSearchResult(null);setSearchQuery('');setQuestion('');setSearchKeys(new Set());
   if(selected!==null&&!project?.needs_reindex){
     Promise.all([api<IndexedFile[]>('/projects/'+selected+'/files'),api<Report>('/projects/'+selected+'/report')])
       .then(([f,r])=>{if(active){setFiles(f);setReport(r)}})
       .catch(e=>{if(active)setError(errorText(e))});
   }
   return()=>{active=false};
 },[selected,project?.needs_reindex]);
 useEffect(()=>{
   setEmbeddingStatus(idleStatus);
   if(selected===null||project?.needs_reindex)return;
   let active=true,requestInProgress=false;
   const check=async()=>{
     if(requestInProgress)return;
     requestInProgress=true;
     const action=embeddingAction.current;
     try{
       const state=await api<EmbeddingStatus>(statusUrl(selected,embeddingConfig));
       if(active&&action===embeddingAction.current)setEmbeddingStatus(state);
     }catch(e){if(active&&action===embeddingAction.current&&(!(e instanceof ApiError)||e.status!==404))setEmbeddingStatus({state:'error',done:0,total:0,error:errorText(e)})}
     finally{requestInProgress=false}
   };
   check();
   const timer=setInterval(check,1200);
   return()=>{active=false;clearInterval(timer)};
 },[selected,project?.needs_reindex,embeddingConfig]);
 useEffect(()=>{setContext(null);setSearchResult(null)},[semanticReady]);
 useEffect(()=>{end.current?.scrollIntoView({block:'end'})},[messages,busy]);
 useEffect(()=>{lineRef.current?.scrollIntoView({block:'center'})},[file,range]);
 useEffect(()=>()=>{chatAbort.current?.abort()},[]);
 useEffect(()=>{
   function escape(e:KeyboardEvent){
     if(e.key==='Escape'&&!busy){
       if(confirmDelete)setConfirmDelete(false);
       else if(settings)setSettings(false);
       else if(importOpen){setImportOpen(false);setPreview(null)}
       else if(file)setFile(null);
     }
   }
   window.addEventListener('keydown',escape);return()=>window.removeEventListener('keydown',escape);
 },[busy,confirmDelete,settings,importOpen,file]);

 function updateMessages(pid:number,fn:(old:Message[])=>Message[]){setMessagesByProject(old=>({...old,[pid]:fn(old[pid]||[])}))}
 function updateAssistant(pid:number,id:string,fn:(m:Message)=>Message){updateMessages(pid,old=>old.map(m=>m.id===id?fn(m):m))}
 async function run(label:string,fn:()=>Promise<void>){setBusy(label);setError('');try{await fn()}catch(e){setError(errorText(e))}finally{setBusy('')}}
 function openImport(){setError('');setPreview(null);setReindexTarget(null);setKind('local');setSource('');setImportOpen(true)}
 function closeImport(){setImportOpen(false);setReindexTarget(null);setPreview(null);setError('')}
 function openSettings(section:'chat'|'embedding'='chat'){setSettingsTab(section);setSettings(true);setError('')}
 function changeQuestion(value:string){setQuestion(value);setContext(null)}
 function chooseMode(next:Mode,prompt:string){setMode(next);changeQuestion(prompt)}
 async function scanPreview(type:ProjectKind,location:string){
   await run('Checking files…',async()=>{
     setPreview(null);
     const r=await api<Preview>('/projects/preview','POST',{kind:type,source:location});
     setPreview(r);
   });
 }
 function startRefresh(){
   if(!project||embedBuilding)return;
   setReindexTarget(project);setSource(project.source);setPreview(null);setImportOpen(true);
   void scanPreview(project.kind,project.source);
 }
 async function add(type:ProjectKind,location:string,key?:string){
   await run('Indexing repository…',async()=>{
     try{
       const p=await api<Project>('/projects','POST',{kind:type,source:location,...(key?{preview_key:key}:{})});
       setProjects(old=>[p,...old]);setSelected(p.id);setSource('');setSidebar(false);setTab('chat');closeImport();
     }catch(e){if(e instanceof ApiError&&e.status===409)setPreview(null);throw e}
   });
 }
 async function confirmRefresh(){
   if(!reindexTarget||!preview)return;
   const pid=reindexTarget.id;
   await run('Reindexing…',async()=>{
     try{
       const p=await api<Project>('/projects/'+pid+'/reindex','POST',{preview_key:preview.preview_key});
       const [f,r]=await Promise.all([api<IndexedFile[]>('/projects/'+pid+'/files'),api<Report>('/projects/'+pid+'/report')]);
       setProjects(old=>old.map(x=>x.id===p.id?p:x));setFiles(f);setReport(r);updateMessages(pid,()=>[]);
       sourceRequest.current++;setFile(null);setContext(null);setSearchResult(null);setEmbeddingStatus(idleStatus);setSemanticOn(false);closeImport();
     }catch(e){if(e instanceof ApiError&&e.status===409)setPreview(null);throw e}
   });
 }
 async function remove(){
   if(selected===null)return;
   const pid=selected;
   await run('Removing index…',async()=>{
     await api('/projects/'+pid,'DELETE');
     const left=projects.filter(p=>p.id!==pid);setProjects(left);setSelected(left[0]?.id??null);setConfirmDelete(false);
     setMessagesByProject(old=>{const next={...old};delete next[pid];return next});
   });
 }
 async function open(path:string,start=1,end=start){
   if(selected===null||project?.needs_reindex)return;
   const pid=selected,req=++sourceRequest.current;
   try{const f=await api<FullFile>('/projects/'+pid+'/file?path='+encodeURIComponent(path));if(activeProject.current!==pid||sourceRequest.current!==req)return;setFile(f);setRange([start,end])}
   catch(e){if(activeProject.current===pid&&sourceRequest.current===req)setError(errorText(e))}
 }
 async function discover(which:'chat'|'embedding'){
   await run('Checking local server…',async()=>{
     const r=await api<{models:string[]}>('/models','POST',which==='chat'?config:embeddingConfig);
     const msg=r.models.length?'Connected · '+r.models.length+' model(s)':'Connected · no models installed';
     if(which==='chat'){setModels(r.models);setModelStatus(msg)}else{setEmbeddingModels(r.models);setEmbeddingModelStatus(msg)}
   });
 }
 async function buildEmbeddings(){
   if(selected===null||project?.needs_reindex||!embeddingConfig.model.trim())return;
   await run('Starting semantic index…',async()=>{
     embeddingAction.current++;
     const r=await api<EmbeddingStatus>('/projects/'+selected+'/embeddings','POST',{...embeddingConfig,...(semanticReady?{rebuild:true}:{})});
     setEmbeddingStatus(r);setSemanticOn(true);setContext(null);setSearchResult(null);
   });
 }
 async function cancelEmbeddings(){
   if(selected===null)return;
   await run('Cancelling semantic index…',async()=>{
     embeddingAction.current++;
     const r=await api<EmbeddingStatus>('/projects/'+selected+'/embeddings','DELETE');
     setEmbeddingStatus(r||{...idleStatus,state:'cancelled'});setSemanticOn(false);
   });
 }
 async function getSources(q:string,nextMode:Mode='chat'){
   if(selected===null)throw new Error('Select a repository first.');
   return api<SearchResult>('/projects/'+selected+'/search','POST',{query:q,mode:nextMode,limit:8,...(effectiveEmbedding?{embedding:effectiveEmbedding}:{})});
 }
 async function previewContext(){
   const q=question.trim();if(!q||busy||selected===null)return;
   const capturedMode=mode;
   await run('Finding source evidence…',async()=>{
     const result=await getSources(q,capturedMode);
     setContext({query:q,mode:capturedMode,result,selectedKeys:allKeys(result)});
   });
 }
 async function findCode(){
   const q=searchQuery.trim();if(!q||busy||selected===null)return;
   await run('Searching indexed source…',async()=>{
     const result=await getSources(q,'chat');
     setSearchResult({query:q,mode:'chat',result});setSearchKeys(allKeys(result));
   });
 }
 function askFromSearch(){
   if(!searchResult)return;
   setMode('chat');setQuestion(searchResult.query);setContext({...searchResult,selectedKeys:new Set(searchKeys)});setTab('chat');
 }
 async function submit(){
   if(selected===null||!question.trim()||busy||project?.needs_reindex)return;
   if(!config.model.trim()){openSettings('chat');setError('Select a local chat model before sending. Source search and previews work without a chat model.');return}
   const pid=selected,q=question.trim(),selectedMode=mode;
   const history:HistoryEntry[]=messages.filter(m=>m.role==='user'||m.status==='done').slice(-6).map(m=>({role:m.role,content:m.text.slice(0,3000)}));
   const exactContext=context&&context.query===q&&context.mode===mode?context:null;
   const userId=msgId(),assistantId=msgId();
   const controller=new AbortController();chatAbort.current=controller;
   updateMessages(pid,old=>[...old,{id:userId,role:'user',text:q},{id:assistantId,role:'assistant',text:'',mode:selectedMode,status:'streaming'}]);
   setQuestion('');setContext(null);setBusy('Local model is thinking…');setError('');
   let appended=false;
   try{
     await chatStream(pid,{...config,question:q,mode:selectedMode,history,...(effectiveEmbedding?{embedding:effectiveEmbedding}:{}),...(exactContext?{selected_keys:Array.from(exactContext.selectedKeys)}:{})},controller.signal,(event:ChatEvent)=>{
       if(event.type==='sources')updateAssistant(pid,assistantId,m=>({...m,sources:event.sources,strategy:event.strategy,warning:event.warning}));
       else if(event.type==='delta'){if(event.text)appended=true;updateAssistant(pid,assistantId,m=>({...m,text:m.text+event.text}))}
       else if(event.type==='done')updateAssistant(pid,assistantId,m=>({...m,status:'done',invalidCitations:event.invalid_citations||[],citationStatus:event.citation_status}));
     });
   }catch(e){
     if(controller.signal.aborted){
       updateAssistant(pid,assistantId,m=>({...m,status:'stopped',text:m.text||'Response stopped before any text arrived.'}));
     }else{
       setError(errorText(e));setQuestion(q);setContext(exactContext);
       if(appended)updateAssistant(pid,assistantId,m=>({...m,status:'failed'}));
       else updateMessages(pid,old=>old.filter(m=>m.id!==assistantId&&m.id!==userId));
     }
   }finally{
     if(chatAbort.current===controller)chatAbort.current=null;
     setBusy('');
   }
 }

 const projectPrivacy=report||project;
 const hasPrivacy=projectPrivacy&&(Boolean(projectPrivacy.excluded_count)||Boolean(projectPrivacy.warnings?.length));
 const importType=reindexTarget?.kind||kind;
 const importSource=reindexTarget?.source||source;
 return <div className="app">
 <aside className={'sidebar '+(sidebar?'mobile-open':'')}>
   <div className="brand"><div className="logo"><ScanLine size={25}/></div><div><strong>RepoLens<span> AI</span></strong><small>LOCAL INTELLIGENCE</small></div></div>
   <div className="side-section"><div className="section-label">WORKSPACE <button title="Import repository" onClick={openImport} disabled={!!busy}><Plus size={17}/></button></div>
    {!projects.length&&<p className="muted text-xs py-3">No repositories indexed yet</p>}
    {projects.map(p=><button className={'repo '+(selected===p.id?'active':'')} key={p.id} disabled={!!busy} onClick={()=>{setSelected(p.id);setSidebar(false);setTab('chat')}}>{p.kind==='github'?<Github size={17}/>:<FolderOpen size={17}/>}<span>{p.name}<small>{p.needs_reindex?'Reindex required':p.file_count+' files'}</small></span><ChevronRight size={14}/></button>)}
    <button className="add-link" onClick={openImport} disabled={!!busy}><Plus size={16}/> Import repository</button>
   </div>
   <div className="side-section files-section"><div className="section-label">INDEXED FILES <span>{files.length}</span></div>{project&&!project.needs_reindex&&<div className="file-search"><Search size={14}/><input aria-label="Filter files" value={filter} onChange={e=>setFilter(e.target.value)} placeholder="Filter files"/></div>}
    <div className="file-list">{files.filter(f=>f.path.toLowerCase().includes(filter.toLowerCase())).map(f=><button key={f.path} className={'file-link '+(file?.path===f.path?'active':'')} onClick={()=>open(f.path)} title={f.path}><FileCode2 size={15}/><span>{f.path}</span></button>)}</div>
   </div>
   <div className="side-bottom"><div className="privacy"><ShieldCheck size={18}/><div><strong>Private by design</strong><small>Models use loopback addresses</small></div></div><button className="side-setting" onClick={()=>openSettings('chat')}><Settings2 size={18}/> Model settings</button><button className="side-setting" onClick={()=>setTheme(theme==='dark'?'light':'dark')}>{theme==='dark'?<Sun size={18}/>:<Moon size={18}/>} {theme==='dark'?'Light':'Dark'} theme</button><small className="version">v0.2.0 · Open source</small></div>
 </aside>
 <main className="main">
   <header><button className="mobile-menu icon-btn" aria-label="Menu" onClick={()=>setSidebar(!sidebar)}><Menu size={21}/></button><div className="crumb"><Terminal size={19}/><span>Workspace</span><ChevronRight size={14}/><strong>{project?.name||'Welcome'}</strong></div><div className="header-actions"><span className="status"><i/> Local only</span><button className="icon-btn" title="Model settings" onClick={()=>openSettings('chat')}><Settings2 size={19}/></button>{project&&<><button className="icon-btn" title="Reindex" onClick={startRefresh} disabled={!!busy||embedBuilding}><RefreshCw size={18}/></button><button className="icon-btn danger" title="Remove index" onClick={()=>setConfirmDelete(true)} disabled={!!busy||embedBuilding}><Trash2 size={18}/></button></>}</div></header>
   {error&&<div className="error" role="alert">{error}<button onClick={()=>setError('')} aria-label="Dismiss error"><X size={18}/></button></div>}
   {!project?<div className="welcome"><div className="hero-icon"><ScanLine size={48}/></div><div className="eyebrow">YOUR CODE. YOUR MODEL. YOUR MACHINE.</div><h1>See your code<br/>in a new light.</h1><p>Understand repositories, investigate issues and write documentation with local models. Search your sources without a chat model. No subscriptions.</p><div className="welcome-actions"><button className="primary" onClick={openImport} disabled={!!busy}><Plus size={19}/> Import repository</button><button className="secondary" onClick={()=>add('demo','')} disabled={!!busy}><FolderOpen size={19}/> Try sample project</button></div>{busy&&<div className="working"><LoaderCircle className="spin" size={18}/>{busy}</div>}<div className="feature-grid">{MODES.map(m=><div key={m.id}><m.icon size={22}/><strong>{m.name}</strong><small>{m.desc}</small></div>)}</div></div>:
   <div className="workspace"><div className="work-column">
     <div className="project-bar"><div><div className="eyebrow">ACTIVE REPOSITORY</div><h2>{project.name}</h2><p>{project.needs_reindex?'Privacy update required':project.file_count+' indexed files'} · {project.kind==='github'?'GitHub snapshot':'Local snapshot'}</p></div>
       {!project.needs_reindex&&<nav className="workspace-tabs" aria-label="Workspace view"><button className={tab==='chat'?'active':''} onClick={()=>setTab('chat')} disabled={!!busy}><MessageSquare size={16}/> Chat</button><button className={tab==='search'?'active':''} onClick={()=>setTab('search')} disabled={!!busy}><Search size={16}/> Search</button><button className={tab==='overview'?'active':''} onClick={()=>setTab('overview')} disabled={!!busy}><Network size={16}/> Overview</button></nav>}
     </div>
     {project.needs_reindex?<div className="locked-panel"><div className="hero-icon small"><ShieldCheck size={28}/></div><h3>Reindex this repository to unlock it</h3><p>This snapshot predates the v0.2 privacy checks. Its contents cannot be searched, viewed or sent to a model until a fresh scan replaces the old index.</p><button className="primary" onClick={startRefresh} disabled={!!busy}><RefreshCw size={17}/> Review &amp; reindex</button><button className="secondary" onClick={()=>setConfirmDelete(true)} disabled={!!busy}>Remove snapshot</button></div>:<>
       <div className="index-bar"><button className="index-status" onClick={()=>openSettings('embedding')}><Layers size={17}/><div><strong>{embedBuilding?'Building semantic index…':semanticReady?'Semantic index ready':embeddingStatus.state==='error'?'Semantic index unavailable':embeddingStatus.state==='cancelled'?'Semantic index cancelled':'Text index ready'}</strong><small>{embedBuilding?embeddingStatus.done+' / '+embeddingStatus.total+' ranges':effectiveEmbedding?'Semantic retrieval enabled':'Text retrieval available · semantic optional'}</small></div><ChevronRight size={15}/></button>
        {embedBuilding?<><progress className="index-progress" aria-label="Embedding indexing progress" value={embeddingStatus.done} max={Math.max(1,embeddingStatus.total)}/><button className="secondary compact" onClick={cancelEmbeddings} disabled={!!busy}><Square size={14}/> Cancel index</button></>:semanticReady?<label className="toggle-label"><input type="checkbox" checked={semanticOn} onChange={e=>setSemanticOn(e.target.checked)} disabled={!!busy}/><span>Semantic</span></label>:<button className="secondary compact" onClick={()=>openSettings('embedding')}>Set up semantic search</button>}
       </div>
       {tab==='overview'?<div className="overview">
        <h3>Repository overview</h3><div className="stats"><div><small>FILES</small><strong>{report?.files??'…'}</strong></div><div><small>LINES</small><strong>{report?.lines.toLocaleString()??'…'}</strong></div><div><small>STATIC FINDINGS</small><strong>{report?.findings_total??'…'}</strong></div></div>
        <h3>Privacy &amp; import report</h3>{projectPrivacy&&<PrivacyDetails report={projectPrivacy}/>}
        <h3>File types</h3><div className="bars">{Object.entries(report?.languages||{}).map(([k,v])=><div key={k}><span>{k}</span><div><i style={{width:`${v/(report?.files||1)*100}%`}}/></div><b>{v}</b></div>)}</div>
        <h3>Directory structure</h3><div className="folders">{Object.entries(report?.folders||{}).map(([k,v])=><div key={k}><FolderOpen size={17}/>{k}<small>{v} files</small></div>)}</div>
        <h3>Static Python checks</h3><p className="muted text-sm">Heuristics, not a complete security audit. Code is never run.</p>{report?.findings.length?report.findings.map((f,i)=><button className="finding" key={i} onClick={()=>open(f.path,f.line)}><span className="badge">{f.severity}</span><strong>{f.message}</strong><small>{f.path}:{f.line}</small></button>):<p className="muted text-sm">No supported static checks flagged.</p>}
       </div>:tab==='search'?<div className="search-workspace">
        <div className="search-intro"><div className="hero-icon small"><Search size={26}/></div><div><h3>Search your source</h3><p>Find relevant ranges and inspect them without asking a chat model. {effectiveEmbedding?'Semantic queries use your configured local embedding server.':'Text search is available without model inference.'}</p></div></div>
        <form className="search-form" onSubmit={e=>{e.preventDefault();findCode()}}><div className="file-search"><Search size={18}/><input aria-label="Search indexed code" placeholder="Symbol, file name, or question…" value={searchQuery} onChange={e=>{setSearchQuery(e.target.value);setSearchResult(null)}}/></div><button className="primary" disabled={!!busy||!searchQuery.trim()} type="submit">{busy==='Searching indexed source…'?<LoaderCircle className="spin" size={17}/>:<Search size={17}/>} Search code</button></form>
        {searchResult?<><EvidenceList result={searchResult.result} selectedKeys={searchKeys} onSelect={setSearchKeys} onOpen={s=>open(s.path,s.start,s.end)}/><div className="search-actions"><button type="button" className="primary" onClick={askFromSearch} disabled={!searchResult.result.sources.length||!!busy}><MessageSquare size={17}/> Use selected in chat ({searchKeys.size})</button><span>Review context before sending anything to a chat model.</span></div></>:<div className="search-tip"><FileCode2 size={21}/><span>Search for a class, API endpoint, function or natural-language question.</span></div>}
       </div>:<>
        <div className="modes">{MODES.map(m=><button disabled={!!busy} key={m.id} className={mode===m.id?'active':''} onClick={()=>chooseMode(m.id,m.prompt)}><m.icon size={17}/>{m.name}</button>)}</div>
        {hasPrivacy&&<div className="privacy-strip"><ShieldCheck size={15}/><span>{projectPrivacy.excluded_count||0} excluded entries · screened snapshot</span><button onClick={()=>setTab('overview')} disabled={!!busy}>View report</button></div>}
        <div className="conversation">
          {messages.length>0&&<div className="conversation-tools"><small>Session history · up to six prior messages accompany follow-up prompts</small><button onClick={()=>selected!==null&&updateMessages(selected,()=>[])} disabled={!!busy}><Trash2 size={13}/> Clear chat</button></div>}
          {messages.length===0&&<div className="chat-empty"><div className="hero-icon small"><MessageSquare size={26}/></div><h3>Ask anything about this codebase</h3><p>Answers reference the indexed files and line ranges. Preview sources to review which ranges the local model receives.</p><div className="quick-prompts">{['Where is the entry point?','How is data stored?','Explain the main components.'].map(x=><button key={x} onClick={()=>changeQuestion(x)}>{x}<ChevronRight size={15}/></button>)}</div><button className="add-link" onClick={()=>setTab('search')}><Search size={16}/> Search code without a chat model</button></div>}
          {messages.map(m=><div key={m.id} className={'message '+m.role}><div className="message-label">{m.role==='user'?'YOU':'REPOLENS AI'} {m.status==='streaming'&&<LoaderCircle size={13} className="spin"/>}</div>
           <div className="message-text">{m.text|| (m.status==='streaming'?'Waiting for local model…':'')}</div>
           {m.status==='stopped'&&<p className="message-note">Stopped waiting for the local response. The model server may still finish its request.</p>}
           {m.status==='failed'&&<p className="message-note">The local response was interrupted. This is a partial answer.</p>}
           {m.status==='done'&&m.citationStatus==='valid'&&<div className="citation-check"><Check size={14}/> Citation IDs match supplied sources · claims still need verification</div>}
           {m.status==='done'&&m.citationStatus==='none'&&!!m.sources?.length&&<p className="message-note">The model did not include numbered citations. Check the retrieved evidence before relying on this answer.</p>}
           {m.warning&&<div className="notice"><AlertTriangle size={15}/><span>{m.warning}</span></div>}
           {!!m.invalidCitations?.length&&<div className="notice citation-warning" role="status"><AlertTriangle size={16}/><div><strong>Invalid citations</strong><small>The model cited {m.invalidCitations.map(i=>'['+i+']').join(', ')} without a matching supplied source. Verify the answer.</small></div></div>}
           {m.sources&&<div className="sources"><strong>Retrieved evidence · verify citations in source</strong>{m.strategy&&<div className="source-strategy"><StrategyPill strategy={m.strategy}/></div>}{m.sources.map((s,i)=><button key={s.key||i} onClick={()=>open(s.path,s.start,s.end)}><FileCode2 size={14}/>[{s.id}] {s.path}:{s.start}–{s.end}</button>)}{!m.sources.length&&<span className="muted text-xs">No source ranges were supplied to the model.</span>}{m.mode==='documentation'&&m.status==='done'&&<button className="secondary compact" onClick={()=>download(m.text)}><Download size={15}/> Export Markdown</button>}</div>}
          </div>)}
          {!!busy&&!chatAbort.current&&<div className="working"><LoaderCircle className="spin" size={18}/>{busy}</div>}<div ref={end}/>
        </div>
        {context&&<div className="context-preview"><details open><summary><Layers size={15}/><strong>Context preview · {context.selectedKeys.size} of {context.result.sources.length} selected</strong><span>Click to collapse</span></summary><EvidenceList result={context.result} selectedKeys={context.selectedKeys} onSelect={keys=>setContext(old=>old?{...old,selectedKeys:keys}:old)} onOpen={s=>open(s.path,s.start,s.end)} compact/></details><div className="context-foot"><span>{context.selectedKeys.size?'Only checked retrieved excerpts will be sent. Your prompt and up to six prior messages also accompany the request.':'No retrieved evidence selected. Your prompt and prior messages still accompany the request.'}</span><button type="button" onClick={()=>setContext(null)}>Use automatic context instead</button>{messages.length>0&&<button type="button" onClick={()=>selected!==null&&updateMessages(selected,()=>[])} disabled={!!busy}>Clear earlier chat</button>}</div></div>}
        <form className="composer" onSubmit={e=>{e.preventDefault();submit()}}>
          <div className="composer-controls"><button type="button" className="secondary compact" onClick={previewContext} disabled={!!busy||!question.trim()}><ScanSearch size={15}/> {context?'Refresh context preview':'Preview sources'}</button>{!context&&<span>Automatic context unless you preview</span>}{context&&<span>Selected context locked to this question</span>}</div>
          <div className="input-shell"><textarea aria-label="Ask about your code" placeholder="Ask a question about this repository…" value={question} onChange={e=>changeQuestion(e.target.value)} disabled={!!busy} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submit()}}}/>
           {busy==='Local model is thinking…'?<button type="button" className="send stop-send" aria-label="Stop response" onClick={()=>chatAbort.current?.abort()}><Square size={16}/></button>:<button type="submit" className="send" disabled={!!busy||!question.trim()} aria-label="Send"><ArrowUp size={21}/></button>}
          </div><div className="composer-footer"><button type="button" onClick={()=>openSettings('chat')}><span className={'dot '+(config.model?'green':'')}/>{config.model||'Configure a local model'} <ChevronRight size={12}/></button><span>{effectiveEmbedding?'Semantic query retrieval':'Text query retrieval'} · read-only</span></div>
        </form></>}
     </>}
   </div>
   {file&&<div className="source-panel"><div className="source-head"><FileCode2 size={17}/><div><strong>{file.path}</strong><small>{file.lines} lines · indexed snapshot</small></div><button className="icon-btn" onClick={()=>setFile(null)} aria-label="Close source"><X size={18}/></button></div><div className="source-content">{file.content.split(/\r?\n/).map((text,i)=><div ref={i+1===range[0]?lineRef:undefined} key={i} className={i+1>=range[0]&&i+1<=range[1]?'highlight':''}><span>{i+1}</span><code>{text||' '}</code></div>)}</div></div>}
   </div>}
 </main>
 {importOpen&&<div className="modal-backdrop" onClick={()=>!busy&&closeImport()}><div className={'modal '+(preview?'preview-modal':'')} role="dialog" aria-modal="true" aria-label={reindexTarget?'Review reindex':'Import repository'} onClick={e=>e.stopPropagation()}>
  <div className="modal-head"><h2>{reindexTarget?'Review reindex':'Import repository'}</h2><button className="icon-btn" aria-label="Close import dialog" disabled={!!busy} onClick={closeImport}><X/></button></div>
  <p>RepoLens screens supported text files locally, without executing repository code. Review what will be indexed before confirming.</p>
  {error&&<p role="alert" className="error">{error}</p>}
  {reindexTarget?<div className="reindex-location"><strong>{reindexTarget.name}</strong><small>{reindexTarget.source}</small></div>:<>
   <div className="segmented"><button className={kind==='local'?'active':''} onClick={()=>{setKind('local');setSource('');setPreview(null)}} disabled={!!busy}><FolderOpen size={18}/> Local folder</button><button className={kind==='github'?'active':''} onClick={()=>{setKind('github');setSource('');setPreview(null)}} disabled={!!busy}><Github size={18}/> Public GitHub</button></div>
   <label>{kind==='local'?'Absolute folder path':'Repository URL'}<input value={source} disabled={!!busy} onChange={e=>{setSource(e.target.value);setPreview(null)}} placeholder={kind==='local'?'C:\\Projects\\my-app or /home/me/project':'https://github.com/owner/repo'}/></label>
   <p className="muted text-xs">{kind==='local'?'Type a path on the computer running RepoLens.':'Downloads the default branch archive from GitHub; no source is uploaded.'}</p>
  </>}
  {preview?<><div className="preview-summary"><div><strong>{preview.file_count}</strong><small>Files eligible</small></div><div><strong>{preview.excluded_count||0}</strong><small>Excluded entries</small></div></div>
   <details className="preview-files" open={preview.file_count<=8}><summary>Eligible files · {preview.files.length}{preview.file_count>preview.files.length?' shown':''}</summary><ul>{preview.files.map(f=><li key={f.path}><code>{f.path}</code><span>{f.lines} lines</span></li>)}</ul></details>
   <PrivacyDetails report={preview}/>
   <div className="notice"><ShieldCheck size={17}/><span>{reindexTarget?'Reindexing replaces the local snapshot; existing semantic embeddings may need rebuilding.':'Only eligible files will be indexed. No embedding or chat model is called by import.'} If files change after preview, scan again.</span></div>
   <div className="preview-action-bar"><button className="primary wide" onClick={()=>reindexTarget?confirmRefresh():add(kind,source,preview.preview_key)} disabled={!!busy||preview.file_count===0}><ScanLine size={19}/>{busy||(reindexTarget?'Confirm & reindex':'Confirm & index')}</button>
   <button className="add-link" disabled={!!busy} onClick={()=>scanPreview(importType,importSource)}><RefreshCw size={15}/> Scan again</button></div>
  </>:<button className="primary wide" onClick={()=>scanPreview(importType,importSource)} disabled={!!busy||(!reindexTarget&&!source.trim())}>{busy?<LoaderCircle className="spin" size={18}/>:<ShieldCheck size={19}/>} {busy||'Preview files & exclusions'}</button>}
  {!reindexTarget&&<button className="add-link" disabled={!!busy} onClick={()=>add('demo','')}>Try built-in demo instead</button>}
 </div></div>}
 {settings&&<div className="modal-backdrop" onClick={()=>!busy&&setSettings(false)}><div className="modal model-modal" role="dialog" aria-modal="true" aria-label="Local model settings" onClick={e=>e.stopPropagation()}>
  <div className="modal-head"><h2>Local model settings</h2><button className="icon-btn" aria-label="Close model settings" onClick={()=>setSettings(false)}><X/></button></div>
  <div className="segmented settings-tabs"><button className={settingsTab==='chat'?'active':''} onClick={()=>setSettingsTab('chat')} disabled={!!busy}><MessageSquare size={17}/> Chat model</button><button className={settingsTab==='embedding'?'active':''} onClick={()=>setSettingsTab('embedding')} disabled={!!busy}><Layers size={17}/> Semantic index</button></div>
  {error&&<p role="alert" className="error">{error}</p>}
  {settingsTab==='chat'?<>
   <p>Connect a chat inference server running on this same machine. No API billing required.</p>
   <label>Provider<select value={config.provider} onChange={e=>{const provider=e.target.value as Config['provider'];setModels([]);setConfig({provider,endpoint:endpointFor(provider),model:''})}} disabled={!!busy}><option value="ollama">Ollama</option><option value="openai">LM Studio / OpenAI-compatible</option></select></label>
   <label>Server URL<input value={config.endpoint} onChange={e=>setConfig({...config,endpoint:e.target.value})} disabled={!!busy}/></label>
   <button className="secondary wide" disabled={!!busy} onClick={()=>discover('chat')}><RefreshCw size={17}/> {busy==='Checking local server…'?busy:'Test connection & list models'}</button>
   {modelStatus&&<div className="connected"><Check size={16}/>{modelStatus}</div>}
   <label>Model ID<input list="model-list" value={config.model} onChange={e=>setConfig({...config,model:e.target.value})} placeholder="qwen2.5-coder:7b" disabled={!!busy}/><datalist id="model-list">{models.map(m=><option key={m} value={m}/>)}</datalist></label>
  </>:<>
   <p>Semantic search uses a separate, optional local embedding model for finding related meanings across languages. Text search remains available without it.</p>
   <label>Embedding backend<select value={embeddingConfig.provider} disabled={!!busy||embedBuilding} onChange={e=>{const provider=e.target.value as Config['provider'];setEmbeddingModels([]);setSemanticOn(false);setEmbeddingConfig({provider,endpoint:endpointFor(provider),model:''})}}><option value="ollama">Ollama</option><option value="openai">OpenAI-compatible</option></select></label>
   <label>Embedding endpoint<input value={embeddingConfig.endpoint} disabled={!!busy||embedBuilding} onChange={e=>{setSemanticOn(false);setEmbeddingConfig({...embeddingConfig,endpoint:e.target.value})}}/></label>
   <button className="secondary wide" disabled={!!busy||embedBuilding} onClick={()=>discover('embedding')}><RefreshCw size={17}/> {busy==='Checking local server…'?busy:'List local embedding models'}</button>
   {embeddingModelStatus&&<div className="connected"><Check size={16}/>{embeddingModelStatus}</div>}
   <label>Embedding model name<input list="embedding-list" value={embeddingConfig.model} disabled={!!busy||embedBuilding} onChange={e=>{setSemanticOn(false);setEmbeddingConfig({...embeddingConfig,model:e.target.value})}} placeholder="qwen3-embedding:0.6b"/><datalist id="embedding-list">{embeddingModels.map(m=><option key={m} value={m}/>)}</datalist></label>
   <div className="notice"><ShieldCheck size={18}/><span>Building the semantic index explicitly sends screened source ranges to the configured same-machine embedding server. Configure only models that support embeddings. Subsequent queries may use the local embedding model.</span></div>
   <div className="semantic-controls"><div className="semantic-state"><strong>{project?.name||'Select a repository first'}</strong><span>{embedBuilding?'Building · '+embeddingStatus.done+' of '+embeddingStatus.total:semanticReady?'Ready · '+embeddingStatus.total+' ranges':embeddingStatus.state==='error'?'Error':embeddingStatus.state==='cancelled'?'Cancelled':'Not built for this model'}</span></div>
    {embedBuilding&&<progress className="index-progress" aria-label="Local embedding index progress" value={embeddingStatus.done} max={Math.max(1,embeddingStatus.total)}/>}
    {embeddingStatus.error&&<p className="notice" role="status"><AlertTriangle size={16}/><span>{embeddingStatus.error}</span></p>}
    {embedBuilding?<button className="secondary wide" onClick={cancelEmbeddings} disabled={!!busy}><Square size={15}/> Cancel semantic index</button>:<button className="secondary wide" onClick={buildEmbeddings} disabled={!!busy||!embeddingConfig.model.trim()||selected===null||!!project?.needs_reindex}><Layers size={17}/>{semanticReady?'Build semantic index again':'Build semantic index'}</button>}
    {semanticReady&&<label className="toggle-label"><input type="checkbox" checked={semanticOn} disabled={!!busy} onChange={e=>setSemanticOn(e.target.checked)}/> Use semantic retrieval in searches and chats</label>}
   </div>
  </>}
  <button className="primary wide" onClick={()=>setSettings(false)}>Done</button><p className="muted text-xs">Loopback addresses only. Make sure your configured local servers do not forward prompts or source code to cloud services.</p>
 </div></div>}
 {confirmDelete&&<div className="modal-backdrop"><div className="modal" role="dialog" aria-modal="true" aria-label="Remove index"><h2>Remove this index?</h2><p>This deletes the local snapshot and its evidence index from RepoLens. Your original repository is not changed.</p><div className="welcome-actions"><button className="secondary" onClick={()=>setConfirmDelete(false)}>Cancel</button><button className="primary" disabled={!!busy} onClick={remove}>Remove</button></div></div></div>}
 </div>
}
createRoot(document.getElementById('root')!).render(<App/>);
