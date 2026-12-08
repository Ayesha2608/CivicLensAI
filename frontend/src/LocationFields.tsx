import {useEffect,useRef,useState} from 'react';
import type {CircleMarker,Map as LeafletMap} from 'leaflet';
import {Field} from './OperationUI';

type Point=[number,number];

export function reportLocation(form:FormData){
 const description=String(form.get('location_description')||'').trim();
 if(form.get('location_mode')==='description'){
  if(description.length<3)throw new Error('Enter the street or nearby landmark.');
  return {latitude:null,longitude:null,location_description:description,location_confirmed:false};
 }
 const latitude=String(form.get('latitude')??'').trim(),longitude=String(form.get('longitude')??'').trim();
 if(!latitude||!longitude)throw new Error('Drop a pin, use your location, or enter both coordinates.');
 const lat=Number(latitude),lon=Number(longitude);
 if(!Number.isFinite(lat)||!Number.isFinite(lon)||Math.abs(lat)>90||Math.abs(lon)>180)
  throw new Error('Enter a latitude from −90 to 90 and a longitude from −180 to 180.');
 if(form.get('confirm_pin')!=='on')throw new Error('Confirm that the selected location is where the incident happened.');
 return {latitude:lat,longitude:lon,location_description:description||null,location_confirmed:true};
}

export function LocationFields({allowDescription=true}:{allowDescription?:boolean}){
 const [mode,setMode]=useState('pin'),[showMap,setShowMap]=useState(false),[manual,setManual]=useState(false);
 const [latitude,setLatitude]=useState(''),[longitude,setLongitude]=useState(''),[error,setError]=useState('');
 const [accuracy,setAccuracy]=useState<number|null>(null),[locating,setLocating]=useState(false),[confirmed,setConfirmed]=useState(false);
 const container=useRef<HTMLDivElement>(null),map=useRef<LeafletMap|null>(null),marker=useRef<CircleMarker|null>(null);
 const latestPoint=useRef<Point|null>(null),locationRequest=useRef(0);

 function choose(lat:number,lon:number){
  setLatitude(String(lat));setLongitude(String(lon));setConfirmed(false);
 }

 useEffect(()=>{
  if(mode!=='pin'||!showMap||!container.current)return;
  let disposed=false;
  void import('leaflet').then(L=>{
   if(disposed||!container.current)return;
   const point=latestPoint.current;
   const view=L.map(container.current,{scrollWheelZoom:false}).setView(point||[30.4,69.3],point?15:5);
   map.current=view;
   L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
    maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
   }).on('tileerror',()=>{if(!disposed)setError('Some street tiles could not load. You can still enter a location description or coordinates.');}).addTo(view);
   marker.current=L.circleMarker(point||[0,0],{radius:8,color:'#173d31',fillColor:'#c5f57c',fillOpacity:1});
   if(point)marker.current.addTo(view);
   view.on('click',event=>{
    const point=event.latlng.wrap();
    locationRequest.current++;setLocating(false);setAccuracy(null);
    choose(point.lat,point.lng);
   });
  }).catch(()=>{if(!disposed)setError('The map could not load. Try another location option.');});
  return()=>{disposed=true;map.current?.remove();map.current=null;marker.current=null;};
 },[showMap,mode]);

 useEffect(()=>{
  const point:Point|null=latitude&&longitude&&Math.abs(Number(latitude))<=90&&Math.abs(Number(longitude))<=180
   ? [Number(latitude),Number(longitude)]:null;
  latestPoint.current=point;
  if(map.current&&marker.current){
   if(point){marker.current.setLatLng(point).addTo(map.current);if(!map.current.getBounds().contains(point))map.current.setView(point,15);}
   else marker.current.remove();
  }
 },[latitude,longitude]);
 useEffect(()=>()=>{locationRequest.current++;},[]);

 function locate(){
  if(!navigator.geolocation){setError('This browser cannot share your location. Drop a pin or enter a location description.');return;}
  const request=++locationRequest.current;
  setLocating(true);setError('');
  navigator.geolocation.getCurrentPosition(position=>{
   if(request!==locationRequest.current)return;
   setLocating(false);setAccuracy(Math.ceil(position.coords.accuracy));
   choose(position.coords.latitude,position.coords.longitude);
   map.current?.setView([position.coords.latitude,position.coords.longitude],16);
  },()=>{
   if(request!==locationRequest.current)return;
   setLocating(false);setError('Your location was unavailable. Allow location access or use another location option.');
  },{enableHighAccuracy:true,timeout:10000,maximumAge:0});
 }

 return <section className="op-card" aria-label="Report location">
  <h3>Where did it happen?</h3>
  {allowDescription&&<Field name="location_mode" title="Location method">
   <select name="location_mode" value={mode} onChange={event=>{
    locationRequest.current++;setLocating(false);setError('');setMode(event.target.value);
   }}>
    <option value="pin">Confirm a location on the map</option>
    <option value="description">Describe the location without a pin</option>
   </select>
  </Field>}
  {mode==='description'?<>
   <Field name="location_description" title="Street, neighbourhood or nearby landmark" minLength={3} maxLength={300}/>
   <p>Staff can use this description to investigate. A marker will appear after the location is confirmed.</p>
  </>:<>
   <div className="form-actions">
    <button type="button" className="button button-outline" onClick={()=>setShowMap(value=>!value)}>{showMap?'Hide map':'Drop a pin'}</button>
    <button type="button" className="button button-outline" disabled={locating} onClick={locate}>{locating?'Finding your location…':'Use my location'}</button>
    <button type="button" className="button button-outline" onClick={()=>setManual(value=>!value)}>{manual?'Hide coordinates':'Enter coordinates'}</button>
   </div>
   {showMap&&<>
    <p>Pan and zoom to the incident, then select its location. OpenStreetMap receives your IP address and the area you view.</p>
    <div ref={container} className="street-map" role="region" aria-label="Choose the incident location on the map"/>
   </>}
   {manual?<div className="coordinate-fields">
    <Field name="latitude" title="Latitude"><input name="latitude" type="number" step="any" min={-90} max={90} value={latitude} onChange={event=>{
     locationRequest.current++;setLocating(false);setAccuracy(null);setConfirmed(false);setLatitude(event.target.value);
    }}/></Field>
    <Field name="longitude" title="Longitude"><input name="longitude" type="number" step="any" min={-180} max={180} value={longitude} onChange={event=>{
     locationRequest.current++;setLocating(false);setAccuracy(null);setConfirmed(false);setLongitude(event.target.value);
    }}/></Field>
   </div>:<><input type="hidden" name="latitude" value={latitude}/><input type="hidden" name="longitude" value={longitude}/></>}
   {latitude&&longitude&&<>
    <p role="status">Selected location: {Number(latitude).toFixed(5)}, {Number(longitude).toFixed(5)}{accuracy!==null&&` · Device estimate ±${accuracy} m`}</p>
    <label className="op-check"><input name="confirm_pin" type="checkbox" required checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/>This is where the incident happened.</label>
   </>}
  </>}
  {error&&<p className="error" role="alert">{error}</p>}
 </section>;
}
