import {useState,type FormEvent} from 'react';
import {api,json,label} from './api';
import {Field} from './OperationUI';

type Candidate={
 id:string;
 title:string;
 publisher:string;
 source_url:string;
 page:number|null;
 text:string;
};
type DiscoveryResult={candidates:Candidate[];skipped:number;searched_area:string;used_fallback:boolean;search_error:string|null};

export function GuidanceDiscovery({onLibraryChanged}:{onLibraryChanged:()=>void}){
 const [candidates,setCandidates]=useState<Candidate[]|null>(null);
 const [scope,setScope]=useState<Pick<DiscoveryResult,'searched_area'|'used_fallback'|'search_error'>|null>(null);
 const [skipped,setSkipped]=useState(0),[busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');

 async function search(event:FormEvent<HTMLFormElement>){
  event.preventDefault();
  if(busy)return;
  const fields=new FormData(event.currentTarget);
  setBusy('search');setError('');setNotice('');setCandidates(null);setSkipped(0);setScope(null);
  try{
   const result=await api<DiscoveryResult>('/knowledge/discovery',json('POST',{
    category:fields.get('category'),region:String(fields.get('region')??'').trim()
   }));
   setCandidates(result.candidates);setSkipped(result.skipped);
   setScope({searched_area:result.searched_area,used_fallback:result.used_fallback,search_error:result.search_error});
  }catch(cause){setError((cause as Error).message);}
  finally{setBusy('');}
 }

 async function approve(event:FormEvent<HTMLFormElement>,candidate:Candidate){
  event.preventDefault();
  if(busy)return;
  const jurisdiction=String(new FormData(event.currentTarget).get('source_jurisdiction')||'').trim();
  setBusy(candidate.id);setError('');setNotice('');
  try{
   await api('/knowledge/discovery/'+candidate.id+'/approve',json('POST',{confirm_source:true,jurisdiction}));
   setCandidates(current=>current?.filter(item=>item.id!==candidate.id)??null);
   setNotice(candidate.title+' is ready to use in the guidance library.');
  }catch(cause){setError((cause as Error).message);}
  finally{setBusy('');onLibraryChanged();}
 }

 return <section className="surface detail-section">
  <h2>Find official guidance</h2>
  <p>Search approved Pakistani public agencies. Review the original source and extracted text before adding it to the library.</p>
  <form className="op-form" onSubmit={search}>
   <fieldset disabled={!!busy}>
    <Field name="category" title="Infrastructure category">
     <select name="category">{['drainage','roads','lighting','waste'].map(item=><option key={item}>{label(item)}</option>)}</select>
    </Field>
    <Field name="region" title="Area to search">
     <input name="region" list="guidance-areas" defaultValue="Pakistan" minLength={2} maxLength={100} required
      aria-describedby="guidance-area-help"/>
    </Field>
    <datalist id="guidance-areas">
     {['Pakistan','Lahore','Punjab','Islamabad','Karachi','Peshawar','Quetta'].map(area=><option key={area} value={area}/>)}
    </datalist>
    <p id="guidance-area-help">Type any Pakistani city, district or province, or choose a suggestion.</p>
    <button className="button button-ink">{busy==='search'?'Searching official sites…':'Find official guidance'}</button>
   </fieldset>
  </form>
  {error&&<p className="error" role="alert">{error}</p>}
  {notice&&<p role="status">{notice}</p>}
  {scope&&<p role="status">
   Search area: {scope.searched_area}. {scope.search_error&&'Live search is temporarily unavailable. '}
   {scope.used_fallback&&'CivicLens checked known agency pages for this area and topic. '}
   Check the source for the exact area or service it covers.
  </p>}
  {candidates?.length===0&&!notice&&<p>No suitable guidance could be verified for this search.</p>}
  {skipped>0&&<p>{skipped} {skipped===1?'result was':'results were'} unavailable or contained no usable text for this topic.</p>}
  {candidates?.map(candidate=><article className="op-card" key={candidate.id}>
   <h3>{candidate.title}</h3>
   <p>{candidate.publisher}{candidate.page!==null&&' · PDF page '+candidate.page}</p>
   <a href={candidate.source_url} target="_blank" rel="noreferrer">View original source ↗</a>
   <details><summary>Review extracted text</summary><p>{candidate.text}</p></details>
   <form className="op-form" onSubmit={event=>void approve(event,candidate)}>
    <fieldset disabled={!!busy}>
     <Field name="source_jurisdiction" title="Area covered by this source" defaultValue={scope?.searched_area||'Pakistan'} minLength={2} maxLength={120}/>
     <label className="op-check"><input type="checkbox" required/>I checked that this source is official and the extracted text is relevant.</label>
     <button className="button button-ink">{busy===candidate.id?'Saving…':'Approve and add to library'}</button>
    </fieldset>
   </form>
  </article>)}
 </section>;
}
