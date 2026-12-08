import {describe,expect,it} from 'vitest';
import {reportLocation} from './LocationFields';

describe('report location payloads',()=>{
 it('submits a described location without fabricating coordinates',()=>{
  const form=new FormData();
  form.set('location_mode','description');
  form.set('location_description',' Outside the market ');
  expect(reportLocation(form)).toEqual({
   latitude:null,longitude:null,location_description:'Outside the market',location_confirmed:false
  });
 });

 it('requires both coordinates and an explicit confirmation, and permits real zero values',()=>{
  const form=new FormData();
  expect(()=>reportLocation(form)).toThrow('both coordinates');
  form.set('latitude','0');form.set('longitude','0');
  expect(()=>reportLocation(form)).toThrow('Confirm');
  form.set('confirm_pin','on');
  expect(reportLocation(form)).toMatchObject({latitude:0,longitude:0,location_confirmed:true});
 });
});
