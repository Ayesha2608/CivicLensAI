export const categories=['unclassified','roads','drainage','waste','lighting','other'];
export function projectPoint([longitude,latitude]:[number,number]):[number,number]{return [(longitude+180)/360*1000,(90-latitude)/180*500];}
export function workTransitions(status:string):string[]{return ({planned:['in_progress','cancelled'],in_progress:['completed','cancelled']} as Record<string,string[]>)[status]||[];}
export function localToUTC(value:string){const date=new Date(value);if(!value||!Number.isFinite(date.getTime()))throw new Error('Enter a valid date and time.');return date.toISOString();}
export type KeyedRequest={body:string;key:string};
export function batchRequest(body:string,previous:KeyedRequest|null):KeyedRequest{return previous?.body===body?previous:{body,key:crypto.randomUUID()};}
