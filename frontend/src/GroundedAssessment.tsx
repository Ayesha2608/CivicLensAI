import {label,type Assessment} from './api';

export function isGroundedAssessment(value:unknown):value is Assessment{
 if(!value||typeof value!=='object')return false;
 const assessment=value as Partial<Assessment>;
 return typeof assessment.explanation==='string'&&typeof assessment.priority==='string'&&Array.isArray(assessment.citations);
}

export function GroundedAssessment({assessment}:{assessment:Assessment}){
 const context=assessment.guidance_scope==='context';
 return <div className="grounded-assessment">
  <div className="assessment-meta">
   {assessment.reference_only?<span>General reference from another area</span>:context?<span>Contextual guidance</span>:<span>{label(assessment.category)}</span>}
   {!assessment.reference_only&&assessment.guidance_jurisdiction&&<span>{assessment.guidance_fallback?'Fallback guidance library: ':'Guidance library: '}{assessment.guidance_jurisdiction}</span>}
   <span>Preliminary priority: {label(assessment.priority)}</span>
  </div>
  <p>{assessment.explanation}</p>
  {!context&&assessment.supports_repairs===false&&<p>Repair recommendations need further evidence.</p>}
  {!!assessment.citations?.length&&<ul>
   {assessment.citations.map((citation,index)=><li key={index}>
    {citation.source_url&&/^https?:\/\//i.test(citation.source_url)
     ? <a href={citation.source_url} target="_blank" rel="noreferrer">{citation.title||'View source'} ↗</a>
     : <strong>{citation.title||'Retrieved source'}</strong>}
    {(citation.publisher||citation.page||citation.jurisdiction)&&<p>{[citation.publisher,citation.jurisdiction,citation.page&&'PDF page '+citation.page].filter(Boolean).join(' · ')}</p>}
    <blockquote>{citation.quote}</blockquote>
   </li>)}
  </ul>}
 </div>;
}
