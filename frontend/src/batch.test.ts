import {describe,it,expect} from 'vitest';
import {observationFromForm} from './InspectionBatch';
function form(changes:Record<string,string>={}){const data=new FormData();Object.entries({title:'Isolated inspection',findings:'Temporary regression input',latitude:'0',longitude:'0',observed_at:'2026-01-01T09:00',condition:'needs_attention',category:'drainage',...changes}).forEach(([k,v])=>data.set(k,v));return data;}
describe('inspection batch validation',()=>{
 it('preserves valid zero coordinates',()=>expect(observationFromForm(form()).latitude).toBe(0));
 it('does not silently turn missing coordinates into zero',()=>expect(()=>observationFromForm(form({latitude:''}))).toThrow('coordinates'));
 it('rejects creating and linking the same observation',()=>expect(()=>observationFromForm(form({incident_id:'test',create_incident:'on'}))).toThrow('unlinked'));
 it('rejects future observations',()=>expect(()=>observationFromForm(form({observed_at:'2100-01-01T09:00'}))).toThrow('future'));
 it('allows no-issue inspections without creating incidents',()=>expect(observationFromForm(form({condition:'no_issue_found'})).create_incident).toBe(false));
});
