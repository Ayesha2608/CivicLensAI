import {describe,expect,it} from 'vitest';
import {visiblePlanRuns} from './AIAssistantPanel';
import type {AssistantRun} from './AIReportForm';

function run(id:string,status:string,completed=false):AssistantRun {
 return {id,kind:'assistance',status,incident_id:'incident',incident_version:1,
   error_code:null,version:1,result:completed?{plan:{
    summary:'Saved plan',work_order_title:'Verify issue',checklist:['Review evidence'],
    citizen_update:'Review pending',limitations:['Conditions unverified'],
   }}:{}};
}

describe('AI plan display',()=>{
 it('hides earlier plans and failures once a new plan is ready',()=>{
  const newest=run('new','awaiting_review',true);
  expect(visiblePlanRuns([newest,run('failed','failed'),run('old','approved',true)])).toEqual([newest]);
 });
 it('preserves a usable saved plan while a newer attempt has failed',()=>{
  const failure=run('new','failed');
  const saved=run('saved','approved',true);
  expect(visiblePlanRuns([failure,run('old failure','failed'),saved,run('older','approved',true)])).toEqual([failure,saved]);
 });
});
