"""Real coordinate queries; SQLite fallback is spherical, not a PostGIS test."""
from math import radians,sin,cos,asin,sqrt
import os
from typing import Literal
import httpx
from pydantic import Field,ValidationError
from sqlalchemy import select,func,text
from .models import Incident
from .schemas import Input


class PlaceMatch(Input):
    lat:float=Field(ge=-90,le=90,allow_inf_nan=False)
    lon:float=Field(ge=-180,le=180,allow_inf_nan=False)
    formatted:str=Field(min_length=1,max_length=350)
    precision:Literal['place','approximate']='approximate'
    city:str|None=Field(default=None,max_length=120)


def search_places(query,key):
    with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as client:
        response=client.get('https://api.geoapify.com/v1/geocode/search',params={
            'text':query,'filter':'countrycode:pk','limit':5,'format':'json','apiKey':key
        })
        response.raise_for_status()
        data=response.json()
    rows=data.get('results',[]) if isinstance(data,dict) else []
    matches=[]
    for row in rows[:5]:
        if not isinstance(row,dict) or row.get('country_code')!='pk':continue
        rank=row.get('rank')
        confidence=rank.get('confidence') if isinstance(rank,dict) else None
        specific=row.get('result_type') in ('amenity','building') and isinstance(confidence,(int,float)) and confidence>=0.7
        place={name:row.get(name) for name in ('lat','lon','formatted','city')}
        try:matches.append(PlaceMatch.model_validate(place|{'precision':'place' if specific else 'approximate'}))
        except ValidationError:continue
    return matches


def geocoding_key():
    return os.getenv('GEOAPIFY_API_KEY','').strip()

def haversine(lat1,lon1,lat2,lon2):
    if None in (lat1,lon1,lat2,lon2):
        return None
    a,b=radians(lat1),radians(lat2)
    value=sin((b-a)/2)**2+cos(a)*cos(b)*sin(radians(lon2-lon1)/2)**2
    return 6371008.8*2*asin(sqrt(max(0,min(1,value))))

def nearby(db,latitude,longitude,radius_m,limit,offset,category=None,status=None,exclude=None,since=None,active_only=False):
    if latitude is None or longitude is None:
        return {'items':[],'total':0,'limit':limit,'offset':offset,'distance_method':'location_unverified'}
    if db.bind.dialect.name=='postgresql':
        point='ST_SetSRID(ST_MakePoint(:longitude,:latitude),4326)::geography'
        clauses=[f'ST_DWithin(location,{point},:radius)']
        params={'latitude':latitude,'longitude':longitude,'radius':radius_m,'limit':limit,'offset':offset}
        for name,value in [('category',category),('status',status)]:
            if value:
                clauses.append(f'{name} = :{name}');params[name]=value
        if exclude:
            clauses.append('id != :exclude');params['exclude']=exclude
        if since:
            clauses.append('created_at >= :since');params['since']=since
        if active_only:
            clauses.append("status NOT IN ('resolved','rejected')")
        where=' AND '.join(clauses)
        total=db.execute(text(f'SELECT COUNT(*) FROM incidents WHERE {where}'),params).scalar()
        rows=db.execute(text(f'SELECT id,ST_Distance(location,{point}) AS distance_m FROM incidents WHERE {where} ORDER BY distance_m,id LIMIT :limit OFFSET :offset'),params).all()
        method='postgis_spheroid'
    else:
        distance=func.distance_m(Incident.latitude,Incident.longitude,latitude,longitude)
        query=select(Incident.id,distance.label('distance_m')).where(distance<=radius_m)
        if category:
            query=query.where(Incident.category==category)
        if status:
            query=query.where(Incident.status==status)
        if exclude:
            query=query.where(Incident.id!=exclude)
        if since:
            query=query.where(Incident.created_at>=since)
        if active_only:
            query=query.where(Incident.status.notin_(['resolved','rejected']))
        total=db.scalar(select(func.count()).select_from(query.subquery()))
        rows=db.execute(query.order_by(distance,Incident.id).offset(offset).limit(limit)).all()
        method='spherical_haversine'
    records={record.id:record for record in db.scalars(select(Incident).where(Incident.id.in_([row[0] for row in rows]))).all()}
    return {'items':[{'incident':records[row[0]],'distance_m':row[1]} for row in rows],'total':total,'limit':limit,'offset':offset,'distance_method':method}
