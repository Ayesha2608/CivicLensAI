import {FormEvent,useState} from 'react';
import {api,json,date,label} from './api';
import {ActionForm,Field,Pager,ResourceState,Result,useResource} from './OperationUI';
type Preview={days:number;total:number;limit:number;items:{id:string;version:number;filename:string;created_at:string|null;size:number}[]};

const specialties=['roads','drainage','waste','lighting','other'];
type AssignmentProfile={id:string;username:string;role:string;specialties:string[];available:boolean;max_open_orders:number};

type Invitation={id:string;username:string;expires_at:number};

export function StaffInvitations(){
 const invitations=useResource<Invitation[]>('/auth/staff-invitations');
 const [link,setLink]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[copied,setCopied]=useState(false);
 async function create(event:FormEvent<HTMLFormElement>){
  event.preventDefault();
  const username=String(new FormData(event.currentTarget).get('username'));
  setBusy(true);setError('');setLink('');setCopied(false);
  try{
   const result=await api<{token:string}>('/auth/staff-invitations',json('POST',{username}));
   const url=new URL(window.location.href);
   url.hash='/staff-invite/'+result.token;
   setLink(url.toString());
   invitations.reload();
  }catch(cause){setError((cause as Error).message);}
  finally{setBusy(false);}
 }
 async function revoke(id:string){
  setBusy(true);setError('');
  try{await api('/auth/staff-invitations/'+id,{method:'DELETE'});setLink('');invitations.reload();}
  catch(cause){setError((cause as Error).message);}
  finally{setBusy(false);}
 }
 async function copy(){
  try{await navigator.clipboard.writeText(link);setCopied(true);}
  catch{setError('Copy the invitation link directly from the field.');}
 }
 return <section className="surface detail-section">
  <h2>Staff invitations</h2>
  <p>Choose a username and share the private invitation link with the intended staff member. It expires after 24 hours.</p>
  <form className="op-form" onSubmit={create}>
   <Field name="username" title="New staff username">
    <input name="username" pattern="[a-zA-Z0-9_.\x2d]+" required minLength={3} maxLength={64} disabled={busy}/>
   </Field>
   <button className="button button-ink" disabled={busy}>Create staff invitation</button>
  </form>
  {link&&<div className="op-card">
   <Field name="invite_link" title="Private invitation link"><input id="invite_link" value={link} readOnly onFocus={event=>event.currentTarget.select()}/></Field>
   <button className="button button-outline" onClick={()=>void copy()}>{copied?'Copied':'Copy invitation link'}</button>
   <p>Copy this link before leaving the page. It can only be used once.</p>
  </div>}
  {error&&<p className="error" role="alert">{error}</p>}
  <ResourceState {...invitations}/>
  {invitations.data?.length===0&&<p>No pending invitations.</p>}
  {invitations.data?.map(invite=><div className="op-card" key={invite.id}>
   <p>{invite.username} · Expires {new Date(invite.expires_at*1000).toLocaleString()}</p>
   <button className="button button-outline" disabled={busy} onClick={()=>void revoke(invite.id)}>Revoke invitation</button>
  </div>)}
 </section>;
}

export function AssignmentProfiles(){
 const [offset,setOffset]=useState(0);
 const profiles=useResource<{items:AssignmentProfile[];total:number}>('/administration/assignment-profiles?offset='+offset);
 return <section className="surface detail-section">
  <h2>Staff assignment profiles</h2>
  <p>Set specialties, availability, and the maximum number of open work orders for each person.</p>
  <ResourceState {...profiles}/>
  {profiles.data?.items.length===0&&<p>No staff or administrator accounts on this page.</p>}
  {profiles.data?.items.map(profile=><details className="op-card" key={profile.id}>
   <summary>{profile.username} · {label(profile.role)}</summary>
   <ActionForm title="Save assignment profile" onSuccess={()=>undefined} submit={data=>({
    path:'/administration/assignment-profiles/'+profile.id,method:'PUT',
    body:{specialties:data.getAll('specialty'),available:data.get('available')==='on',max_open_orders:Number(data.get('capacity'))}
   })}>
    <p>Specialties</p>
    {specialties.map(item=><label className="op-check" key={item}>
     <input type="checkbox" name="specialty" value={item} defaultChecked={profile.specialties.includes(item)}/>{label(item)}
    </label>)}
    <label className="op-check"><input type="checkbox" name="available" defaultChecked={profile.available}/>Available for assignments</label>
    <Field name="capacity" title="Maximum open work orders">
     <input name="capacity" type="number" min={0} max={100} step={1} required defaultValue={profile.max_open_orders}/>
    </Field>
   </ActionForm>
   {profile.role==='staff'&&<ActionForm title="Revoke staff access" onSuccess={profiles.reload} submit={data=>({
    path:'/administration/staff/'+profile.id+'/revoke',body:{reason:data.get('reason')}
   })}>
    <Field name="reason" title="Reason for revoking staff access" minLength={3} maxLength={1000}/>
    <label className="op-check"><input type="checkbox" required/>End this person’s staff access and active sessions.</label>
   </ActionForm>}
  </details>)}
  <Pager offset={offset} count={profiles.data?.items.length||0} total={profiles.data?.total} onChange={setOffset}/>
 </section>;
}
export function AdminTools(){
 const [days,setDays]=useState('365'),[preview,setPreview]=useState<Preview|null>(null),[result,setResult]=useState<unknown>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[recovery,setRecovery]=useState<{eligible:number;dry_run:boolean;recovered:number;conflicts:number}|null>(null),[reason,setReason]=useState('');
 async function inspect(event:FormEvent){event.preventDefault();setBusy(true);setError('');setPreview(null);setResult(null);try{setPreview(await api<Preview>('/administration/retention?days='+encodeURIComponent(days)));}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function purge(event:FormEvent<HTMLFormElement>){event.preventDefault();if(!preview||busy)return;const form=new FormData(event.currentTarget);setBusy(true);setError('');try{setResult(await api('/administration/retention',json('POST',{days:preview.days,items:preview.items.map(({id,version})=>({id,version})),reason:form.get('reason'),confirm_permanent_deletion:form.get('confirm')==='on'})));setPreview(null);}catch(e){setError((e as Error).message);setPreview(null);}finally{setBusy(false);}}
 async function recover(apply:boolean){setBusy(true);setError('');try{setRecovery(await api('/administration/recover-stale',json('POST',{apply,reason})));}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <><section className="surface detail-section"><h2>Interrupted AI requests</h2><p>Preview requests still marked running after 15 minutes. Recovery marks them failed so a person can decide whether to start a new request; it never calls the provider again.</p><form className="op-form" onSubmit={e=>{e.preventDefault();void recover(false);}}><label className="op-field"><span>Recovery reason</span><input required minLength={3} maxLength={1000} value={reason} onChange={e=>{setReason(e.target.value);setRecovery(null);}}/></label><button className="button button-outline" disabled={busy}>Preview interrupted requests</button></form>{recovery&&<><Result value={recovery}/>{recovery.dry_run&&recovery.eligible>0&&<button className="button button-ink" disabled={busy} onClick={()=>void recover(true)}>Mark interrupted requests as failed</button>}</>}</section><section className="surface detail-section"><h2>Evidence retention</h2><p>Preview old or previously withdrawn files before deleting stored bytes. Incident records and audit history remain. Each operation handles at most 100 files.</p><form className="op-form" onSubmit={inspect}><label className="op-field"><span>Retention period (days)</span><input required type="number" min="1" max="36500" step="1" value={days} onChange={e=>{setDays(e.target.value);setPreview(null);setResult(null);}}/></label><button className="button button-outline" disabled={busy}>Preview eligible evidence</button></form>{preview&&<><p>{preview.total} eligible files; this selection contains {preview.items.length}.</p>{preview.items.length>0&&<><ul>{preview.items.map(item=><li key={item.id}>{item.filename} · {Math.ceil(item.size/1024)} KB · {item.created_at?date(item.created_at):'Date unavailable'}</li>)}</ul><form className="op-form" onSubmit={purge}><Field name="reason" title="Deletion reason" minLength={3} maxLength={1000}/><label className="op-check"><input required name="confirm" type="checkbox"/>Permanently delete the {preview.items.length} files listed above. This cannot be undone.</label><button className="button button-ink" disabled={busy}>Permanently delete selected files</button></form></>}</>}{result!==null&&<div role="status"><Result value={result}/></div>}</section>{error&&<div className="error" role="alert">{error}</div>}</>;
}
