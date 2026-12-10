import {FormEvent,useRef,useState} from 'react';
import {api,Assessment,Incident,json,label} from './api';
import {Field,Result} from './OperationUI';
import {LocationFields,reportLocation} from './LocationFields';
import {ReportForm} from './ReportForm';
import {VoiceRecorder} from './VoiceRecorder';
import {batchRequest,type KeyedRequest} from './operations';
export type AssistantRun={id:string;kind:string;status:string;result:{title?:string;description?:string;notes?:string;transcript?:string;original_transcript?:string;image_observations?:unknown;follow_up?:{topic:string;question:string}|null;clarifications?:{topic:string;question:string;answer:string|null;unknown:boolean}[];plan?:{summary:string;work_order_title:string;checklist:string[];citizen_update:string;limitations:string[]};assessment?:Assessment|null;grounding_reason?:string;stage?:string;retry_after_seconds?:number;review_retry_wait_seconds?:number;work_order_id?:string;demo_only?:boolean;approval_available?:boolean;agent_review?:{supported:boolean;concerns:string[]};staff_evidence_review?:{missing_evidence:string[];conflicting_details:{detail:string;sources:string[]}[]};duplicate_candidates?:{incident_id:string;distance_m:number;similarity:number;reason?:string}[]};incident_id:string|null;incident_version:number|null;error_code:string|null;version:number};
export function AIReportForm({source,onCreated}:{source:'citizen'|'inspection';onCreated:(incident:Incident)=>void}){
 const [answer,setAnswer]=useState('');const [audioLanguage,setAudioLanguage]=useState('');const [audioBusy,setAudioBusy]=useState(false);const [manual,setManual]=useState(false),[notes,setNotes]=useState(''),[audio,setAudio]=useState<File|null>(null),[photo,setPhoto]=useState<File|null>(null),[draft,setDraft]=useState<AssistantRun|null>(null),[created,setCreated]=useState<Incident|null>(null),[phase,setPhase]=useState(''),[error,setError]=useState('');const reportForm=useRef<HTMLFormElement>(null),revisionKey=useRef<KeyedRequest|null>(null);const key=useRef<string|null>(null),analysisKey=useRef<string|null>(null),guidanceArea=useRef("Pakistan"),lock=useRef(false),uploaded=useRef(new Set<string>());
 function changed(){key.current=null;revisionKey.current=null;setAnswer('');setDraft(null);setError('');}
 async function generate(event:FormEvent){event.preventDefault();if(lock.current||audioBusy)return;lock.current=true;setPhase('Transcribing, reading your photo and drafting your report…');setError('');try{const data=new FormData();data.set('notes',notes);data.set('allow_external_processing','true');if(audio){data.set('audio',audio);if(audioLanguage)data.set('audio_language',audioLanguage);}if(photo)data.set('image',photo);key.current||=crypto.randomUUID();const run=await api<AssistantRun>('/ai/report-drafts',{method:'POST',headers:{'Idempotency-Key':key.current},body:data});setDraft(run);if(run.status==='failed')throw new Error('AI could not finish'+(run.result.stage?' during '+run.result.stage:'')+': '+label(run.error_code||'generation failed')+'.'+(run.result.retry_after_seconds!=null?' Retry after '+run.result.retry_after_seconds+' seconds.':''));}catch(e){setError((e as Error).message);}finally{lock.current=false;setPhase('');}}
 async function revise(unknown:boolean,correctedTranscript?:string,applyLocation=false){
  if(!draft||(!draft.result.follow_up&&!correctedTranscript&&!applyLocation)||!reportForm.current||lock.current||created)return;
  const form=new FormData(reportForm.current);
  const title=String(form.get('title')||'').trim(),description=String(form.get('description')||'').trim();
  if(title.length<3||description.length<5){setError('Enter a report title and description before revising.');return;}
  let location=[form.get('location_description'),form.get('guidance_city')].map(value=>String(value||'').trim()).filter(Boolean).join(', ');
  if(applyLocation&&form.get('location_mode')!=='description'){
   try{
    const pin=reportLocation(form);
    location=pin.location_description||('Selected pin ('+pin.latitude+', '+pin.longitude+')');
   }catch(cause){setError((cause as Error).message);return;}
  }
  if(applyLocation&&location.length<3){setError('Enter the confirmed street or landmark first.');return;}
  const body={version:draft.version,title,description,allow_external_processing:true,
   ...(applyLocation?{confirmed_location:location}:correctedTranscript?{corrected_transcript:correctedTranscript}:{answer:unknown?'':answer.trim(),unknown})};
  revisionKey.current=batchRequest(JSON.stringify({draft:draft.id,body}),revisionKey.current);
  lock.current=true;setPhase('Revising your draft…');setError('');
  try{
   const run=await api<AssistantRun>('/ai/report-drafts/'+draft.id+'/revise',{
    ...json('POST',body),headers:{'Content-Type':'application/json','Idempotency-Key':revisionKey.current.key}
   });
   if(run.status==='running')throw new Error('The revision is still running. Try the same request again shortly.');
   if(run.status!=='draft'){
    revisionKey.current=null;
    throw new Error(run.error_code==='stale_draft'
     ? 'This draft changed in another session. Return to the latest draft before submitting.'
     : run.error_code==='description_needs_space'?'Shorten your description to make room for the observation.':'The AI could not revise this draft. You can retry or edit the saved draft.');
   }
   revisionKey.current=null;setDraft(run);if(!correctedTranscript)setAnswer('');
  }catch(cause){setError((cause as Error).message);}
  finally{lock.current=false;setPhase('');}
 }
 async function submit(event:FormEvent<HTMLFormElement>){event.preventDefault();if(!draft||lock.current)return;lock.current=true;setError('');const form=new FormData(event.currentTarget);try{setPhase('Saving your confirmed report…');
 if(!created)guidanceArea.current=String(form.get('guidance_city')||form.get('map_city')||'').trim()||'Pakistan';
 const incident=created||await api<Incident>('/ai/report-drafts/'+draft.id+'/submit',json('POST',{title:form.get('title'),description:form.get('description'),...reportLocation(form),source}));setCreated(incident);
 for(const [name,file] of [['audio',audio],['photo',photo]] as const){if(file&&!uploaded.current.has(name)){setPhase('Attaching your supporting evidence…');const data=new FormData();data.set('file',file);await api('/incidents/'+incident.id+'/evidence',{method:'POST',body:data});uploaded.current.add(name);}}
 setPhase('Checking official guidance and generating an action plan…');analysisKey.current||=crypto.randomUUID();const run=await api<AssistantRun>('/incidents/'+incident.id+'/ai-assist',{...json('POST',{version:incident.version,jurisdiction:guidanceArea.current,allow_external_processing:true}),headers:{'Content-Type':'application/json','Idempotency-Key':analysisKey.current}});if(run.status==='failed'){analysisKey.current=null;throw new Error('Your report is saved. AI planning failed: '+label(run.error_code||'generation failed')+'. Retry below or open the saved record.');}onCreated(await api<Incident>('/incidents/'+incident.id));
 }catch(e){setError((e as Error).message);}finally{lock.current=false;setPhase('');}}
 if(manual)return <><button className="button button-outline" onClick={()=>setManual(false)}>← Report with AI</button><ReportForm source={source} onCreated={onCreated}/></>;
 return <div className="ai-report"><div className="workspace-heading"><div><span className="source-label">AI reporting assistant</span><h1>Show it. Say it. Let AI draft it.</h1><p>Add a photo, voice recording or a few words. Confirm the facts and location; AI prepares the report and a reviewable response plan.</p></div></div>{!draft||draft.status!=='draft'?<form className="surface detail-section op-form" onSubmit={generate}><fieldset disabled={!!phase}><Field name="audio_language" title="Voice recording language">
 <select name="audio_language" value={audioLanguage} onChange={event=>{setAudioLanguage(event.target.value);changed();}}>
  <option value="">Detect automatically</option><option value="ur">Urdu</option><option value="en">English</option>
 </select>
 </Field><VoiceRecorder disabled={!!phase} onBusyChange={setAudioBusy} onFile={file=>{setAudio(file);changed();}}/><Field name="notes" title="What did you notice? (optional)"><textarea name="notes" value={notes} maxLength={10000} rows={4} placeholder="Describe an actual observation, or let your recording and photo provide the context." onChange={e=>{setNotes(e.target.value);changed();}}/></Field><label className="op-field"><span>Add a photo (JPEG, PNG or WebP, up to 10 MiB)</span><input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>{setPhoto(e.target.files?.[0]||null);changed();}}/></label>{photo&&<p>Selected: {photo.name}</p>}<label className="op-check"><input type="checkbox" required/>Allow the configured AI providers (Groq for voice and drafting, and Groq or Google Gemini for photos, assessment, and action planning, depending on setup) to process these inputs and my confirmed report and its evidence to generate a report draft, guidance-based assessment and action plan. Nothing is assigned or sent to other people automatically.</label><button className="button button-ink" disabled={audioBusy||(!notes.trim()&&!audio&&!photo)||draft?.status==='running'}>Generate my report</button></fieldset>{draft?.status==='running'&&<button type="button" onClick={async()=>{try{setDraft(await api<AssistantRun>('/ai/report-drafts/'+draft.id));}catch(e){setError((e as Error).message);}}}>Check draft progress</button>}{draft?.status==='failed'&&<button type="button" onClick={()=>{key.current=null;setDraft(null);setError('');}}>Start a new AI attempt</button>}<button type="button" className="button button-outline" disabled={!!phase} onClick={()=>setManual(true)}>Write a report manually instead</button></form>:<section className="surface detail-section"><h2>Your AI-generated report</h2><p>Check the facts, correct the draft, and tell us where it happened. The report is not submitted yet.</p>{draft.result.notes?.trim()&&<details><summary>Your original notes</summary><p dir="auto" className="description">{draft.result.notes}</p></details>}{draft.result.transcript&&<details>
 <summary>{draft.result.original_transcript?'Corrected voice transcript':'Review voice transcript'}</summary>
 <form className="op-form" onSubmit={event=>{
  event.preventDefault();
  const corrected=String(new FormData(event.currentTarget).get('corrected_transcript')||'').trim();
  if(corrected&&corrected!==draft.result.transcript?.trim())void revise(false,corrected);
 }}>
  <fieldset disabled={!!phase||!!created}>
   <Field key={draft.id+':voice'} name="corrected_transcript" title="Voice transcript" required={true}>
    <textarea name="corrected_transcript" dir="auto" defaultValue={draft.result.transcript} required maxLength={20000} rows={3}/>
   </Field>
   <button className="button button-outline">Update draft from transcript</button>
  </fieldset>
 </form>
 {draft.result.original_transcript&&<details><summary>Original automatic transcript</summary><p dir="auto">{draft.result.original_transcript}</p></details>}
 </details>}{draft.result.image_observations!=null&&<details><summary>What AI saw in your photo</summary><Result value={draft.result.image_observations}/></details>}{draft.result.follow_up&&!created&&<section className="op-card">
  <h3>One detail that could help</h3>
  <form className="op-form" onSubmit={event=>{event.preventDefault();void revise(false);}}>
   <fieldset disabled={!!phase}>
    <Field name="answer" title={draft.result.follow_up.question} required={false}><textarea name="answer" value={answer} maxLength={1000} onChange={event=>setAnswer(event.target.value)}/></Field>
    <div className="form-actions">
     <button className="button button-outline" disabled={!answer.trim()}>Update draft</button>
     <button type="button" className="button button-outline" onClick={()=>void revise(true)}>I don’t know</button>
    </div>
   </fieldset>
  </form>
  <p>You can also review and submit without answering.</p>
 </section>}
 {!!draft.result.clarifications?.length&&<details><summary>Clarifications you provided</summary>
  <dl>{draft.result.clarifications.map(item=><div key={item.topic}><dt>{item.question}</dt><dd>{item.unknown?'You weren’t sure.':item.answer}</dd></div>)}</dl>
 </details>}
 <form ref={reportForm} className="op-form" onSubmit={submit}><fieldset disabled={!!phase||!!created}><Field key={draft.id+':title'} name="title" title="Report title" minLength={3} maxLength={160} defaultValue={draft.result.title}/><Field key={draft.id+':description'} name="description" title="Report description" type="textarea" minLength={5} maxLength={10000} defaultValue={draft.result.description}/><LocationFields allowDescription={source==='citizen'}/><button type="button" className="button button-outline" onClick={()=>void revise(false,undefined,true)}>Use this location in the draft</button><label className="op-check"><input type="checkbox" required/>I checked the report and confirm it describes what I observed.</label></fieldset><button className="button button-ink" disabled={!!phase}>{created?'Retry remaining steps':'Confirm report & generate action plan'}</button></form>{!created&&<button disabled={!!phase} onClick={changed}>← Change inputs</button>}</section>}{phase&&<p className="ai-progress" role="status">{phase} Please keep this page open.</p>}{error&&<p className="error" role="alert">{error}</p>}{created&&<button className="button button-outline" disabled={!!phase} onClick={()=>onCreated(created)}>Open saved report</button>}</div>;
}
