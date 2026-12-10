import {useMemo,useState} from 'react';
import {StreetMap} from './StreetMap';
import {InspectionBatch} from './InspectionBatch';
import {Incident,User,label,date,locationLabel} from './api';
import {categories,localToUTC,workTransitions} from './operations';
import {ActionForm,AssigneeField,Field,Pager,ResourceState,WorkAssignmentFields,useResource} from './OperationUI';
type Inspection={id:string;title:string;findings:string;condition:string;observed_at:string;incident_id:string|null};
type Work={id:string;incident_id:string;title:string;instructions:string;status:string;assignee_id:string|null;assignee_username:string|null;due_at:string|null;version:number;events:{id:string;status:string;note:string;created_at:string}[]};
type Records<T>={items:T[];total:number};
export function Inspections(){
 const [offset,setOffset]=useState(0);const records=useResource<Records<Inspection>>('/inspections?limit=20&offset='+offset);
 return <><div className="workspace-heading"><div><h1>Care starts in the field.</h1><p>Record what was inspected, including places where no issue was found.</p></div></div><div className="op-grid"><section className="surface detail-section"><h2>Inspection record</h2><InspectionBatch onSaved={records.reload}/></section><section className="surface detail-section"><h2>Inspection history</h2><ResourceState {...records}/>{records.data?.items.map(item=><article className="op-card" key={item.id}><h3>{item.title}</h3><span className="badge">{label(item.condition)}</span><p>{item.findings}</p><small>{date(item.observed_at)}</small>{item.incident_id&&<p><a href={'#/app/incidents/'+item.incident_id}>Open linked incident →</a></p>}</article>)}{records.data&&!records.data.items.length&&<p>No inspections recorded yet.</p>}<Pager offset={offset} count={records.data?.items.length||0} total={records.data?.total} onChange={setOffset}/></section></div></>;
}
function WorkOrderCard({order,user,reload}:{order:Work;user:User;reload:()=>void}){
 const admin=user.role==='admin';
 const mine=order.assignee_id===user.id;
 const next=workTransitions(order.status).filter(status=>admin||status!=='cancelled');
 const active=order.status==='planned'||order.status==='in_progress';
 const path='/work-orders/'+order.id;
 return <article className="op-card">
  <h3>{order.title}</h3>
  <span className="badge">{label(order.status)}</span>
  <p>{order.instructions}</p>
  <p>Due: {order.due_at?date(order.due_at):'No deadline'} · {mine?'Assigned to you':order.assignee_username?'Assigned to '+order.assignee_username:'Unassigned'}</p>
  {admin&&!order.assignee_id&&order.events[0]&&<p>{order.events[0].note}</p>}
  <a href={'#/app/incidents/'+order.incident_id}>Open incident →</a>
  <details>
   <summary>History and updates</summary>
   <ol className="timeline">{order.events.map(event=><li key={event.id}>
    <strong>{label(event.status)}</strong><p className="description">{event.note}</p><small>{date(event.created_at)}</small>
   </li>)}</ol>
   {next.length>0&&<ActionForm key={order.version} onSuccess={reload} title="Update work status"
    submit={data=>({path,method:'PATCH',body:{status:data.get('status'),note:data.get('note'),version:order.version,
     ...(admin?{assignee_id:data.get('assignee_id')||null}:{})}})}>
    <Field name="status" title="Next status"><select name="status">
     {next.map(status=><option key={status} value={status}>{label(status)}</option>)}
     {admin&&<option value={order.status}>Keep status (reassignment only)</option>}
    </select></Field>
    {admin&&<AssigneeField optional/>}
    <Field name="note" title="Work note" type="textarea" minLength={3} maxLength={2000}/>
   </ActionForm>}
  </details>
  {mine&&active&&<>
   <details>
    <summary>Record progress</summary>
    <ActionForm key={order.version} onSuccess={reload} title="Save progress"
     submit={data=>({path:path+'/progress',body:{completed:data.get('completed'),remaining:data.get('remaining'),version:order.version}})}>
     <Field name="completed" title="What has been done?" type="textarea" minLength={3} maxLength={950}/>
     <Field name="remaining" title="What still needs to be done?" type="textarea" minLength={3} maxLength={950}/>
    </ActionForm>
   </details>
   <details>
    <summary>Request help from an admin</summary>
    <ActionForm key={order.version} onSuccess={reload} title="Send request"
     submit={data=>({path:path+'/support',body:{kind:data.get('kind'),note:data.get('note'),version:order.version}})}>
     <Field name="kind" title="What do you need?"><select name="kind">
      <option value="support">Support or resources</option><option value="staffing">Additional staff</option>
     </select></Field>
     <Field name="note" title="Tell the administrator what is needed" type="textarea" minLength={3} maxLength={1900}/>
    </ActionForm>
   </details>
  </>}
 </article>;
}

export function Maintenance({user,incidentId=''}:{user:User;incidentId?:string}){
 const [offset,setOffset]=useState(0),[status,setStatus]=useState('');
 const admin=user.role==='admin';
 const params=new URLSearchParams({limit:'20',offset:String(offset)});
 if(status)params.set('status',status);
 if(incidentId)params.set('incident_id',incidentId);
 const records=useResource<Records<Work>>('/work-orders?'+params);
 return <>
  <div className="workspace-heading"><div>
   <h1>{admin?'Maintenance':'My work orders'}</h1>
   <p>{admin?'Plan and track maintenance across the workspace.':'Track your assignments, record progress, and ask for help.'}</p>
  </div></div>
  {admin&&<details className="surface detail-section">
   <summary>Create a work order</summary>
   <ActionForm title="Plan maintenance" onSuccess={records.reload}
    submit={data=>({path:'/incidents/'+encodeURIComponent(String(data.get('incident_id')))+'/work-orders',body:{
     title:data.get('title'),instructions:data.get('instructions'),assignee_id:data.get('assignee_id')||null,
     assignment_category:data.get('assignment_category')||null,
     due_at:data.get('due_at')?localToUTC(String(data.get('due_at'))):null,
    }})}>
    <Field name="incident_id" title="Incident ID" defaultValue={incidentId}/>
    <Field name="title" title="Work title" minLength={3} maxLength={160}/>
    <Field name="instructions" title="Work instructions" type="textarea" minLength={5} maxLength={10000}/>
    <WorkAssignmentFields/>
    <Field name="due_at" title="Due at (your local time, optional)" type="datetime-local" required={false}/>
   </ActionForm>
  </details>}
  <section className="surface detail-section">
   <div className="section-heading">
    <h2>{incidentId?'Work for this incident':admin?'Maintenance register':'Assigned to me'}</h2>
    <button className="button button-outline" onClick={records.reload}>Refresh work</button>
    <select aria-label="Work status" value={status} onChange={event=>{setStatus(event.target.value);setOffset(0);}}>
     <option value="">All work</option>
     {['planned','in_progress','completed','cancelled'].map(value=><option key={value} value={value}>{label(value)}</option>)}
    </select>
   </div>
   {incidentId&&<a href="#/app/maintenance">View all {admin?'work orders':'my work orders'}</a>}
   <ResourceState {...records}/>
   {records.data?.items.map(order=><WorkOrderCard key={order.id} order={order} user={user} reload={records.reload}/>)}
   {records.data&&!records.data.items.length&&<p>{admin?'No work orders match this view.':'No assigned work orders match this view.'}</p>}
   <Pager offset={offset} count={records.data?.items.length||0} total={records.data?.total} onChange={setOffset}/>
  </section>
 </>;
}
export function Geography(){
 const [params,setParams]=useState(''),[offset,setOffset]=useState(0),[filters,setFilters]=useState({category:'',status:'',priority:''});const query=new URLSearchParams(Object.entries(filters).filter(([,value])=>value));const records=useResource<Records<Incident>>('/incidents?limit=20&offset='+offset+'&'+query);const nearby=useResource<{items:{incident:Incident;distance_m:number}[];total:number;distance_method:string}>(params?'/geography/nearby?'+params+'&limit=20&offset='+offset:null);
 const items=useMemo(()=>params?(nearby.data?.items.map(v=>v.incident)||[]):records.data?.items||[],[params,nearby.data,records.data]);const searchCenter=useMemo(()=>params?[Number(new URLSearchParams(params).get('latitude')),Number(new URLSearchParams(params).get('longitude'))] as [number,number]:undefined,[params]);const state=params?nearby:records;
 return <><div className="workspace-heading"><div><h1>A place for every observation.</h1><p>Explore recorded coordinates and search for nearby work.</p></div></div><section className="surface detail-section"><div className="coordinate-fields">{!params&&Object.entries({category:categories,status:['submitted','triaged','approved','assigned','in_progress','resolved','rejected'],priority:['unassessed','low','medium','high']}).map(([key,values])=><label className="op-field" key={key}><span>{key==='priority'?'Preliminary severity':label(key)}</span><select value={filters[key as keyof typeof filters]} onChange={event=>{setOffset(0);setFilters(current=>({...current,[key]:event.target.value}));}}><option value="">All</option>{values.map(value=><option key={value} value={value}>{label(value)}</option>)}</select></label>)}</div><button className="button button-outline" onClick={state.reload}>Refresh map records</button><form className="op-map-search" onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget);setOffset(0);setParams(new URLSearchParams({latitude:String(d.get('latitude')),longitude:String(d.get('longitude')),radius_m:String(d.get('radius_m'))}).toString());}}><Field name="latitude" title="Latitude" type="number" min={-90} max={90}/><Field name="longitude" title="Longitude" type="number" min={-180} max={180}/><Field name="radius_m" title="Radius (metres)" type="number" min={1} max={50000} defaultValue="500"/><button className="button button-ink">Search nearby</button>{params&&<button type="button" className="button button-outline" onClick={()=>{setOffset(0);setParams('');}}>Reset</button>}</form><ResourceState {...state}/><StreetMap items={items} center={searchCenter}/><p className="muted">{params?`Nearby results use ${nearby.data?.distance_method?label(nearby.data.distance_method):'the server’s distance calculation'}.`:`Browse matching complaints. Total: ${records.data?.total??'…'}. Search nearby to narrow the area.`}</p><div className="op-map-list">{items.map(item=><a key={item.id} href={'#/app/incidents/'+item.id}><strong>{item.title}</strong><span>{item.latitude!=null&&item.longitude!=null?item.latitude+', '+item.longitude:item.location_description||'No pin'} · {locationLabel(item)} · {label(item.status)}</span>{params&&<small>{Math.round(nearby.data?.items.find(v=>v.incident.id===item.id)?.distance_m||0)} m away</small>}</a>)}</div>{!state.loading&&!state.error&&!items.length&&<p>No recorded observations in this view.</p>}<Pager offset={offset} count={items.length} total={(params?nearby.data:records.data)?.total} onChange={setOffset}/></section></>;
}
