import {useEffect,useRef,useState} from 'react';
import {MessageCircle,X} from 'lucide-react';
import {api,date,label,type User} from './api';
import './workspace-assistant.css';

type View='open'|'overdue'|'completed';
type Briefing=
 |{role:'citizen';updates:{id:string;title:string;status:string;reason:string|null;updated_at:string}[]}
 |{role:'staff';counts:Record<View|'due_soon',number>;awaiting_review:number;support_requests?:number;orders:{id:string;incident_id:string;title:string;status:string;due_at:string|null}[]};
const topics:Record<View,string>={open:'My open work',overdue:'What’s overdue?',completed:'What’s done?'};

export function WorkspaceAssistant({user}:{user:User}){
 const [open,setOpen]=useState(false),[view,setView]=useState<View>('open');
 const [briefing,setBriefing]=useState<Briefing|null>(null),[error,setError]=useState(''),[revision,setRevision]=useState(0);
 const launcher=useRef<HTMLButtonElement>(null);
 const staff=user.role!=='citizen';
 useEffect(()=>{
  if(!staff&&!open)return;
  const abort=new AbortController();
  let busy=false;
  async function load(){
   if(busy||document.hidden)return;
   busy=true;
   try{
    const result=await api<Briefing>('/workspace/briefing?view='+view,{signal:abort.signal});
    if(!abort.signal.aborted){setBriefing(result);setError('');}
   }catch(cause){
    if(!abort.signal.aborted)setError((cause as Error).message);
   }finally{busy=false;}
  }
  void load();
  const timer=window.setInterval(load,60000);
  document.addEventListener('visibilitychange',load);
  return()=>{abort.abort();window.clearInterval(timer);document.removeEventListener('visibilitychange',load);};
 },[open,view,revision,staff,user.id]);
 const close=()=>{setOpen(false);launcher.current?.focus();};
 const support=briefing?.role==='staff'?briefing.support_requests??0:0;
 const pending=briefing?.role==='staff'?briefing.counts.overdue+support:0;

 return <div className="workspace-assistant">
  {open&&<section id="workspace-assistant-panel" className="workspace-assistant-panel" aria-labelledby="workspace-assistant-title"
   onKeyDown={event=>{if(event.key==='Escape')close();}}>
   <header>
    <h2 id="workspace-assistant-title">{staff?'Work assistant':'CivicLens assistant'}</h2>
    <button type="button" className="icon-button" aria-label="Close assistant" onClick={close}><X size={19}/></button>
   </header>
   <p className="assistant-message">Welcome back, {user.username}. {staff?'Here’s what needs your attention.':'Here are the latest updates on your reports.'}</p>
   {staff&&<div className="assistant-topics">{(Object.keys(topics) as View[]).map(topic=><button type="button" key={topic}
    className="button button-outline" aria-pressed={view===topic} onClick={()=>{
     if(view!==topic){setBriefing(null);setError('');setView(topic);}
    }}>{topics[topic]}</button>)}</div>}
   {error?<div role="alert"><p>Updates are temporarily unavailable.</p><button type="button" onClick={()=>setRevision(value=>value+1)}>Retry</button></div>
    :!briefing?<p role="status">Checking your workspace…</p>:briefing.role==='citizen'?<>
     {briefing.updates.length? <ul>{briefing.updates.map(item=><li key={item.id}>
      <a href={'#/app/incidents/'+item.id} onClick={close}>{item.title}</a>
      <p>{label(item.status)} · {date(item.updated_at)}</p>{item.reason&&<p>{item.reason}</p>}
     </li>)}</ul>:<p>You haven’t submitted a report yet.</p>}
     <a href="#/app/report" onClick={close}>Report an issue →</a>
    </>:<>
     <p>{briefing.counts.open} open · {briefing.counts.due_soon} due within 48 hours · {briefing.counts.overdue} overdue · {briefing.counts.completed} completed</p>
     {user.role==='admin'&&<>
      <a href="#/app/incidents?status=submitted" onClick={close}>{briefing.awaiting_review} awaiting review →</a>
      <a href="#/app/administration" onClick={close}>{support} new staff support requests →</a>
     </>}
     {briefing.orders.length?<ul>{briefing.orders.map(item=><li key={item.id}>
      <a href={'#/app/maintenance?incident='+item.incident_id} onClick={close}>{item.title}</a>
      <p>{label(item.status)}{item.due_at?' · Due '+date(item.due_at):''}</p>
     </li>)}</ul>:<p>No orders in this view.</p>}
     <a href="#/app/maintenance" onClick={close}>Open maintenance register →</a>
    </>}
  </section>}
  <button ref={launcher} type="button" className="button button-ink assistant-launcher" aria-expanded={open}
   aria-controls="workspace-assistant-panel" onClick={()=>setOpen(value=>!value)}>
   <MessageCircle size={18}/>{staff?'Work reminders':'Report updates'}{pending>0&&<span aria-label={pending+' work notifications'}>{pending}</span>}
  </button>
 </div>;
}
