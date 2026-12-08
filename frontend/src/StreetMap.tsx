import {useEffect,useRef,useState} from 'react';
import type {Map as LeafletMap} from 'leaflet';
import 'leaflet/dist/leaflet.css';
import {Incident,label,locationLabel} from './api';

export function StreetMap({items,center}:{items:Incident[];center?:[number,number]}){
 const container=useRef<HTMLDivElement>(null),map=useRef<LeafletMap|null>(null);const [enabled,setEnabled]=useState(false),[error,setError]=useState('');
 useEffect(()=>{if(!enabled||!container.current)return;let disposed=false;setError('');
  void import('leaflet').then(L=>{if(disposed||!container.current)return;const view=L.map(container.current,{scrollWheelZoom:false}).setView([30.4,69.3],5);map.current=view;
   L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',updateWhenIdle:true,keepBuffer:1}).on('tileerror',()=>{if(!disposed)setError('Street tiles could not load. Incident locations and the list remain available.');}).addTo(view);
   const mapped=items.filter((item):item is Incident&{latitude:number;longitude:number}=>item.latitude!=null&&item.longitude!=null);
   for(const item of mapped){const content=document.createElement('div'),link=document.createElement('a'),status=document.createElement('p');link.href='#/app/incidents/'+encodeURIComponent(item.id);link.textContent=item.title;status.textContent=label(item.status)+' · '+item.latitude+', '+item.longitude;const description=document.createElement('p'),details=document.createElement('p');description.textContent=item.description;details.textContent=label(item.category)+' · Preliminary severity: '+label(item.assessment?.priority||'unassessed')+' · '+new Date(item.created_at).toLocaleDateString()+' · '+locationLabel(item);content.append(link,status,details,description);L.circleMarker([item.latitude,item.longitude],{radius:8,color:'#173d31',weight:2,fillColor:'#c5f57c',fillOpacity:1}).bindPopup(content).addTo(view);}
   if(center)view.setView(center,14);else if(mapped.length)view.fitBounds(L.latLngBounds(mapped.map(i=>[i.latitude,i.longitude] as [number,number])),{padding:[30,30],maxZoom:15});
  }).catch(()=>{if(!disposed)setError('The map could not load. Refresh the page to retry.');});
  return()=>{disposed=true;map.current?.remove();map.current=null;};
 },[enabled,items,center?.[0],center?.[1]]);
 return <div className="street-map-panel">{!enabled?<div className="map-intro"><h3>Explore the street map</h3><p>Load OpenStreetMap tiles to see roads around your observations. The tile service receives your IP address and the area you view; incident text stays in CivicLens.</p><button className="button button-ink" onClick={()=>setEnabled(true)}>Load street map</button></div>:<><div ref={container} className="street-map" role="region" aria-label="Interactive incident street map"/><div className="map-caption"><span>Drag to pan. Use + / − to zoom. Select a marker to open its record.</span><button onClick={()=>setEnabled(false)}>Unload street map</button><a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noreferrer">Report a map issue ↗</a></div></>}{error&&<p className="error" role="alert">{error}</p>}</div>;
}
