import {useState} from 'react';
import {api,Incident,User,label} from './api';
import {AssistantRun} from './AIReportForm';
import {GroundedAssessment} from './GroundedAssessment';
import {ActionForm,Field,ResourceState,Result,WorkAssignmentFields,useResource} from './OperationUI';
const stageLabels:Record<string,string>={assessment:'Evidence assessment',plan:'Action planning',agent_review:'Independent review',duplicate_candidates:'Nearby duplicate check'};
export function visiblePlanRuns(runs:AssistantRun[]):AssistantRun[]{
 const [latest,...previous]=runs;
 if(!latest)return [];
 if(latest.result.plan)return [latest];
 const saved=previous.find(run=>run.result.plan);
 return saved?[latest,saved]:[latest];
}

function StaffEvidenceReview({run,incident}:{run:AssistantRun;incident:Incident}){
 const findings=run.result.staff_evidence_review;
 const matches=run.result.duplicate_candidates;
 if(!findings&&!matches)return null;
 return <section className="op-card" aria-label="Staff evidence review">
  <h3>Staff evidence review</h3>
  <p>{findings?"AI flagged these items for staff to verify.":"The local duplicate check is available while the evidence review is pending."}</p>
  {findings&&<>
   <h4>Missing evidence</h4>
   {findings.missing_evidence.length?<ul>{findings.missing_evidence.map((item,index)=><li key={index}>{item}</li>)}</ul>:<p>No gaps flagged in the available evidence.</p>}
   <h4>Conflicting or omitted details</h4>
   {findings.conflicting_details.length?<ul>{findings.conflicting_details.map((item,index)=><li key={index}>{item.detail}<br/><small>Compared: {item.sources.join(', ')}</small></li>)}</ul>:<p>No conflicting or omitted details flagged.</p>}
  </>}
  {matches&&<>
   <h4>Possible duplicate reports</h4>
   {matches.length?<ul>{matches.map(match=><li key={match.incident_id}>
    <a href={'#/app/incidents/'+match.incident_id}>Review nearby report</a> · {match.distance_m} m away
    {match.reason&&<p>{match.reason}</p>}
   </li>)}</ul>:<p>{incident.latitude==null?'Nearby duplicate checking is unavailable until a location pin is confirmed.':'No close semantic matches among checked nearby reports.'}</p>}
  </>}
 </section>;
}

export function AIAssistantPanel({incident,user,onChanged}:{incident:Incident;user:User;onChanged:(item:Incident)=>void}){
 const records=useResource<AssistantRun[]>('/incidents/'+incident.id+'/ai-assistance'),[error,setError]=useState('');const staff=user.role!=='citizen';
 function refresh(){records.reload();api<Incident>('/incidents/'+incident.id).then(onChanged).catch(e=>setError(e.message));}
 return <section className="surface detail-section ai-assistant-panel"><span className="source-label">CivicLens AI copilot</span><h2>From evidence to an action plan.</h2><p>AI drafts the response. Staff check the evidence, approve the plan and authorize work before assignment.</p><ResourceState {...records}/>{records.data&&visiblePlanRuns(records.data).map(run=><article className="op-card" key={run.id+':'+run.version}><div className="section-heading"><h3>{run.status==='awaiting_review'?(run.result.demo_only?'Simulation ready for review':'AI plan ready for review'):label(run.status)}</h3><small>{run.incident_version!==incident.version&&run.status==='awaiting_review'?'Incident changed — generate a fresh plan':''}</small></div>{run.status==='running'&&<p role="status">{stageLabels[run.result.stage||'']||'Preparing AI workflow'}. {run.result.review_retry_wait_seconds?'Waiting briefly before retrying the reviewer.':'Refresh to check progress.'}</p>}{run.status==='failed'&&<p className="error">{run.result.stage&&stageLabels[run.result.stage]+': '}{label(run.error_code||'AI generation failed')}. Your report remains saved. {run.result.retry_after_seconds!=null&&'Provider cooldown at failure: '+run.result.retry_after_seconds+' seconds. '}Try again below to resume completed stages when possible.</p>}{staff&&!run.result.plan&&<StaffEvidenceReview run={run} incident={incident}/>} {run.result.plan&&<><p>{run.result.plan.summary}</p><div className="op-grid"><div><h3>Suggested next steps</h3><ol>{run.result.plan.checklist.map((item,index)=><li key={index}>{item}</li>)}</ol></div><div><h3>Draft citizen update</h3><p>{run.result.plan.citizen_update}</p><small>Generated at this review stage. Not sent automatically; verify against current status before sharing.</small></div></div>{!run.result.demo_only&&<><h3>Evidence and guidance</h3>{run.result.assessment?<GroundedAssessment assessment={run.result.assessment}/>:<p>No grounded assessment is available. {run.result.grounding_reason} This plan is limited to inspection and information gathering.</p>}</>}{run.result.agent_review&&<><h3>Independent AI review</h3><p>{run.result.agent_review.supported&&!run.result.agent_review.concerns.length?'The reviewer found no issues that block staff review.':'The reviewer flagged this plan. Approval is unavailable.'}</p><Result value={run.result.agent_review.concerns}/></>}{staff&&<StaffEvidenceReview run={run} incident={incident}/>}<h3>Limitations to review</h3><Result value={run.result.plan.limitations}/>{staff&&run.status==='awaiting_review'&&<div className="op-grid">{run.result.approval_available&&<ActionForm title="Approve plan & triage report" onSuccess={refresh} submit={d=>({path:'/ai/assistance/'+run.id+'/approve',body:{version:run.version,reason:d.get('reason')}})}><p>This applies any cited classification and assessment, and moves a submitted report to triaged. It does not assign work.</p><Field name="reason" title="Review note" minLength={3} maxLength={1000}/><label className="op-check"><input type="checkbox" required/>I reviewed the evidence, citations, uncertainties and proposed tasks.</label></ActionForm>}<ActionForm title="Reject AI plan" onSuccess={records.reload} submit={d=>({path:'/ai/assistance/'+run.id+'/reject',body:{version:run.version,reason:d.get('reason')}})}><Field name="reason" title="Reason for rejection" minLength={3} maxLength={1000}/></ActionForm></div>}{staff&&run.status==='approved'&&!run.result.demo_only&&!run.result.work_order_id&&<details open><summary>Review the generated maintenance draft</summary><ActionForm title="Create work order from this draft" onSuccess={refresh} submit={d=>({path:'/ai/assistance/'+run.id+'/work-order',body:{title:d.get('title'),instructions:d.get('instructions'),assignee_id:d.get('assignee_id')||null,assignment_category:d.get('assignment_category')||null}})}><Field name="title" title="Work order title" defaultValue={run.result.plan.work_order_title} minLength={3} maxLength={160}/><Field name="instructions" title="Task instructions — edit before assigning" type="textarea" defaultValue={run.result.plan.checklist.map((item,index)=>`${index+1}. ${item}`).join('\n')} minLength={5} maxLength={10000}/><WorkAssignmentFields category={incident.category}/><label className="op-check"><input type="checkbox" required/>I approve creating this work order with the assignment option above.</label></ActionForm></details>}{run.result.work_order_id&&<a className="button button-outline" href={'#/app/maintenance?incident='+incident.id}>Open generated maintenance work →</a>}</>}</article>)}{records.data&&!records.data.length&&<p>No AI plan yet. Generate a source-grounded assessment, action checklist, maintenance draft and citizen update together.</p>}<button className="button button-outline" onClick={refresh}>Refresh AI plan</button><details className="op-card" open={records.data?.length===0}><summary>{records.data?.length?records.data[0]?.status==='failed'?'Retry AI workflow':'Generate a fresh AI plan':'Generate an AI action plan'}</summary><ActionForm keyed title="Generate assessment & action plan" onSuccess={records.reload} submit={d=>({path:'/incidents/'+incident.id+'/ai-assist',body:{version:incident.version,jurisdiction:d.get('jurisdiction'),allow_external_processing:d.get('consent')==='on'}})}><Field name="jurisdiction" title="Guidance jurisdiction" defaultValue="Pakistan" minLength={2} maxLength={120}/><label className="op-check"><input type="checkbox" name="consent" required/>Allow the configured AI provider (Groq or Google Gemini, depending on setup) to analyse this report and its voice transcript, photo analysis, and other evidence details to generate its assessment and response plan.</label></ActionForm></details>{error&&<p className="error" role="alert">{error}</p>}</section>;
}
