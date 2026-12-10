import {AdminTools,AssignmentProfiles,StaffInvitations} from './AdminTools';
import {GuidanceDiscovery} from './GuidanceDiscovery';
import {GroundedAssessment,isGroundedAssessment} from './GroundedAssessment';
import {type ReactNode,useState} from 'react';
import {User,label,date,aiFailureMessage} from './api';
import {ActionForm,Consent,Field,Pager,ResourceState,Result,Review,useResource} from './OperationUI';
import {localToUTC} from './operations';
type Document={id:string;title:string;source_url:string;revision:string;jurisdiction:string;category?:string;publisher?:string;page?:number;active:boolean;index_status:string};
type Analytics={weekly:Record<string,number>;monthly:Record<string,number>;since:string;until:string;total:number;by_source:Record<string,number>;by_status:Record<string,number>;by_category:Record<string,number>;daily:{date:string;count:number}[];severity_by_category:{category:string;priority:string;count:number}[];severity_daily:{date:string;priority:string;count:number}[];resolution_daily:{date:string;count:number}[];average_first_resolution_hours:number|null;resolution_sample:number;priority_high:number;recurring_coordinate_cells:{south:number;west:number;count:number}[]};
function AnalyticsSummary({data}:{data:Analytics}){return <><p className="muted">{date(data.since)} – {date(data.until)} · observations recorded in this period</p><div className="analytics-total"><strong>{data.total}</strong><span>Total observations</span></div>{[['By status',data.by_status],['By category',data.by_category],['By source',data.by_source]].map(([title,counts])=><div key={String(title)} className="analytics-group"><h3>{String(title)}</h3>{Object.entries(counts).map(([name,count])=><div className="analytics-row" key={name}><span>{label(name)}</span><meter min="0" max={Math.max(1,data.total)} value={count} aria-label={label(name)}/><strong>{count}</strong></div>)}{!Object.keys(counts).length&&<p className="muted">No activity in this period.</p>}</div>)}</>;}
export type Generation<T=unknown>={id:string;status:string;version:number;result?:T|null;output?:unknown;error_code?:string;review_note?:string;provider:string;model:string};
export function GenerationCard({item,reviewPath,reload,children}:{item:Generation;reviewPath:string;reload:()=>void;children?:ReactNode}){return <article className="op-card"><div className="section-heading"><h3>{label(item.status)}</h3></div>{item.error_code&&<p className="error">{aiFailureMessage(item.error_code)}</p>}{children??(isGroundedAssessment(item.result)?<GroundedAssessment assessment={item.result}/>:<Result value={item.result??item.output}/>)}{item.review_note&&<p>Review note: {item.review_note}</p>}{item.status==='awaiting_review'&&<Review path={reviewPath} version={item.version} onSuccess={reload}/>}</article>;}
export function Knowledge({user}:{user:User}){
 const [offset,setOffset]=useState(0);const records=useResource<Document[]>('/knowledge/documents?limit=20&offset='+offset);
 return <><div className="workspace-heading"><div><h1>Ground decisions in evidence.</h1><p>Find and manage official guidance for staff reviews.</p></div></div>{user.role==='admin'&&<GuidanceDiscovery onLibraryChanged={records.reload}/>}{user.role==='admin'&&<details className="surface detail-section"><summary>Add a source document</summary><p>Paste the official guidance you want to add and link to the original document.</p><ActionForm title="Save source" onSuccess={records.reload} submit={d=>({path:'/knowledge/documents',body:Object.fromEntries([...d.entries()].filter(([,value])=>value!==''))})}><Field name="title" title="Document title" minLength={3} maxLength={200}/><Field name="source_url" title="Official source URL" type="url" maxLength={1000}/><Field name="jurisdiction" title="Area covered by this source" minLength={2} maxLength={120}/><Field name="revision" title="Revision or publication date" maxLength={120}/><Field name="publisher" title="Source publisher" maxLength={200} required={false}/><Field name="page" title="PDF page number" type="number" min={1} required={false}/><Field name="category" title="Infrastructure category"><select name="category"><option value="">General guidance</option>{['roads','drainage','waste','lighting','other'].map(value=><option key={value} value={value}>{label(value)}</option>)}</select></Field><Field name="text" title="Source text" type="textarea" minLength={100} maxLength={40000}/></ActionForm></details>}<section className="surface detail-section"><h2>Knowledge library</h2><ResourceState {...records}/>{records.data?.map(item=><article className="op-card" key={item.id}><h3>{item.title}</h3><p>{[item.jurisdiction,item.publisher,item.category,item.page?'PDF page '+item.page:null,item.revision].filter(Boolean).join(' · ')} · {label(item.index_status)} · {item.active?'Active':'Inactive'}</p><a href={item.source_url} target="_blank" rel="noreferrer">View original source ↗</a>{user.role==='admin'&&item.active&&<ActionForm title="Make available to AI" onSuccess={records.reload} submit={()=>({path:'/knowledge/documents/'+item.id+'/index',body:{}})}><p>Use the latest saved version of this source in future AI assessments.</p></ActionForm>}{user.role==='admin'&&item.active&&<ActionForm title="Deactivate source" onSuccess={records.reload} submit={()=>({path:'/knowledge/documents/'+item.id+'/deactivate',body:{}})}><label className="op-check"><input type="checkbox" required/>Remove this source from future assessments and approvals. Its record stays in the library.</label></ActionForm>}</article>)}{records.data&&!records.data.length&&<p>No sources have been added. An administrator can add official guidance above.</p>}<Pager offset={offset} count={records.data?.length||0} onChange={setOffset}/></section></>;
}
type AdministrativeReport={
 summary:string;
 findings:{metric:string;value:number;interpretation:string}[];
 recommendations:string[];
 limitations:string[];
};

function AdministrativeReportBody({report}:{report:AdministrativeReport}){
 const metricLabel=(metric:string)=>{
  const [group,status]=metric.split('.');
  const name=label(group);
  const title=name.charAt(0).toUpperCase()+name.slice(1);
  return status==='total'?`Total ${name}`:status?`${title} ${label(status)}`:title;
 };
 return <>
  <h4>Summary</h4><p>{report.summary}</p>
  <h4>Findings</h4>
  <dl className="op-result">{report.findings.map((finding,index)=><div key={index}>
   <dt>{metricLabel(finding.metric)}</dt>
   <dd><strong>{finding.value}</strong><p>{finding.interpretation}</p></dd>
  </div>)}</dl>
  {report.recommendations.length>0&&<><h4>Recommendations</h4><Result value={report.recommendations}/></>}
  <h4>Limitations</h4><Result value={report.limitations}/>
 </>;
}

export function Intelligence(){
 const [filters,setFilters]=useState('');const [offset,setOffset]=useState(0);const records=useResource<Generation<AdministrativeReport>[]>('/administration/reports?limit=20&offset='+offset),analytics=useResource<Analytics>('/analytics/summary'+filters),evaluation=useResource<Record<string,unknown>>('/administration/evaluation');
 return <><div className="workspace-heading"><div><h1>The wider picture.</h1><p>Real activity, transparent recommendations, and human review.</p></div></div><div className="op-grid"><section className="surface detail-section"><h2>Complaint analytics</h2><form className="op-form" onSubmit={event=>{event.preventDefault();const data=new FormData(event.currentTarget),query=new URLSearchParams();for(const [key,value] of data)if(value)query.set(key,key==='since'||key==='until'?localToUTC(String(value)):String(value));setFilters('?'+query);}}><Field name="since" title="From local date and time" type="datetime-local" required={false}/><Field name="until" title="Until local date and time" type="datetime-local" required={false}/>{Object.entries({category:['unclassified','roads','drainage','waste','lighting','other'],status:['submitted','triaged','approved','assigned','in_progress','resolved','rejected']}).map(([key,values])=><Field key={key} name={key} title={label(key)}><select name={key}><option value="">All</option>{values.map(value=><option key={value} value={value}>{label(value)}</option>)}</select></Field>)}<button className="button button-outline">Apply analytics filters</button></form><ResourceState {...analytics}/>{analytics.data&&<><AnalyticsSummary data={analytics.data}/><h3>Preliminary severity</h3><p>{analytics.data.priority_high} high-priority complaints. These figures describe recorded assessments and do not establish engineering severity.</p><Result value={analytics.data.severity_by_category}/><details><summary>Severity by submission date</summary><Result value={analytics.data.severity_daily}/></details><details><summary>Submission and resolution trends</summary><h3>Submissions</h3><Result value={analytics.data.daily}/><h3>Weekly submissions</h3><Result value={analytics.data.weekly}/><h3>Monthly submissions</h3><Result value={analytics.data.monthly}/><h3>Resolution events</h3><Result value={analytics.data.resolution_daily}/><p>{analytics.data.average_first_resolution_hours===null?'No completed first resolutions in this period.':`Average time to first resolution: ${analytics.data.average_first_resolution_hours} hours across ${analytics.data.resolution_sample} reports.`}</p></details><details><summary>Recurring locations in reported coordinates</summary><p>Approximate grid cells with repeated citizen-confirmed reports.</p><Result value={analytics.data.recurring_coordinate_cells}/></details></>}</section><section className="surface detail-section"><h2>Generate an administrative report</h2><ActionForm keyed title="Generate report" onSuccess={records.reload} submit={d=>({path:'/administration/reports',body:{since:localToUTC(String(d.get('since'))),until:localToUTC(String(d.get('until'))),allow_external_processing:d.get('consent')==='on'}})}><Field name="since" title="Start date and time" type="datetime-local"/><Field name="until" title="End date and time" type="datetime-local"/><p>Choose a period of up to 366 days. Activity at the start time is included. Activity at the end time is excluded.</p><Consent/></ActionForm></section></div><section className="surface detail-section"><h2>Report review</h2><button className="button button-outline" onClick={records.reload}>Refresh reports</button><ResourceState {...records}/>{records.data?.map(item=><GenerationCard key={item.id+':'+item.version} item={item} reviewPath={'/administration/reports/'+item.id+'/review'} reload={records.reload}>{item.result&&<AdministrativeReportBody report={item.result}/>}</GenerationCard>)}{records.data&&!records.data.length&&<p>No reports generated yet.</p>}<Pager offset={offset} count={records.data?.length||0} onChange={setOffset}/></section><section className="surface detail-section"><h2>Review outcomes</h2><ResourceState {...evaluation}/>{evaluation.data&&<Result value={evaluation.data}/>}</section></>;
}
type SupportRequest={
 id:string;
 incident_id:string;
 title:string;
 requested_by:string;
 kind:'support'|'staffing';
 note:string;
 created_at:string;
 acknowledged_at:string|null;
};

function StaffSupportRequests(){
 const [offset,setOffset]=useState(0);
 const records=useResource<{items:SupportRequest[];total:number}>('/administration/work-support?offset='+offset);
 return <section className="surface detail-section">
  <div className="section-heading">
   <h2>Staff support requests</h2>
   <button className="button button-outline" onClick={records.reload}>Refresh requests</button>
  </div>
  <ResourceState {...records}/>
  {records.data?.items.map(item=><article className="op-card" key={item.id}>
   <h3>{item.kind==='staffing'?'Additional staff requested':'Support requested'}</h3>
   <p>{item.requested_by} · {date(item.created_at)}</p>
   <a href={'#/app/maintenance?incident='+item.incident_id}>{item.title}</a>
   <p className="description">{item.note}</p>
   {item.acknowledged_at?<p>Acknowledged {date(item.acknowledged_at)}</p>:<ActionForm
    title="Acknowledge request" onSuccess={records.reload}
    submit={()=>({path:'/administration/work-support/'+item.id+'/acknowledge',body:{}})}>{null}</ActionForm>}
  </article>)}
  {records.data?.total===0&&<p>No staff support requests yet.</p>}
  <Pager offset={offset} count={records.data?.items.length??0} total={records.data?.total} onChange={setOffset}/>
 </section>;
}

export function Administration(){
 const readiness=useResource<Record<string,unknown>>('/administration/readiness'),capabilities=useResource<Record<string,unknown>>('/ai/capabilities');const [offset,setOffset]=useState(0);const traces=useResource<{id:string;metadata:unknown;exported_at:string|null}[]>('/administration/traces?limit=20&offset='+offset);
 return <><div className="workspace-heading"><div><h1>Manage your workspace</h1><p>Invite staff, manage assignments, and maintain workspace records.</p></div></div><StaffSupportRequests/><StaffInvitations/><AssignmentProfiles/><AdminTools/><details className="surface detail-section"><summary>System diagnostics</summary><div className="op-grid"><section><h2>System readiness</h2><ResourceState {...readiness}/>{readiness.data&&<Result value={readiness.data}/>}</section><section><h2>AI capabilities</h2><ResourceState {...capabilities}/>{capabilities.data&&<Result value={capabilities.data}/>}</section></div><section><h2>AI service activity</h2><ResourceState {...traces}/>{traces.data?.map(item=><article className="op-card" key={item.id}><Result value={item.metadata}/>{item.exported_at?<p>Metadata exported: {item.exported_at}</p>:<ActionForm title="Export metadata to LangSmith" onSuccess={traces.reload} submit={d=>({path:'/administration/traces/'+item.id+'/export',body:{allow_external_processing:d.get('consent')==='on'}})}><label className="op-check"><input type="checkbox" name="consent" required/>Allow exporting this trace’s metadata to the configured LangSmith project.</label></ActionForm>}</article>)}{traces.data&&!traces.data.length&&<p>No provider activity recorded.</p>}<Pager offset={offset} count={traces.data?.length||0} onChange={setOffset}/></section></details></>;
}
