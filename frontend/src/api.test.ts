import {describe,it,expect} from 'vitest';
import {nextStatuses, errorMessage} from './api';
describe('operator workflow',()=>{
  it('requires review before assignment or resolution',()=>expect(nextStatuses('submitted')).toEqual(['triaged','rejected']));
  it('allows resolved incidents to be reopened',()=>expect(nextStatuses('resolved')).toEqual(['triaged']));
  it('formats validation failures readably',()=>expect(errorMessage({detail:[{msg:'Latitude out of range'}]})).toBe('Latitude out of range'));
});
