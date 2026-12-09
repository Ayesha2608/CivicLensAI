import {useEffect,useRef,useState} from 'react';
import type {CircleMarker,Map as LeafletMap} from 'leaflet';
import {Field,useResource} from './OperationUI';
import {api,json} from './api';

type Point=[number,number];
type Place={lat:number;lon:number;formatted:string;precision?:'place'|'approximate';city?:string|null};
const cityCenters:Record<string,Point>={
 Lahore:[31.55,74.34],Karachi:[24.86,67.01],Islamabad:[33.69,73.06],
 Rawalpindi:[33.60,73.07],Faisalabad:[31.42,73.08],Multan:[30.16,71.52],
 Peshawar:[34.01,71.58],Quetta:[30.18,66.97]
};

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
 const latestPoint=useRef<Point|null>(null),areaCenter=useRef<Point|null>(null),locationRequest=useRef(0);
 const [city,setCity]=useState(''),[query,setQuery]=useState(''),[placeLabel,setPlaceLabel]=useState('');
 const [placeCity,setPlaceCity]=useState(''),[areaLabel,setAreaLabel]=useState('');
 const [results,setResults]=useState<Place[]|null>(null),[searching,setSearching]=useState(false);
 const searchSettings=useResource<{enabled:boolean}>('/geography/search-settings');

 function choose(lat:number,lon:number){
  setLatitude(String(lat));setLongitude(String(lon));setConfirmed(false);
 }

 useEffect(()=>{
  if(mode!=='pin'||!showMap||!container.current)return;
  let disposed=false;
  void import('leaflet').then(L=>{
   if(disposed||!container.current)return;
   const point=latestPoint.current;
   const view=L.map(container.current,{scrollWheelZoom:false}).setView(point||areaCenter.current||cityCenters[city]||[30.4,69.3],point?16:areaCenter.current||city?13:6);
   map.current=view;
   L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
    maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
   }).on('tileerror',()=>{if(!disposed)setError('Some street tiles could not load. You can still enter a location description or coordinates.');}).addTo(view);
   marker.current=L.circleMarker(point||[0,0],{radius:8,color:'#173d31',fillColor:'#c5f57c',fillOpacity:1});
   if(point)marker.current.addTo(view);
   view.on('click',event=>{
    const point=event.latlng.wrap();
    locationRequest.current++;setLocating(false);setAccuracy(null);
    setPlaceLabel('');setAreaLabel('');
    choose(point.lat,point.lng);
   });
  }).catch(()=>{if(!disposed)setError('The map could not load. Try another location option.');});
  return()=>{disposed=true;map.current?.remove();map.current=null;marker.current=null;};
 },[showMap,mode,city]);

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
   setPlaceLabel('');setPlaceCity('');setAreaLabel('');areaCenter.current=null;
   choose(position.coords.latitude,position.coords.longitude);
   map.current?.setView([position.coords.latitude,position.coords.longitude],16);
  },()=>{
   if(request!==locationRequest.current)return;
   setLocating(false);setError('Your location was unavailable. Allow location access or use another location option.');
  },{enableHighAccuracy:true,timeout:10000,maximumAge:0});
 }

 async function findPlaces(){
  if(query.trim().length<3||searching)return;
  setSearching(true);setError('');setResults(null);
  try{setResults(await api<Place[]>('/geography/search',json('POST',{query:query.trim()})));}
  catch(cause){setError((cause as Error).message);}
  finally{setSearching(false);}
 }

 function selectPlace(place:Place){
  locationRequest.current++;setLocating(false);setAccuracy(null);
  const point:Point=[place.lat,place.lon];
  const specific=place.precision==='place';
  setPlaceLabel(specific?place.formatted.slice(0,300):'');
  setPlaceCity(place.city||'');
  setAreaLabel(specific?'':place.formatted);
  setResults(null);
  areaCenter.current=specific?null:point;
  if(specific)choose(...point);
  else{setLatitude('');setLongitude('');setConfirmed(false);}
  map.current?.setView(point,specific?17:13);
  setShowMap(true);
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
   <Field name="guidance_city" title="City or district (optional)" minLength={2} maxLength={120} required={false}/>
   <p>Staff can use this description to investigate. A marker will appear after the location is confirmed.</p>
  </>:<>
   <Field name="map_city" title="Jump to a city">
    <select name="map_city" value={city} onChange={event=>{
     const next=event.target.value;
     setCity(next);
     if(next){
      locationRequest.current++;setLocating(false);setAccuracy(null);setPlaceLabel('');setPlaceCity('');setAreaLabel('');areaCenter.current=null;
      setLatitude('');setLongitude('');setConfirmed(false);setShowMap(true);
     }
    }}>
     <option value="">Choose a city</option>
     {Object.keys(cityCenters).map(name=><option key={name}>{name}</option>)}
    </select>
   </Field>
   {searchSettings.data?.enabled&&<>
    <Field name="place_query" title="Find a street or public landmark" required={false}>
     <input name="place_query" value={query} disabled={searching} maxLength={160} placeholder="e.g. Lahore Museum, Lahore"
      onChange={event=>{setQuery(event.target.value);setResults(null);}}
      onKeyDown={event=>{if(event.key==='Enter'){event.preventDefault();void findPlaces();}}}/>
    </Field>
    <button type="button" className="button button-outline" disabled={searching||query.trim().length<3} onClick={()=>void findPlaces()}>
     {searching?'Searching…':'Find on map'}
    </button>
    <p>Use a street or public landmark and check the suggested pin. <a href="https://www.geoapify.com/" target="_blank" rel="noreferrer">Search by Geoapify</a> receives the search text.</p>
    {results?.length===0&&<p role="status">No matches found. Try a nearby landmark or drop a pin.</p>}
    {!!results?.length&&results.every(place=>place.precision!=='place')&&<p role="status">Only approximate matches. Refine your search or open an area and drop a pin.</p>}
    {results?.map(place=><button type="button" className="button button-outline" key={place.formatted+place.lat+place.lon} onClick={()=>selectPlace(place)}>{place.precision==='place'?'':'View approximate area: '}{place.formatted}</button>)}
   </>}
   {searchSettings.data?.enabled===false&&allowDescription&&<button type="button" className="button button-outline" onClick={()=>{
    locationRequest.current++;setLocating(false);setError('');setMode('description');
   }}>Enter a street or landmark instead</button>}
   {areaLabel&&<p role="status">Showing {areaLabel}. Select the incident spot on the map.</p>}
   <input type="hidden" name="guidance_city" value={placeCity}/>
   {placeLabel&&<><p>Suggested place: {placeLabel}</p><input type="hidden" name="location_description" value={placeLabel}/></>}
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
     locationRequest.current++;setLocating(false);setAccuracy(null);setPlaceLabel('');setPlaceCity('');setAreaLabel('');setConfirmed(false);setLatitude(event.target.value);
    }}/></Field>
    <Field name="longitude" title="Longitude"><input name="longitude" type="number" step="any" min={-180} max={180} value={longitude} onChange={event=>{
     locationRequest.current++;setLocating(false);setAccuracy(null);setPlaceLabel('');setPlaceCity('');setAreaLabel('');setConfirmed(false);setLongitude(event.target.value);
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
