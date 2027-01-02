import React,{useCallback,useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {ScanLine,FolderOpen,Github,Plus,Sun,Moon,Settings2,Terminal,ChevronRight,RefreshCw,ShieldCheck,FileCode2,MessageSquare,Network,ScanSearch,FileText,ArrowUp,LoaderCircle,Trash2,X,Download,Check,Search,Menu,AlertTriangle,Layers,Square} from 'lucide-react';
import {api,ApiError,chatStream,defaults,describeStrategy,getConfig,idleStatus,statusUrl,type ChatEvent,type CitationStatus,type Config,type EmbeddingStatus,type FullFile,type HistoryEntry,type IndexedFile,type Mode,type Preview,type PrivacyReport,type Project,type ProjectKind,type SearchResult,type Source,type Strategy} from './api';
import {EvidenceList,PrivacyDetails} from './Evidence';
import ChangeGuard from './ChangeGuard';
import CrashLens from './CrashLens';
import Atlas,{type AtlasReport} from './Atlas';
import {FileTree,SymbolFinder,InlineCitations,CopyButton,SourceViewer,type SymbolResult} from './Workspace';
import {LanguageContext,useLanguage,type Language} from './i18n';
import './style.css';

type Finding={path:string;line:number;severity:string;message:string};
type Report=PrivacyReport&{files:number;lines:number;languages:Record<string,number>;folders:Record<string,number>;findings:Finding[];findings_total:number};
type Message={id:string;role:'user'|'assistant';text:string;sources?:Source[];mode?:Mode;strategy?:Strategy;warning?:string;revision?:string;invalidCitations?:number[];citationStatus?:CitationStatus;status?:'streaming'|'done'|'stopped'|'failed'};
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
function download(text:string,filename='repolens-documentation.md'){const url=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function StrategyPill({strategy}:{strategy?:Strategy}){const {t}=useLanguage();return <span className="retrieval-pill"><Search size={12}/>{t(describeStrategy(strategy))}</span>}

function App(){
 const {t,language}=useLanguage();
 const [theme,setTheme]=useState(localStorage.getItem('repolens-theme')||'dark');
 const [projects,setProjects]=useState<Project[]>([]);
 const [selected,setSelected]=useState<number|null>(null);
 const [files,setFiles]=useState<IndexedFile[]>([]);
 const [report,setReport]=useState<Report|null>(null);
 const [config,setConfig]=useState<Config>(()=>getConfig('repolens-config'));
 const [embeddingConfig,setEmbeddingConfig]=useState<Config>(()=>getConfig('repolens-embedding-config'));
 const [embeddingStatus,setEmbeddingStatus]=useState<EmbeddingStatus>(idleStatus);
 const [semanticOn,setSemanticOn]=useState(()=>localStorage.getItem('repolens-semantic-on')==='true');
 const [detected,setDetected]=useState<{provider:Config['provider'];endpoint:string;reachable:boolean;models:string[]}[]|null>(null);
 const [fileTab,setFileTab]=useState<'files'|'symbols'>('files');
 const [includeHistory,setIncludeHistory]=useState(false);
 const [models,setModels]=useState<string[]>([]);
 const [embeddingModels,setEmbeddingModels]=useState<string[]>([]);
 const [modelStatus,setModelStatus]=useState<{provider:Config['provider'];endpoint:string;count:number}|null>(null);
 const [embeddingModelStatus,setEmbeddingModelStatus]=useState<{provider:Config['provider'];endpoint:string;count:number}|null>(null);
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
 const [tab,setTab]=useState<'chat'|'search'|'overview'|'impact'|'crash'|'atlas'>('chat');
 const [confirmDelete,setConfirmDelete]=useState(false);
 const finder=useRef<HTMLInputElement>(null);
 const pendingDemo=useRef<{pid:number;snapshot:SearchSnapshot}|null>(null);
 const end=useRef<HTMLDivElement>(null);
 const chatAbort=useRef<AbortController|null>(null);
 const embeddingAction=useRef(0);
 const sourceRequest=useRef(0);
 const closeSource=useCallback(()=>{sourceRequest.current++;setFile(null)},[]);
 const activeProject=useRef(selected);
 activeProject.current=selected;
 const project=projects.find(p=>p.id===selected);
 const atlasCache=useRef<{pid:number;revision:string;report:AtlasReport}|null>(null);
 const cachedAtlas=atlasCache.current?.pid===project?.id&&atlasCache.current?.revision===project?.revision?atlasCache.current?.report??null:null;
 useEffect(()=>{if(atlasCache.current&&(atlasCache.current.pid!==project?.id||atlasCache.current.revision!==project?.revision))atlasCache.current=null},[project?.id,project?.revision]);
 const messages=selected===null?[]:(messagesByProject[selected]||[]);
 const embedBuilding=embeddingStatus.state==='building';
 const semanticReady=embeddingStatus.state==='ready'&&!!embeddingConfig.model.trim()&&(!embeddingStatus.model||embeddingStatus.model===embeddingConfig.model);
 const effectiveEmbedding=semanticOn&&semanticReady?embeddingConfig:undefined;

 useEffect(()=>{document.documentElement.dataset.theme=theme;localStorage.setItem('repolens-theme',theme)},[theme]);
 useEffect(()=>{localStorage.setItem('repolens-config',JSON.stringify(config))},[config]);
 useEffect(()=>{localStorage.setItem('repolens-embedding-config',JSON.stringify(embeddingConfig));setContext(null);setSearchResult(null)},[embeddingConfig]);
 useEffect(()=>{localStorage.setItem('repolens-semantic-on',String(semanticOn));setContext(null);setSearchResult(null)},[semanticOn]);
 useEffect(()=>{api<Project[]>('/projects').then(p=>{setProjects(p);if(p.length){const previous=Number(localStorage.getItem('repolens-last-project'));const chosen=p.find(x=>x.id===previous)||p[0];setSelected(chosen.id);const view=localStorage.getItem('repolens-last-view');setTab(view==='overview'||view==='search'||view==='chat'||view==='impact'||view==='crash'||view==='atlas'?view:config.model?'chat':'search')}}).catch(e=>setError(errorText(e)))},[]);
 useEffect(()=>{if(selected!==null){localStorage.setItem('repolens-last-project',String(selected));localStorage.setItem('repolens-last-view',tab)}},[selected,tab]);
 useEffect(()=>{
   let active=true;
   sourceRequest.current++;setFile(null);setReport(null);setFiles([]);setFilter('');setContext(null);setSearchResult(null);setSearchQuery('');setQuestion('');setSearchKeys(new Set());setFileTab('files');setIncludeHistory(false);
   if(pendingDemo.current?.pid===selected){
     const snapshot=pendingDemo.current.snapshot;pendingDemo.current=null;
     setSearchQuery(snapshot.query);setSearchResult(snapshot);setSearchKeys(allKeys(snapshot.result));
   }
   if(selected!==null&&!project?.needs_reindex){
     Promise.all([api<IndexedFile[]>('/projects/'+selected+'/files'),api<Report>('/projects/'+selected+'/report')])
       .then(([f,r])=>{if(active){setFiles(f);setReport(r)}})
       .catch(e=>{if(active)setError(errorText(e))});
   }
   return()=>{active=false};
 },[selected,project?.needs_reindex,project?.revision]);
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
 useEffect(()=>{if(semanticOn){setContext(null);if(project?.kind!=='demo')setSearchResult(null)}},[semanticReady]);
 useEffect(()=>{end.current?.scrollIntoView({block:'end'})},[messages,busy]);
 useEffect(()=>()=>{chatAbort.current?.abort()},[]);
 useEffect(()=>{
   if(!settings&&!importOpen&&!confirmDelete)return;
   const previous=document.activeElement instanceof HTMLElement?document.activeElement:null;
   const modal=document.querySelector<HTMLElement>('.modal-backdrop:last-of-type .modal')||document.querySelector<HTMLElement>('.modal');
   if(!modal)return;
   modal.tabIndex=-1;modal.focus({preventScroll:true});
   const trap=(event:KeyboardEvent)=>{
     if(event.key!=='Tab')return;
     const controls=Array.from(modal.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),summary,[href],[tabindex="0"]')).filter(el=>el.getClientRects().length>0);
     if(!controls.length){event.preventDefault();modal.focus();return}
     const first=controls[0],last=controls[controls.length-1],active=document.activeElement;
     if(event.shiftKey&&(active===first||active===modal||!modal.contains(active))){event.preventDefault();last.focus()}
     else if(!event.shiftKey&&(active===last||active===modal||!modal.contains(active))){event.preventDefault();first.focus()}
   };
   modal.addEventListener('keydown',trap);
   return()=>{modal.removeEventListener('keydown',trap);if(previous?.isConnected)previous.focus({preventScroll:true})};
 },[settings,importOpen,confirmDelete]);
 useEffect(()=>{
   function escape(e:KeyboardEvent){
     if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!settings&&!importOpen&&!confirmDelete&&project&&!project.needs_reindex){
       e.preventDefault();if(window.innerWidth<=640)setSidebar(true);setFileTab('files');window.setTimeout(()=>finder.current?.focus(),0);return;
     }
     if(e.key==='Escape'&&!busy){
       if(confirmDelete)setConfirmDelete(false);
       else if(settings)setSettings(false);
       else if(importOpen){setImportOpen(false);setPreview(null)}
       else if(file){sourceRequest.current++;setFile(null)}
       else if(sidebar)setSidebar(false);
     }
   }
   window.addEventListener('keydown',escape);return()=>window.removeEventListener('keydown',escape);
 },[busy,confirmDelete,settings,importOpen,file,project,sidebar]);

 function updateMessages(pid:number,fn:(old:Message[])=>Message[]){setMessagesByProject(old=>({...old,[pid]:fn(old[pid]||[])}))}
 function updateAssistant(pid:number,id:string,fn:(m:Message)=>Message){updateMessages(pid,old=>old.map(m=>m.id===id?fn(m):m))}
 async function run(label:string,fn:()=>Promise<void>){setBusy(label);setError('');try{await fn()}catch(e){setError(errorText(e))}finally{setBusy('')}}
 function openImport(){setError('');setPreview(null);setReindexTarget(null);setKind('local');setSource('');setImportOpen(true)}
 function closeImport(){setImportOpen(false);setReindexTarget(null);setPreview(null);setError('')}
 function openSettings(section:'chat'|'embedding'='chat'){setSettingsTab(section);setSettings(true);setError('');setDetected(null)}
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
       if(type==='demo'){
         // The example requires no model, even if a model was previously configured.
         const query='TaskStore.add';
         try{
           const result=await api<SearchResult>('/projects/'+p.id+'/search','POST',{query,mode:'chat',limit:8});
           pendingDemo.current={pid:p.id,snapshot:{query,mode:'chat',result}};
         }catch(e){setError(errorText(e))}
       }
       setProjects(old=>[p,...old]);setSelected(p.id);setSource('');setSidebar(false);setTab(type==='demo'||!config.model?'search':'chat');closeImport();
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
       sourceRequest.current++;setFile(null);setContext(null);setSearchResult(null);setEmbeddingStatus(idleStatus);setSemanticOn(false);setIncludeHistory(false);closeImport();
     }catch(e){if(e instanceof ApiError&&e.status===409)setPreview(null);throw e}
   });
 }
 async function reloadWorkspace(){
   await run('Refreshing workspace…',async()=>{
     const updated=await api<Project[]>('/projects');setProjects(updated);
     if(!updated.some(p=>p.id===selected))setSelected(updated[0]?.id??null);
     setFile(null);setContext(null);setSearchResult(null);setIncludeHistory(false);
   })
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
 async function open(path:string,start=1,end=start,revision=project?.revision){
   if(selected===null||project?.needs_reindex)return;
   const pid=selected,req=++sourceRequest.current;
   try{const f=await api<FullFile>('/projects/'+pid+'/file?path='+encodeURIComponent(path)+(revision?'&revision='+encodeURIComponent(revision):''));if(activeProject.current!==pid||sourceRequest.current!==req)return;setFile(f);setRange([start,end]);setSidebar(false)}
   catch(e){if(activeProject.current===pid&&sourceRequest.current===req)setError(errorText(e))}
 }
 async function discover(which:'chat'|'embedding'){
   await run('Checking local server…',async()=>{
     if(which==='chat')setModelStatus(null);else setEmbeddingModelStatus(null);
     const r=await api<{models:string[]}>('/models','POST',which==='chat'?config:embeddingConfig);
     const c=which==='chat'?config:embeddingConfig;
     const msg={provider:c.provider,endpoint:c.endpoint,count:r.models.length};
     if(which==='chat'){setModels(r.models);setModelStatus(msg)}else{setEmbeddingModels(r.models);setEmbeddingModelStatus(msg)}
   });
 }
 async function detectServers(){
   await run('Checking local server…',async()=>{
     const r=await api<{servers:{provider:Config['provider'];endpoint:string;reachable:boolean;models:string[]}[]}>('/models/discover','POST',{});
     setDetected(r.servers);
   });
 }
 function chooseDetected(server:{provider:Config['provider'];endpoint:string;models:string[]},model:string){
   if(settingsTab==='chat'){setConfig({provider:server.provider,endpoint:server.endpoint,model});setModels(server.models);setModelStatus({provider:server.provider,endpoint:server.endpoint,count:server.models.length})}
   else{setSemanticOn(false);setEmbeddingConfig({provider:server.provider,endpoint:server.endpoint,model});setEmbeddingModels(server.models);setEmbeddingModelStatus({provider:server.provider,endpoint:server.endpoint,count:server.models.length})}
   setDetected(null);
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
 async function exportReview(){
   if(selected===null||!project)return;
   await run('Preparing review report…',async()=>{
     const result=await api<{markdown:string}>('/projects/'+selected+'/review-export?revision='+encodeURIComponent(project.revision||''));
     download(result.markdown,'repolens-review.md');
   });
 }
 function exportEvidence(){
   if(!searchResult)return;
   const sources=searchResult.result.sources.filter(s=>s.key&&searchKeys.has(s.key));
   const span=(value:string)=>{const ticks=Math.max(0,...(value.match(/`+/g)||[]).map(s=>s.length));const fence='`'.repeat(ticks+1);return fence+' '+value+' '+fence};
   const lines=['# RepoLens AI evidence references','','Retrieval: '+describeStrategy(searchResult.result.strategy),
     'Snapshot revision: '+span(searchResult.result.revision||'unknown'),'',
     'These are retrieved source locations, not verified claims. Inspect them before sharing. No code excerpts or prompts are included.','',
     ...sources.map(s=>'- '+span(s.path+':'+s.start+'–'+s.end)),''];
   download(lines.join('\n'),'repolens-evidence.md');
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
   const history:HistoryEntry[]=includeHistory?messages.filter(m=>m.role==='user'||m.status==='done').slice(-6).map(m=>({role:m.role,content:m.text.slice(0,3000)})):[];
   const exactContext=context&&context.query===q&&context.mode===mode?context:null;
   const userId=msgId(),assistantId=msgId();
   const controller=new AbortController();chatAbort.current=controller;
   updateMessages(pid,old=>[...old,{id:userId,role:'user',text:q},{id:assistantId,role:'assistant',text:'',mode:selectedMode,status:'streaming'}]);
   setQuestion('');setContext(null);setBusy('Local model is thinking…');setError('');
   let appended=false;
   try{
     await chatStream(pid,{...config,question:q,mode:selectedMode,history,revision:exactContext?.result.revision||project?.revision,...(effectiveEmbedding?{embedding:effectiveEmbedding}:{}),...(exactContext?{selected_keys:Array.from(exactContext.selectedKeys)}:{})},controller.signal,(event:ChatEvent)=>{
       if(event.type==='sources')updateAssistant(pid,assistantId,m=>({...m,sources:event.sources,strategy:event.strategy,warning:event.warning,revision:event.revision}));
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

 const verifiedChat=!!modelStatus&&modelStatus.provider===config.provider&&modelStatus.endpoint===config.endpoint;
 const verifiedEmbedding=!!embeddingModelStatus&&embeddingModelStatus.provider===embeddingConfig.provider&&embeddingModelStatus.endpoint===embeddingConfig.endpoint;
 const modelCountLabel=(count:number)=>count?t('Connected · ')+count+t(' model(s)'):t('Connected · no models installed');
 const projectPrivacy=report||project;
 const hasPrivacy=projectPrivacy&&(Boolean(projectPrivacy.excluded_count)||Boolean(projectPrivacy.warnings?.length));
 const importType=reindexTarget?.kind||kind;
 const importSource=reindexTarget?.source||source;
 return <div className="app">
 <aside className={'sidebar '+(sidebar?'mobile-open':'')}>
   <div className="brand"><div className="logo"><ScanLine size={25}/></div><div><strong>RepoLens<span> AI</span></strong><small>{t("LOCAL INTELLIGENCE")}</small></div></div>
   <div className="side-section"><div className="section-label">{t("WORKSPACE")+" "}<button title={t("Import repository")} onClick={openImport} disabled={!!busy}><Plus size={17}/></button></div>
    {!projects.length&&<p className="muted text-xs py-3">{t("No repositories indexed yet")}</p>}
    {projects.map(p=><button className={'repo '+(selected===p.id?'active':'')} key={p.id} disabled={!!busy} onClick={()=>{setSelected(p.id);setSidebar(false);setTab(old=>old==='atlas'||old==='overview'||old==='search'?old:config.model?'chat':'search')}}>{p.kind==='github'?<Github size={17}/>:<FolderOpen size={17}/>}<span>{p.name}<small>{p.needs_reindex?t("Reindex required"):p.file_count+t(" files")}</small></span><ChevronRight size={14}/></button>)}
    <button className={'cg-sidebar-entry '+(tab==='impact'?'active':'')} onClick={()=>{setTab('impact');setSidebar(false);closeSource()}} disabled={!!busy}><ShieldCheck size={17}/> Change Guard</button>
    <button className={'cg-sidebar-entry '+(tab==='crash'?'active':'')} onClick={()=>{setTab('crash');setSidebar(false);closeSource()}} disabled={!!busy}><AlertTriangle size={17}/> Crash Lens</button>
    <button className="add-link" onClick={openImport} disabled={!!busy}><Plus size={16}/>{" "+t("Import repository")}</button>
   </div>
   <div className="side-section files-section"><div className="section-label">{t('INDEXED FILES')} <span>{files.length}</span></div>
    {project&&!project.needs_reindex&&<><div className="navigator-tabs"><button type="button" className={fileTab==='files'?'active':''} onClick={()=>setFileTab('files')}>{t('Files')}</button><button type="button" className={fileTab==='symbols'?'active':''} onClick={()=>setFileTab('symbols')}>{t('Symbols')}</button></div>
    {fileTab==='files'?<><div className="file-search"><Search size={14}/><input ref={finder} aria-label={t('Filter files')} value={filter} onChange={e=>setFilter(e.target.value)} placeholder={t('Filter files')}/><kbd title={t('Focus file finder')}>Ctrl/⌘ K</kbd></div><div className="file-list"><FileTree key={selected} files={files} filter={filter} active={file?.path} onOpen={path=>open(path)}/></div></>:<SymbolFinder key={selected+':'+project.revision} disabled={!!busy} run={q=>api<{symbols:SymbolResult[];truncated:boolean}>('/projects/'+selected+'/symbols?query='+encodeURIComponent(q))} open={symbol=>open(symbol.path,symbol.start,symbol.end)}/>}</>}
   </div>
   <div className="side-bottom"><div className="privacy"><ShieldCheck size={18}/><div><strong>{t("Private by design")}</strong><small>{t("Models use loopback addresses")}</small></div></div><button className="side-setting" onClick={()=>openSettings('chat')}><Settings2 size={18}/>{" "+t("Model settings")}</button><button className="side-setting" onClick={()=>setTheme(theme==='dark'?'light':'dark')}>{theme==='dark'?<Sun size={18}/>:<Moon size={18}/>} {theme==='dark'?t("Light"):t("Dark")}{" "+t("theme")}</button><button className="side-setting" onClick={()=>window.dispatchEvent(new Event('repolens-language'))}>{language==='en'?'Русский':'English'}</button><small className="version">{t("v0.6.0 · Open source")}</small></div>
 </aside>
 {sidebar&&<button className="mobile-backdrop" onClick={()=>setSidebar(false)} aria-label={t("Close navigation")}/>}
 <main className="main">
   <header><button className="mobile-menu icon-btn" aria-label={t("Menu")} onClick={()=>setSidebar(!sidebar)}><Menu size={21}/></button><div className="crumb"><Terminal size={19}/><span>{t("Workspace")}</span><ChevronRight size={14}/><strong>{tab==='impact'?'Change Guard':tab==='crash'?'Crash Lens':project?.name||t("Welcome")}</strong></div><div className="header-actions"><span className="status"><i/>{" "+t("Local only")}</span><button className="icon-btn" title={t("Model settings")} onClick={()=>openSettings('chat')}><Settings2 size={19}/></button>{project&&tab!=='impact'&&tab!=='crash'&&<><button className="icon-btn" title={t("Reindex")} onClick={startRefresh} disabled={!!busy||embedBuilding}><RefreshCw size={18}/></button><button className="icon-btn danger" title={t("Remove index")} onClick={()=>setConfirmDelete(true)} disabled={!!busy||embedBuilding}><Trash2 size={18}/></button></>}</div></header>
   {error&&<div className="error" role="alert"><span>{t(error)}</span>{error==='Project index changed. Search again.'&&<button className="secondary compact" onClick={reloadWorkspace} disabled={!!busy}>{t('Reload snapshot')}</button>}<button onClick={()=>setError('')} aria-label={t("Dismiss error")}><X size={18}/></button></div>}
   {tab==='crash'?<CrashLens projects={projects} selected={selected} onBack={()=>setTab(project?'search':'chat')}/>:tab==='impact'?<ChangeGuard projects={projects} selected={selected} onBack={()=>setTab(project?'search':'chat')}/>:!project?<div className="welcome"><div className="hero-icon"><ScanLine size={48}/></div><div className="eyebrow">{t("YOUR CODE. YOUR MODEL. YOUR MACHINE.")}</div><h1>{t("See your code")}<br/>{t("in a new light.")}</h1><p>{t("Understand repositories, investigate issues and write documentation with local models. Search your sources without a chat model. No subscriptions.")}</p><div className="welcome-actions"><button className="primary" onClick={()=>add('demo','')} disabled={!!busy}><FolderOpen size={19}/>{" "+t("Try sample project")}</button><button className="secondary" onClick={()=>setTab('impact')}><ShieldCheck size={19}/> Change Guard</button><button className="secondary" onClick={()=>setTab('crash')}><AlertTriangle size={19}/> Crash Lens</button><button className="secondary" onClick={openImport} disabled={!!busy}><Plus size={19}/>{" "+t("Import repository")}</button></div>{busy&&<div className="working"><LoaderCircle className="spin" size={18}/>{t(busy)}</div>}<div className="quick-start-steps"><span>1 · {t("Open the demo")}</span><span>2 · {t("Inspect real code")}</span><span>3 · {t("Connect a model if you want")}</span></div><div className="feature-grid">{MODES.map(m=><div key={m.id}><m.icon size={22}/><strong>{t(m.name)}</strong><small>{t(m.desc)}</small></div>)}</div></div>:
   <div className="workspace"><div className="work-column">
     <div className="project-bar"><div><div className="eyebrow">{t("ACTIVE REPOSITORY")}</div><h2>{project.name}</h2><p>{project.needs_reindex?t("Privacy update required"):project.file_count+t(" indexed files")} · {project.kind==='github'?t("GitHub snapshot"):t("Local snapshot")}</p></div>
       {!project.needs_reindex&&<nav className="workspace-tabs" aria-label={t("Workspace view")}><button className={tab==='chat'?'active':''} onClick={()=>setTab('chat')} disabled={!!busy}><MessageSquare size={16}/>{" "+t("Chat")}</button><button className={tab==='search'?'active':''} onClick={()=>setTab('search')} disabled={!!busy}><Search size={16}/>{" "+t("Search")}</button><button className={tab==='overview'?'active':''} onClick={()=>setTab('overview')} disabled={!!busy}><Network size={16}/>{" "+t("Overview")}</button><button className={tab==='atlas'?'active':''} onClick={()=>{setTab('atlas');closeSource()}} disabled={!!busy}><Network size={16}/>{" "+t("Atlas")}</button></nav>}
     </div>
     {project.needs_reindex?<div className="locked-panel"><div className="hero-icon small"><ShieldCheck size={28}/></div><h3>{t("Reindex this repository to unlock it")}</h3><p>{t("This snapshot predates the v0.2 privacy checks. Its contents cannot be searched, viewed or sent to a model until a fresh scan replaces the old index.")}</p><button className="primary" onClick={startRefresh} disabled={!!busy}><RefreshCw size={17}/>{" "+t("Review & reindex")}</button><button className="secondary" onClick={()=>setConfirmDelete(true)} disabled={!!busy}>{t("Remove snapshot")}</button></div>:<>
       <div className="index-bar"><button className="index-status" onClick={()=>openSettings('embedding')}><Layers size={17}/><div><strong>{embedBuilding?t("Building semantic index…"):semanticReady?t("Semantic index ready"):embeddingStatus.state==='error'?t("Semantic index unavailable"):embeddingStatus.state==='cancelled'?t("Semantic index cancelled"):t("Text index ready")}</strong><small>{embedBuilding?embeddingStatus.done+' / '+embeddingStatus.total+t(" ranges"):effectiveEmbedding?t("Semantic retrieval enabled"):t("Text retrieval available · semantic optional")}</small></div><ChevronRight size={15}/></button>
        {embedBuilding?<><progress className="index-progress" aria-label={t("Embedding indexing progress")} value={embeddingStatus.done} max={Math.max(1,embeddingStatus.total)}/><button className="secondary compact" onClick={cancelEmbeddings} disabled={!!busy}><Square size={14}/>{" "+t("Cancel index")}</button></>:semanticReady?<label className="toggle-label"><input type="checkbox" checked={semanticOn} onChange={e=>setSemanticOn(e.target.checked)} disabled={!!busy}/><span>{t("Semantic")}</span></label>:<button className="secondary compact" onClick={()=>openSettings('embedding')}>{t("Set up semantic search")}</button>}
       </div>
       {tab==='atlas'?<Atlas key={project.id+':'+project.revision} project={project} onOpen={open} initialReport={cachedAtlas} onBuilt={result=>{atlasCache.current=result?{pid:project.id,revision:result.revision,report:result}:null}} onReload={reloadWorkspace}/>:tab==='overview'?<div className="overview">
        <div className="overview-head"><h3>{t("Repository overview")}</h3><button className="secondary compact" onClick={exportReview} disabled={!!busy||!report}><Download size={15}/>{t('Export review report')}</button></div><p className="muted text-xs mb-3">{t('Markdown includes static findings and relative locations, not raw code. Inspect before sharing in an issue or PR.')}</p><div className="stats"><div><small>{t("FILES")}</small><strong>{report?.files??'…'}</strong></div><div><small>{t("LINES")}</small><strong>{report?.lines.toLocaleString()??'…'}</strong></div><div><small>{t("STATIC FINDINGS")}</small><strong>{report?.findings_total??'…'}</strong></div></div>
        <h3>{t("Privacy & import report")}</h3>{projectPrivacy&&<PrivacyDetails report={projectPrivacy}/>}
        <h3>{t("File types")}</h3><div className="bars">{Object.entries(report?.languages||{}).map(([k,v])=><div key={k}><span>{k}</span><div><i style={{width:`${v/(report?.files||1)*100}%`}}/></div><b>{v}</b></div>)}</div>
        <h3>{t("Directory structure")}</h3><div className="folders">{Object.entries(report?.folders||{}).map(([k,v])=><div key={k}><FolderOpen size={17}/>{k}<small>{v}{" "+t("files")}</small></div>)}</div>
        <h3>{t("Static Python checks")}</h3><p className="muted text-sm">{t("Heuristics, not a complete security audit. Code is never run.")}</p>{report?.findings.length?report.findings.map((f,i)=><button className="finding" key={i} onClick={()=>open(f.path,f.line)}><span className="badge">{f.severity}</span><strong>{t(f.message)}</strong><small>{f.path}:{f.line}</small></button>):<p className="muted text-sm">{t("No supported static checks flagged.")}</p>}
       </div>:tab==='search'?<div className="search-workspace">
        <div className="search-intro"><div className="hero-icon small"><Search size={26}/></div><div><h3>{t("Search your source")}</h3><p>{t("Find relevant ranges and inspect them without asking a chat model.")+" "}{effectiveEmbedding?t("Semantic queries use your configured local embedding server."):t("Text search is available without model inference.")}</p></div></div>
        <form className="search-form" onSubmit={e=>{e.preventDefault();findCode()}}><div className="file-search"><Search size={18}/><input aria-label={t("Search indexed code")} placeholder={t("Symbol, file name, or question…")} value={searchQuery} onChange={e=>{setSearchQuery(e.target.value);setSearchResult(null)}}/></div><button className="primary" disabled={!!busy||!searchQuery.trim()} type="submit">{busy==='Searching indexed source…'?<LoaderCircle className="spin" size={17}/>:<Search size={17}/>}{" "+t("Search code")}</button></form>
         {project.kind==='demo'&&searchResult?.query==='TaskStore.add'&&!!searchResult.result.sources.length&&<div className="demo-banner"><ShieldCheck size={19}/><div><strong>{t('Your first evidence is ready to explore')}</strong><p>{t('Open the first range to see where TaskFlow adds tasks. No model is needed for this first search.')}</p></div></div>}
        {searchResult?<><div className="search-actions"><button type="button" className="primary" onClick={askFromSearch} disabled={!searchResult.result.sources.length||!!busy}><MessageSquare size={17}/>{" "+t("Use selected in chat (")}{searchKeys.size})</button><button type="button" className="secondary compact" onClick={exportEvidence} disabled={!searchKeys.size||!!busy}><Download size={14}/>{t('Export references')}</button><span>{t("Review context before sending anything to a chat model.")}</span></div><EvidenceList result={searchResult.result} selectedKeys={searchKeys} onSelect={setSearchKeys} onOpen={s=>open(s.path,s.start,s.end,searchResult.result.revision)}/></>:<div className="search-tip"><FileCode2 size={21}/><span>{t("Search for a class, API endpoint, function or natural-language question.")}</span></div>}
       </div>:<>
        <div className="modes">{MODES.map(m=><button disabled={!!busy} key={m.id} className={mode===m.id?'active':''} onClick={()=>chooseMode(m.id,t(m.prompt))}><m.icon size={17}/>{t(m.name)}</button>)}</div>
        {hasPrivacy&&<div className="privacy-strip"><ShieldCheck size={15}/><span>{projectPrivacy.excluded_count||0}{" "+t("excluded entries · screened snapshot")}</span><button onClick={()=>setTab('overview')} disabled={!!busy}>{t("View report")}</button></div>}
        <div className="conversation">
          {messages.length>0&&<div className="conversation-tools"><label className="history-switch"><input type="checkbox" checked={includeHistory} disabled={!!busy} onChange={e=>setIncludeHistory(e.target.checked)}/>{t('Include up to six prior messages')}</label><button onClick={()=>{if(selected!==null)updateMessages(selected,()=>[]);setIncludeHistory(false)}} disabled={!!busy}><Trash2 size={13}/>{" "+t("Clear chat")}</button></div>}
          {messages.length===0&&<div className="chat-empty"><div className="hero-icon small"><MessageSquare size={26}/></div><h3>{t("Ask anything about this codebase")}</h3><p>{t("Answers reference the indexed files and line ranges. Preview sources to review which ranges the local model receives.")}</p><div className="quick-prompts">{['Where is the entry point?','How is data stored?','Explain the main components.'].map(x=><button key={x} onClick={()=>changeQuestion(t(x))}>{t(x)}<ChevronRight size={15}/></button>)}</div><button className="add-link" onClick={()=>setTab('search')}><Search size={16}/>{" "+t("Search code without a chat model")}</button></div>}
          {messages.map(m=><div key={m.id} className={'message '+m.role}><div className="message-label">{m.role==='user'?t("YOU"):'REPOLENS AI'} {m.status==='streaming'&&<LoaderCircle size={13} className="spin"/>}</div>
           <div className="message-text">{m.role==='assistant'&&m.text?<InlineCitations text={m.text} sources={m.sources||[]} onOpen={s=>open(s.path,s.start,s.end,m.revision)}/>:m.text|| (m.status==='streaming'?t("Waiting for local model…"):'')}</div>
           {m.status==='stopped'&&<p className="message-note">{t("Stopped waiting for the local response. The model server may still finish its request.")}</p>}
           {m.status==='failed'&&<p className="message-note">{t("The local response was interrupted. This is a partial answer.")}</p>}
           {m.status==='done'&&m.citationStatus==='valid'&&<div className="citation-check"><Check size={14}/>{" "+t("Citation IDs match supplied sources · claims still need verification")}</div>}
           {m.status==='done'&&m.citationStatus==='none'&&!!m.sources?.length&&<p className="message-note">{t("The model did not include numbered citations. Check the retrieved evidence before relying on this answer.")}</p>}
           {m.warning&&<div className="notice"><AlertTriangle size={15}/><span>{t(m.warning)}</span></div>}
           {!!m.invalidCitations?.length&&<div className="notice citation-warning" role="status"><AlertTriangle size={16}/><div><strong>{t("Invalid citations")}</strong><small>{t("The model cited")+" "}{m.invalidCitations.map(i=>'['+i+']').join(', ')}{" "+t("without a matching supplied source. Verify the answer.")}</small></div></div>}
           {m.role==='assistant'&&m.status==='done'&&<div className="answer-tools"><CopyButton text={m.text} label={t('Copy answer')}/></div>}{m.sources&&<div className="sources"><strong>{t("Retrieved evidence · verify citations in source")}</strong>{m.strategy&&<div className="source-strategy"><StrategyPill strategy={m.strategy}/></div>}{m.sources.map((s,i)=><button key={s.key||i} onClick={()=>open(s.path,s.start,s.end,m.revision)}><FileCode2 size={14}/>[{s.id}] {s.path}:{s.start}–{s.end}</button>)}{!m.sources.length&&<span className="muted text-xs">{t("No source ranges were supplied to the model.")}</span>}{m.mode==='documentation'&&m.status==='done'&&<button className="secondary compact" onClick={()=>download(m.text)}><Download size={15}/>{" "+t("Export Markdown")}</button>}</div>}
          </div>)}
          {!!busy&&!chatAbort.current&&<div className="working"><LoaderCircle className="spin" size={18}/>{t(busy)}</div>}<div ref={end}/>
        </div>
        {context&&<div className="context-preview"><details open><summary><Layers size={15}/><strong>{t("Context preview ·")+" "}{context.selectedKeys.size}{" "+t("of")+" "}{context.result.sources.length}{" "+t("selected")}</strong><span>{t("Click to collapse")}</span></summary><EvidenceList result={context.result} selectedKeys={context.selectedKeys} onSelect={keys=>setContext(old=>old?{...old,selectedKeys:keys}:old)} onOpen={s=>open(s.path,s.start,s.end,context.result.revision)} compact/></details><div className="context-foot"><span>{t(context.selectedKeys.size?'Only checked retrieved excerpts and your prompt will be sent.':'No retrieved evidence selected; your prompt will still be sent.')} {includeHistory?t('Prior messages are enabled.'):t('Prior messages are off.')}</span><button type="button" onClick={()=>setContext(null)}>{t("Use automatic context instead")}</button>{messages.length>0&&<button type="button" onClick={()=>{if(selected!==null)updateMessages(selected,()=>[]);setIncludeHistory(false)}} disabled={!!busy}>{t("Clear earlier chat")}</button>}</div></div>}
        <form className="composer" onSubmit={e=>{e.preventDefault();submit()}}>
          <div className="composer-controls"><button type="button" className="secondary compact" onClick={previewContext} disabled={!!busy||!question.trim()}><ScanSearch size={15}/> {context?t("Refresh context preview"):t("Preview sources")}</button>{!context&&<span>{t("Automatic context unless you preview")}</span>}{context&&<span>{t("Selected context locked to this question")}</span>}</div>
          <div className="input-shell"><textarea aria-label={t("Ask about your code")} placeholder={t("Ask a question about this repository…")} value={question} onChange={e=>changeQuestion(e.target.value)} disabled={!!busy} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submit()}}}/>
           {busy==='Local model is thinking…'?<button type="button" className="send stop-send" aria-label={t("Stop response")} onClick={()=>chatAbort.current?.abort()}><Square size={16}/></button>:<button type="submit" className="send" disabled={!!busy||!question.trim()} aria-label={t("Send")}><ArrowUp size={21}/></button>}
          </div><div className="composer-footer"><button type="button" onClick={()=>openSettings('chat')}><span className={'dot '+(verifiedChat&&models.includes(config.model)?'green':'')}/>{config.model||t("Configure a local model")} <ChevronRight size={12}/></button><span>{effectiveEmbedding?t("Semantic query retrieval"):t("Text query retrieval")} · {t('read-only')} · {t(includeHistory?'History on':'History off')}</span></div>
        </form></>}
     </>}
   </div>
   {file&&<SourceViewer key={file.path+':'+range.join(':')} file={file} range={range} onClose={closeSource}/>}
   </div>}
 </main>
 {importOpen&&<div className="modal-backdrop" onClick={()=>!busy&&closeImport()}><div className={'modal '+(preview?'preview-modal':'')} role="dialog" aria-modal="true" aria-label={reindexTarget?t("Review reindex"):t("Import repository")} onClick={e=>e.stopPropagation()}>
  <div className="modal-head"><h2>{reindexTarget?t("Review reindex"):t("Import repository")}</h2><button className="icon-btn" aria-label={t("Close import dialog")} disabled={!!busy} onClick={closeImport}><X/></button></div>
  <p>{t("RepoLens screens supported text files locally, without executing repository code. Review what will be indexed before confirming.")}</p>
  {error&&<p role="alert" className="error">{t(error)}</p>}
  {reindexTarget?<div className="reindex-location"><strong>{reindexTarget.name}</strong><small>{reindexTarget.source}</small></div>:<>
   <div className="segmented"><button className={kind==='local'?'active':''} onClick={()=>{setKind('local');setSource('');setPreview(null)}} disabled={!!busy}><FolderOpen size={18}/>{" "+t("Local folder")}</button><button className={kind==='github'?'active':''} onClick={()=>{setKind('github');setSource('');setPreview(null)}} disabled={!!busy}><Github size={18}/>{" "+t("Public GitHub")}</button></div>
   <label>{kind==='local'?t("Absolute folder path"):t("Repository URL")}<input value={source} disabled={!!busy} onChange={e=>{setSource(e.target.value);setPreview(null)}} placeholder={kind==='local'?'C:\\Projects\\my-app or /home/me/project':'https://github.com/owner/repo'}/></label>
   <p className="muted text-xs">{kind==='local'?t("Type a path on the computer running RepoLens."):t("Downloads the default branch archive from GitHub; no source is uploaded.")}</p>
   {kind==='local'&&<details className="path-help"><summary>{t('How do I copy a folder path?')}</summary><p>{t('Windows: right-click the folder and choose Copy as path. macOS: select the folder in Finder, then press Option + Command + C. Linux: copy the absolute path from your file manager. Paste it above.')}</p></details>}
  </>}
  {preview?<><div className="preview-summary"><div><strong>{preview.file_count}</strong><small>{t("Files eligible")}</small></div><div><strong>{preview.excluded_count||0}</strong><small>{t("Excluded entries")}</small></div></div>
   <details className="preview-files" open={preview.file_count<=8}><summary>{t("Eligible files ·")+" "}{preview.files.length}{preview.file_count>preview.files.length?t(" shown"):''}</summary><ul>{preview.files.map(f=><li key={f.path}><code>{f.path}</code><span>{f.lines}{" "+t("lines")}</span></li>)}</ul></details>
   <PrivacyDetails report={preview}/>
   <div className="notice"><ShieldCheck size={17}/><span>{reindexTarget?t("Reindexing replaces the local snapshot; existing semantic embeddings may need rebuilding."):t("Only eligible files will be indexed. No embedding or chat model is called by import.")}{" "+t("If files change after preview, scan again.")}</span></div>
   <div className="preview-action-bar"><button className="primary wide" onClick={()=>reindexTarget?confirmRefresh():add(kind,source,preview.preview_key)} disabled={!!busy||preview.file_count===0}><ScanLine size={19}/>{t(busy)||(reindexTarget?t("Confirm & reindex"):t("Confirm & index"))}</button>
   <button className="add-link" disabled={!!busy} onClick={()=>scanPreview(importType,importSource)}><RefreshCw size={15}/>{" "+t("Scan again")}</button></div>
  </>:<button className="primary wide" onClick={()=>scanPreview(importType,importSource)} disabled={!!busy||(!reindexTarget&&!source.trim())}>{busy?<LoaderCircle className="spin" size={18}/>:<ShieldCheck size={19}/>} {t(busy||'Preview files & exclusions')}</button>}
  {!reindexTarget&&<button className="add-link" disabled={!!busy} onClick={()=>add('demo','')}>{t("Try built-in demo instead")}</button>}
 </div></div>}
 {settings&&<div className="modal-backdrop" onClick={()=>!busy&&setSettings(false)}><div className="modal model-modal" role="dialog" aria-modal="true" aria-label={t("Local model settings")} onClick={e=>e.stopPropagation()}>
  <div className="modal-head"><h2>{t("Local model settings")}</h2><button className="icon-btn" aria-label={t("Close model settings")} onClick={()=>setSettings(false)}><X/></button></div>
  <div className="segmented settings-tabs"><button className={settingsTab==='chat'?'active':''} onClick={()=>setSettingsTab('chat')} disabled={!!busy}><MessageSquare size={17}/>{" "+t("Chat model")}</button><button className={settingsTab==='embedding'?'active':''} onClick={()=>setSettingsTab('embedding')} disabled={!!busy}><Layers size={17}/>{" "+t("Semantic index")}</button></div>
  {error&&<p role="alert" className="error">{t(error)}</p>}
  <div className="model-discovery"><button type="button" className="secondary wide" disabled={!!busy||(settingsTab==='embedding'&&embedBuilding)} onClick={detectServers}><Search size={17}/>{t('Detect local servers')}</button>
   <p className="muted text-xs">{t('Checks the default Ollama and LM Studio ports on this machine. No code, prompts or downloads.')} {t('Choose a model that supports the selected task; listing a model does not verify its capabilities.')}</p>
   {detected&&<div className="detected-servers">{detected.map(server=><div key={server.endpoint} className="detected-server"><strong>{server.provider==='ollama'?'Ollama':'LM Studio / OpenAI-compatible'}</strong><small>{server.endpoint} · {t(server.reachable?'Connected':'Not detected')}</small>{server.reachable&&(server.models.length?<div className="detected-models">{server.models.map(model=><button type="button" className="secondary compact" key={model} disabled={!!busy||(settingsTab==='embedding'&&embedBuilding)} onClick={()=>chooseDetected(server,model)}>{model}</button>)}</div>:<p className="muted text-xs">{t('No local models listed. Load or install one in your model server.')}</p>)}</div>)}</div>}
  </div>
  {settingsTab==='chat'?<>
   <p>{t("Connect a chat inference server running on this same machine. No API billing required.")}</p>
   <label>{t("Provider")}<select value={config.provider} onChange={e=>{const provider=e.target.value as Config['provider'];setModels([]);setConfig({provider,endpoint:endpointFor(provider),model:''})}} disabled={!!busy}><option value="ollama">Ollama</option><option value="openai">LM Studio / OpenAI-compatible</option></select></label>
   <label>{t("Server URL")}<input value={config.endpoint} onChange={e=>setConfig({...config,endpoint:e.target.value})} disabled={!!busy}/></label>
   <button className="secondary wide" disabled={!!busy} onClick={()=>discover('chat')}><RefreshCw size={17}/> {busy==='Checking local server…'?t(busy):t("Test connection & list models")}</button>
   {verifiedChat&&modelStatus&&<div className="connected"><Check size={16}/>{modelCountLabel(modelStatus.count)}</div>}
   <label>{t("Model ID")}<input list="model-list" value={config.model} onChange={e=>setConfig({...config,model:e.target.value})} placeholder="qwen2.5-coder:7b" disabled={!!busy}/><datalist id="model-list">{(verifiedChat?models:[]).map(m=><option key={m} value={m}/>)}</datalist></label>
  </>:<>
   <p>{t("Semantic search uses a separate, optional local embedding model for finding related meanings across languages. Text search remains available without it.")}</p>
   <label>{t("Embedding backend")}<select value={embeddingConfig.provider} disabled={!!busy||embedBuilding} onChange={e=>{const provider=e.target.value as Config['provider'];setEmbeddingModels([]);setSemanticOn(false);setEmbeddingConfig({provider,endpoint:endpointFor(provider),model:''})}}><option value="ollama">Ollama</option><option value="openai">OpenAI-compatible</option></select></label>
   <label>{t("Embedding endpoint")}<input value={embeddingConfig.endpoint} disabled={!!busy||embedBuilding} onChange={e=>{setSemanticOn(false);setEmbeddingConfig({...embeddingConfig,endpoint:e.target.value})}}/></label>
   <button className="secondary wide" disabled={!!busy||embedBuilding} onClick={()=>discover('embedding')}><RefreshCw size={17}/> {busy==='Checking local server…'?t(busy):t("List local embedding models")}</button>
   {verifiedEmbedding&&embeddingModelStatus&&<div className="connected"><Check size={16}/>{modelCountLabel(embeddingModelStatus.count)}</div>}
   <label>{t("Embedding model name")}<input list="embedding-list" value={embeddingConfig.model} disabled={!!busy||embedBuilding} onChange={e=>{setSemanticOn(false);setEmbeddingConfig({...embeddingConfig,model:e.target.value})}} placeholder="qwen3-embedding:0.6b"/><datalist id="embedding-list">{(verifiedEmbedding?embeddingModels:[]).map(m=><option key={m} value={m}/>)}</datalist></label>
   <div className="notice"><ShieldCheck size={18}/><span>{t("Building the semantic index explicitly sends screened source ranges to the configured same-machine embedding server. Configure only models that support embeddings. Subsequent queries may use the local embedding model.")}</span></div>
   <div className="semantic-controls"><div className="semantic-state"><strong>{project?.name||t("Select a repository first")}</strong><span>{embedBuilding?t("Building · ")+embeddingStatus.done+t(" of ")+embeddingStatus.total:semanticReady?t("Ready · ")+embeddingStatus.total+t(" ranges"):embeddingStatus.state==='error'?t("Error"):embeddingStatus.state==='cancelled'?t("Cancelled"):t("Not built for this model")}</span></div>
    {embedBuilding&&<progress className="index-progress" aria-label={t("Local embedding index progress")} value={embeddingStatus.done} max={Math.max(1,embeddingStatus.total)}/>}
    {embeddingStatus.error&&<p className="notice" role="status"><AlertTriangle size={16}/><span>{embeddingStatus.error}</span></p>}
    {embedBuilding?<button className="secondary wide" onClick={cancelEmbeddings} disabled={!!busy}><Square size={15}/>{" "+t("Cancel semantic index")}</button>:<button className="secondary wide" onClick={buildEmbeddings} disabled={!!busy||!embeddingConfig.model.trim()||selected===null||!!project?.needs_reindex}><Layers size={17}/>{semanticReady?t("Build semantic index again"):t("Build semantic index")}</button>}
    {semanticReady&&<label className="toggle-label"><input type="checkbox" checked={semanticOn} disabled={!!busy} onChange={e=>setSemanticOn(e.target.checked)}/>{" "+t("Use semantic retrieval in searches and chats")}</label>}
   </div>
  </>}
  <button className="primary wide" onClick={()=>setSettings(false)}>{t("Done")}</button><p className="muted text-xs">{t("Loopback addresses only. Make sure your configured local servers do not forward prompts or source code to cloud services.")}</p>
 </div></div>}
 {confirmDelete&&<div className="modal-backdrop"><div className="modal" role="dialog" aria-modal="true" aria-label={t("Remove index")}><h2>{t("Remove this index?")}</h2><p>{t("This deletes the local snapshot and its evidence index from RepoLens. Your original repository is not changed.")}</p><div className="welcome-actions"><button className="secondary" onClick={()=>setConfirmDelete(false)}>{t("Cancel")}</button><button className="primary" disabled={!!busy} onClick={remove}>{t("Remove")}</button></div></div></div>}
 </div>
}
function Root(){
 const [language,setLanguage]=useState<Language>(()=>localStorage.getItem('repolens-language')==='ru'?'ru':'en');
 useEffect(()=>{const toggle=()=>setLanguage(l=>l==='en'?'ru':'en');window.addEventListener('repolens-language',toggle);return()=>window.removeEventListener('repolens-language',toggle)},[]);
 useEffect(()=>{document.documentElement.lang=language;localStorage.setItem('repolens-language',language)},[language]);
 return <LanguageContext.Provider value={language}><App/></LanguageContext.Provider>
}
createRoot(document.getElementById('root')!).render(<Root/>);
