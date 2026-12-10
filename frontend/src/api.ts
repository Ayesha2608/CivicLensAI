export type Status='submitted'|'triaged'|'approved'|'assigned'|'in_progress'|'resolved'|'rejected';
export type User={id:string;username:string;role:'citizen'|'staff'|'admin';created_at:string};
export type Assessment={category:string;priority:string;explanation:string;guidance_scope?:'context'|'technical';guidance_jurisdiction?:string;guidance_fallback?:boolean;reference_only?:boolean;supports_repairs?:boolean;citations?:{title?:string;source_url?:string;publisher?:string|null;page?:number|null;jurisdiction?:string|null;quote:string}[]};
export type Incident={id:string;title:string;description:string;source:'citizen'|'inspection';latitude:number|null;longitude:number|null;location_description?:string|null;location_confidence?:string;work_ready_to_close?:boolean;status:Status;category:string;assignee:string|null;version:number;created_at:string;assessment:null|Assessment;events:{id:string;status:Status;reason:string;created_at:string}[];evidence:{id:string;filename:string;media_type:string;size:number;processing_status:string}[]};
export type Dashboard={total:number;open:number;awaiting_review:number;resolved:number;by_status:Record<string,number>;by_source:Record<string,number>};
export type Page={items:Incident[];total:number;offset:number;limit:number};
const transitions:Record<Status,Status[]>={submitted:['triaged','rejected'],triaged:['approved','assigned','rejected'],approved:['assigned','triaged','rejected'],assigned:['in_progress','triaged'],in_progress:['resolved','triaged'],resolved:['triaged'],rejected:['triaged']};
export const nextStatuses=(status:Status)=>transitions[status];
export const label=(value:string)=>value.replaceAll('_',' ');
export function locationLabel(incident:Incident){
 if(incident.location_confidence==='staff_confirmed')return 'Staff-confirmed location';
 if(incident.location_confidence==='citizen_confirmed')return 'Citizen-confirmed location';
 return 'Unverified location';
}
let token='';
try{token=sessionStorage.getItem('civiclens.session')||'';}catch{}
export const hasSession=()=>!!token;
export function setSession(value:string){token=value;try{if(value)sessionStorage.setItem('civiclens.session',value);else sessionStorage.removeItem('civiclens.session');}catch{}}
export class ApiError extends Error {constructor(message:string,public status:number){super(message);}}
export function aiFailureMessage(code?:string|null,retryAfterSeconds?:number){
 if(code==='rate_limited'){
  if(retryAfterSeconds!=null&&retryAfterSeconds>0){
   const minutes=Math.ceil(retryAfterSeconds/60);
   const wait=retryAfterSeconds<60?'less than a minute':minutes===1?'about a minute':`about ${minutes} minutes`;
   return `The AI service is busy. Try again in ${wait}.`;
  }
  return 'The AI service is busy. Wait a moment and try again.';
 }
 if(code==='provider_timeout')return 'The AI service took too long to respond. Please try again.';
 if(code==='insufficient_report_detail')return 'Add a brief note explaining what you saw, then try again.';
 if(code==='not_configured'||code==='dependency_unavailable'||code==='authentication'||code?.endsWith('_not_configured')){
  return 'AI is currently unavailable. Contact your workspace administrator if you need help.';
 }
 if(code==='stale_incident'||code==='stale_draft')return 'This report has changed. Open the latest version and try again.';
 if(code==='interrupted_or_expired')return 'This attempt was interrupted. You can start it again.';
 return 'AI could not complete this request. Please try again.';
}

export function errorMessage(data:unknown):string{
 const detail=(data as {detail?:unknown})?.detail;
 if(typeof detail==='string')return detail;
 if(Array.isArray(detail))return detail.map(item=>item.msg).join(' ');
 if(detail&&typeof detail==='object'&&'code' in detail){
  const failure=detail as {code:string;run_id?:string;analysis_id?:string;report_id?:string;retry_after_seconds?:number};
  const reference=failure.run_id||failure.analysis_id||failure.report_id;
  const message=aiFailureMessage(failure.code,failure.retry_after_seconds);
  return reference?`${message} Reference: ${reference}.`:message;
 }
 return 'The request could not be completed. Please try again.';
}
export async function request(path:string,init:RequestInit={}):Promise<Response>{const headers=new Headers(init.headers);if(token)headers.set('Authorization','Bearer '+token);let response:Response;try{response=await fetch((import.meta.env.VITE_API_BASE_URL||'/api').replace(/\/$/,'')+path,{...init,headers,cache:'no-store'});}catch(e){if((e as Error).name==='AbortError')throw e;throw new Error('Cannot reach CivicLens. Check your internet connection and try again.');}if(!response.ok){const data=await response.json().catch(()=>null);if(response.status===401&&!path.startsWith('/auth/login')){setSession('');window.dispatchEvent(new Event('civic-session-expired'));}throw new ApiError(errorMessage(data),response.status);}return response;}
export async function api<T>(path:string,init?:RequestInit):Promise<T>{const response=await request(path,init);return response.status===204?undefined as T:response.json();}
export const json=(method:string,body:unknown):RequestInit=>({method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
export const date=(value:string)=>new Intl.DateTimeFormat(undefined,{day:'numeric',month:'short',year:'numeric'}).format(new Date(value));
