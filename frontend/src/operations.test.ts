import {describe,it,expect} from 'vitest';
import {projectPoint,workTransitions,localToUTC,batchRequest} from './operations';
describe('operations safety',()=>{
 it('maps zero coordinates to the centre',()=>expect(projectPoint([0,0])).toEqual([500,250]));
 it('keeps poles and date line within the plot',()=>{expect(projectPoint([-180,90])).toEqual([0,0]);expect(projectPoint([180,-90])).toEqual([1000,500]);});
 it('does not reopen completed maintenance',()=>expect(workTransitions('completed')).toEqual([]));
 it('rejects invalid observation dates',()=>expect(()=>localToUTC('')).toThrow());
 it('reuses an inspection key only for identical payloads',()=>{const first=batchRequest('{"items":[]}',null);expect(batchRequest(first.body,first).key).toBe(first.key);expect(batchRequest('{"items":[1]}',first).key).not.toBe(first.key);});
});
