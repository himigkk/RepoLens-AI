export type Provider='ollama'|'openai';
export type Config={provider:Provider;endpoint:string;model:string};
export type Mode='chat'|'architecture'|'review'|'documentation';
export type ProjectKind='local'|'github'|'demo';
export type IndexedFile={path:string;lines:number};
export type FullFile=IndexedFile&{content:string};
export type Excluded={path:string;reason:string};
export type PrivacyReport={excluded_count?:number;excluded?:Excluded[];warnings?:string[]};
export type Project=PrivacyReport&{id:number;name:string;kind:ProjectKind;source:string;file_count:number;revision?:string;needs_reindex?:boolean};
export type Preview=PrivacyReport&{file_count:number;files:IndexedFile[];preview_key:string};
export type Source={id:number;path:string;start:number;end:number;excerpt?:string;key?:string};
export type Strategy='lexical'|'semantic'|'hybrid'|'selected'|'none';
export type CitationStatus='valid'|'invalid'|'none';
export type SearchResult={sources:Source[];strategy:Strategy;warning?:string;revision?:string};
export type EmbeddingStatus={state:'idle'|'building'|'ready'|'error'|'cancelled';done:number;total:number;model?:string;error?:string};
export type HistoryEntry={role:'user'|'assistant';content:string};
export type ChatResult={answer:string;sources:Source[];invalid_citations?:number[];citation_status?:CitationStatus;strategy?:Strategy;warning?:string;revision?:string};
export type ChatEvent=
  |{type:'sources';sources:Source[];strategy:Strategy;warning?:string;revision?:string}
  |{type:'delta';text:string}
  |{type:'done';invalid_citations?:number[];citation_status?:CitationStatus}
  |{type:'error';detail:string};
export const defaults:Config={provider:'ollama',endpoint:'http://127.0.0.1:11434',model:''};
export const idleStatus:EmbeddingStatus={state:'idle',done:0,total:0};
export function getConfig(key:string):Config {
  try {
    const saved=JSON.parse(localStorage.getItem(key)||'{}');
    return {...defaults,...saved};
  } catch {return {...defaults};}
}
export class ApiError extends Error {
  status:number;
  constructor(message:string,status:number){super(message);this.name='ApiError';this.status=status;}
}
async function errorFor(response:Response) {
  const d=await response.json().catch(()=>({detail:response.statusText||'Request failed'}));
  return new ApiError(typeof d.detail==='string'?d.detail:JSON.stringify(d.detail),response.status);
}
function options(method:string,body?:unknown,signal?:AbortSignal):RequestInit {
  return {method,headers:{'Content-Type':'application/json','X-RepoLens-Client':'1'},body:body===undefined?undefined:JSON.stringify(body),signal};
}
export async function api<T>(url:string,method='GET',body?:unknown,signal?:AbortSignal):Promise<T> {
  const response=await fetch('/api'+url,options(method,body,signal));
  if(!response.ok)throw await errorFor(response);
  return response.status===204?undefined as T:response.json();
}
export async function chatStream(pid:number,body:unknown,signal:AbortSignal,onEvent:(event:ChatEvent)=>void) {
  const response=await fetch('/api/projects/'+pid+'/chat/stream',options('POST',body,signal));
  if(response.status===404||response.status===405){
    const r=await api<ChatResult>('/projects/'+pid+'/chat','POST',body,signal);
    onEvent({type:'sources',sources:r.sources,strategy:r.strategy||'lexical',warning:r.warning,revision:r.revision});
    onEvent({type:'delta',text:r.answer});
    onEvent({type:'done',invalid_citations:r.invalid_citations,citation_status:r.citation_status});
    return;
  }
  if(!response.ok)throw await errorFor(response);
  if(response.headers.get('content-type')?.includes('application/json')){
    const r=await response.json() as ChatResult;
    onEvent({type:'sources',sources:r.sources,strategy:r.strategy||'lexical',warning:r.warning,revision:r.revision});
    onEvent({type:'delta',text:r.answer});
    onEvent({type:'done',invalid_citations:r.invalid_citations,citation_status:r.citation_status});
    return;
  }
  if(!response.body)throw new Error('The local server did not return a stream.');
  const reader=response.body.getReader();
  const decoder=new TextDecoder();
  let buffer='',doneEvent=false;
  const consume=(line:string)=>{
    const trimmed=line.trim();
    if(!trimmed)return;
    const event=JSON.parse(trimmed) as ChatEvent;
    if(event.type==='error')throw new Error(event.detail||'Local generation failed.');
    if(event.type==='done')doneEvent=true;
    onEvent(event);
  };
  try{
    while(true){
      const packet=await reader.read();
      if(packet.done)break;
      buffer+=decoder.decode(packet.value,{stream:true});
      const lines=buffer.split('\n');buffer=lines.pop()||'';
      lines.forEach(consume);
    }
    buffer+=decoder.decode();
    if(buffer.trim())consume(buffer);
    if(!doneEvent)throw new Error('The local model stream ended unexpectedly.');
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
}
export const describeStrategy=(strategy?:Strategy)=>strategy==='semantic'?'Semantic search':strategy==='hybrid'?'Hybrid search':strategy==='selected'?'Selected context':strategy==='none'?'No matching evidence':'Text search';
export function statusUrl(pid:number,config:Config){
  const suffix=config.model.trim()?'?'+new URLSearchParams({provider:config.provider,endpoint:config.endpoint,model:config.model}).toString():'';
  return '/projects/'+pid+'/embeddings'+suffix;
}
