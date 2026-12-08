import {FormEvent,ReactNode,useEffect,useRef,useState} from 'react';
import {api,json,label} from './api';
import {batchRequest,categories,KeyedRequest} from './operations';
export function useResource<T>(path:string|null){
 const [data,setData]=useState<T|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(true),[revision,setRevision]=useState(0);
 useEffect(()=>{if(!path){setData(null);setError('');setLoading(false);return;}const controller=new AbortController();setLoading(true);setError('');setData(null);api<T>(path,{signal:controller.signal}).then(value=>{if(!controller.signal.aborted)setData(value);}).catch(e=>{if(!controller.signal.aborted)setError(e.message);}).finally(()=>{if(!controller.signal.aborted)setLoading(false);});return()=>controller.abort();},[path,revision]);
 return {data,error,loading,reload:()=>setRevision(v=>v+1)};
}
export function ResourceState({loading,error,reload}:{loading:boolean;error:string;reload:()=>void}){return loading?<p role="status">Loading records…</p>:error?<div className="error" role="alert">{error}<button onClick={reload}>Retry</button></div>:null;}
export function Field({name,title,type='text',required=true,minLength,maxLength,min,max,defaultValue,children}:{name:string;title:string;type?:string;required?:boolean;minLength?:number;maxLength?:number;min?:number;max?:number;defaultValue?:string;children?:ReactNode}){return <label className="op-field"><span>{title}</span>{children|| (type==='textarea'?<textarea name={name} required={required} minLength={minLength} maxLength={maxLength} rows={4} defaultValue={defaultValue}/>:<input name={name} type={type} required={required} minLength={minLength} maxLength={maxLength} min={min} max={max} step={type==='number'?'any':undefined} defaultValue={defaultValue}/>)}</label>;}
export function ActionForm({children,submit,title='Save',onSuccess,keyed=false}:{children:ReactNode;submit:(data:FormData)=>{path:string;body:unknown;method?:string};title?:string;onSuccess:()=>void;keyed?:boolean}){
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[done,setDone]=useState(false);const previous=useRef<KeyedRequest|null>(null),lock=useRef(false);
 async function save(event:FormEvent<HTMLFormElement>){event.preventDefault();if(lock.current)return;lock.current=true;setBusy(true);setError('');setDone(false);try{const {path,body,method='POST'}=submit(new FormData(event.currentTarget));const init=json(method,body);if(keyed){previous.current=batchRequest(JSON.stringify({path,body}),previous.current);init.headers={...init.headers,'Idempotency-Key':previous.current.key};}await api(path,init);setDone(true);onSuccess();}catch(e){setError((e as Error).message);}finally{lock.current=false;setBusy(false);}}
 return <form className="op-form" onSubmit={save}><fieldset disabled={busy}>{children}<button className="button button-ink" type="submit">{busy?'Working…':title}</button></fieldset>{error&&<div className="error" role="alert">{error}</div>}{done&&<p role="status">Saved successfully.</p>}</form>;
}
export function Consent(){return <label className="op-check"><input type="checkbox" name="consent" required/>I allow the selected record or report data to be sent to the configured AI provider for this request.</label>;}
export function Pager({offset,count,total,onChange}:{offset:number;count:number;total?:number;onChange:(n:number)=>void}){return <div className="op-pager"><button className="button button-outline" disabled={!offset} onClick={()=>onChange(Math.max(0,offset-20))}>Previous</button><span>Page {offset/20+1}{total!==undefined?` · ${total} records`:''}</span><button className="button button-outline" disabled={total===undefined?count<20:offset+20>=total} onClick={()=>onChange(offset+20)}>Next</button></div>;}
export function Result({value}:{value:unknown}){if(value===null||value===undefined)return <span className="muted">Not available</span>;if(Array.isArray(value))return <ul>{value.map((item,i)=><li key={i}><Result value={item}/></li>)}</ul>;if(typeof value==='object')return <dl className="op-result">{Object.entries(value).map(([key,item])=><div key={key}><dt>{label(key)}</dt><dd><Result value={item}/></dd></div>)}</dl>;return <span>{String(value)}</span>;}
export function Review({path,version,onSuccess}:{path:string;version:number;onSuccess:()=>void}){return <ActionForm title="Record review" onSuccess={onSuccess} submit={d=>({path,body:{decision:d.get('decision'),reason:d.get('reason'),version}})}><Field name="decision" title="Human decision"><select name="decision"><option value="reject">Reject</option><option value="approve">Approve</option></select></Field><Field name="reason" title="Review reason" minLength={3} maxLength={2000}/></ActionForm>;}

export function WorkAssignmentFields({category}:{category?:string}){
 const [manual,setManual]=useState(false);
 return <>
  <Field name="assignment_mode" title="Assignment">
   <select name="assignment_mode" value={manual?'manual':'auto'} onChange={event=>setManual(event.target.value==='manual')}>
    <option value="auto">Automatically assign</option>
    <option value="manual">Choose a staff member</option>
   </select>
  </Field>
  {manual?<AssigneeField/>:<>
   {(!category||category==='unclassified')&&<Field name="assignment_category" title="Work specialty">
    <select name="assignment_category" defaultValue="">
     <option value="">Use incident classification</option>
     {categories.filter(item=>item!=='unclassified').map(item=><option key={item} value={item}>{label(item)}</option>)}
    </select>
   </Field>}
   <p>CivicLens selects the available specialist with the fewest open orders. If nobody qualifies, the order stays unassigned.</p>
  </>}
 </>;
}

export function AssigneeField({current,optional=false}:{current?:{id:string;username:string};optional?:boolean}){
 const [query,setQuery]=useState(''),[selected,setSelected]=useState(current?.id||'');const records=useResource<{items:{id:string;username:string}[];total:number}>('/staff?limit=100&q='+encodeURIComponent(query));
 const items=records.data?.items||[];
 return <div><label className="op-field"><span>Find a staff member</span><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search username"/></label><Field name="assignee_id" title={optional?'Reassign to (optional)':'Assign work to'}><select name="assignee_id" required={!optional} value={selected} onChange={e=>setSelected(e.target.value)}><option value="">{optional?'Keep current assignee':'Select a staff member'}</option>{selected&&!items.some(v=>v.id===selected)&&<option value={selected}>{current?.id===selected?current.username:'Selected staff member'}</option>}{items.map(v=><option key={v.id} value={v.id}>{v.username}</option>)}</select></Field><ResourceState {...records}/>{(records.data?.total||0)>100&&<p>Narrow your search to find more staff.</p>}</div>;
}
