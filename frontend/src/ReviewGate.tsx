import React,{useState} from 'react';
import {AlertTriangle,Download,ShieldCheck,ArrowRight} from 'lucide-react';
import {CopyButton} from './Workspace';
import {useLanguage} from './i18n';

export type GateProfile='standard'|'strict';
type GateRule={
 id:string;label:string;count:number;active:boolean;
 status:'review-needed'|'advisory'|'not-detected';
};
export type GateReport={
 schema_version:number;version:string;profile:GateProfile;
 status:'review-needed'|'no-threshold-exceeded';rules:GateRule[];
 scope:{before_files:number;after_files:number;before_excluded_entries:number;after_excluded_entries:number;changed_files:number;current_test_candidates:number};
 repository_code_executed:false;runtime_or_merge_safety_established:false;
};
const descriptions:Record<string,string>={
 'call-binding':'Inspect the candidate caller and declaration in Impact map.',
 'syntax-regression':'Inspect newly rejected files; fix syntax and compare again.',
 'unknown-impact':'Review unsupported, skipped or dynamic changes manually.',
 'partial-analysis':'Compare a smaller change if analysis or detail limits were reached.',
 'scope-changed':'Review the before and after import exclusions.',
 'scope-uncertain':'Some exclusions cannot be matched reliably; inspect scope manually.',
 'test-candidate-gap':'Choose relevant tests manually. No current candidate was found.',
 'empty-snapshot':'Check the selected folders and import rules before relying on the result.',
};

export default function ReviewGate({reports,syntax,onMap,onChanges,onTests}:{reports:Record<GateProfile,GateReport>;syntax:{path:string;line:number|null}[];onMap:()=>void;onChanges:()=>void;onTests:()=>void}){
 const {t}=useLanguage();
 const [profile,setProfile]=useState<GateProfile>('standard');
 const report=reports[profile];
 const flagged=report.rules.filter(r=>r.status==='review-needed').length;
 const active=report.rules.filter(r=>r.active).length;
 const command='python -m repolens gate BEFORE AFTER --profile '+profile+' --format json --enforce';
 function download(){
  const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)+'\n'],{type:'application/json'}));
  const link=document.createElement('a');link.href=url;link.download='repolens-review-gate.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),500);
 }
 return <section className="cg-card cg-review-gate">
  <div className="cg-section-head">
   <div><h3>{t('Review Gate')}</h3><p>{t('Preview a maintainer policy using the captured comparison. No merge is approved or blocked by this UI.')}</p></div>
   <div className="cg-side-choice" role="group" aria-label={t('Review policy')}>
    {(['standard','strict'] as const).map(p=><button type="button" aria-pressed={p===profile} key={p} className={p===profile?'active':''} onClick={()=>setProfile(p)}>{t(p==='standard'?'Standard policy':'Strict policy')}</button>)}
   </div>
  </div>
  <div role="status" className={'cg-gate-status '+(flagged?'cg-gate-warn':'')}>
   {flagged?<AlertTriangle size={23}/>:<ShieldCheck size={23}/>}
   <div><strong>{t(flagged?'Review needed':'No policy threshold exceeded')}{flagged?' · '+t('Active rules triggered')+': '+flagged:''}</strong><p>{t('Runtime safety and test coverage are not established. No repository code or tests were run.')}</p></div>
  </div>
  <div className="cg-gate-summary"><span>{t('Screened files')}: {report.scope.before_files} → {report.scope.after_files}</span><span>{t('Excluded entries')}: {report.scope.before_excluded_entries} → {report.scope.after_excluded_entries}</span><span>{t('Current test candidates')}: {report.scope.current_test_candidates}</span><span>{t('Active rules')}: {active}/{report.rules.length}</span></div>
  <div className="cg-gate-rules">{report.rules.map(rule=><div className="cg-gate-rule" key={rule.id}>
   <div><b>{t(rule.label)} <span className="cg-gate-rule-mode">{t(rule.active?'Active rule':'Advisory only')}</span></b><small>{t(rule.count?descriptions[rule.id]:'No signal detected by this bounded check.')}</small></div>
   <strong className={rule.count?'cg-gate-count cg-gate-count-warn':'cg-gate-count'}>{rule.count}</strong>
   <span className={'cg-badge '+(rule.count?'cg-candidate':'')}>{t(rule.status==='review-needed'?'Review needed':rule.status==='advisory'?'Advisory signal':'Not detected')}</span>
   {rule.count>0&&rule.id==='call-binding'&&<button type="button" className="secondary compact" onClick={onMap}>{t('Impact map')} <ArrowRight size={13}/></button>}
   {rule.count>0&&rule.id==='syntax-regression'&&<button type="button" className="secondary compact" onClick={onChanges}>{t('Changes')} <ArrowRight size={13}/></button>}
   {rule.count>0&&rule.id==='test-candidate-gap'&&<button type="button" className="secondary compact" onClick={onTests}>{t('Test plan')} <ArrowRight size={13}/></button>}
  </div>)}</div>
  {syntax.length>0&&<div className="cg-gate-syntax"><h4>{t('Newly detected parser syntax errors')}</h4>{syntax.map(item=><div key={item.path}><code>{item.path}{item.line!==null?':'+item.line:''}</code></div>)}<p>{t('Locations are local only and are omitted from the count-only export.')}</p></div>}
  <div className="cg-gate-export">
   <div><h4>{t('Use in local CI')}</h4><p>{t('Replace BEFORE and AFTER with trusted snapshot directories. Enforcement is opt-in; exit 1 means a policy threshold was exceeded, not a proven defect.')}</p></div>
   <div className="cg-gate-command"><code>{command}</code><CopyButton text={command} label={t('Copy command')}/></div>
   <button type="button" className="secondary" onClick={download}><Download size={17}/>{t('Export count-only JSON')}</button>
   <p>{t('The export omits source, paths, names and fingerprints. Counts can still reveal project size; review before sharing.')}</p>
  </div>
 </section>;
}
