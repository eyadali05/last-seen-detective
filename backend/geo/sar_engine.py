"""Network-constrained synthetic exercise distribution, not validated ISRID statistics."""
from datetime import datetime,timezone,timedelta
import math, hashlib, os
from pathlib import Path
import networkx as nx
import numpy as np
import httpx
from shapely.geometry import Point, mapping
from shapely.ops import unary_union,transform
from backend.core.config import DATA_DIR
from backend.geo.grid import offset
from backend.vision.forensics import solar_position

PROFILES={'1-3':(.4,.55),'4-6':(.6,.65),'7-9':(.8,.75),'10-12':(1.,.85),'13-15':(1.2,.95),'UNKNOWN':(.8,1.)}
ALIASES={'0-3':'1-3','7-12':'7-9','13-17':'13-15'}

def weather(lat,lng,when,online):
    if when is None: return {'source':'unknown time','rain_mm':None,'temperature_c':None,'night':None,'sunrise':None,'sunset':None}
    t=when.astimezone(timezone.utc); e,_,_=solar_position(lat,lng,t); out={'source':'solar calculation only','rain_mm':None,'temperature_c':None,'night':e<-.833,'sunrise':None,'sunset':None}
    try:
        from astral import Observer
        from astral.sun import sun
        ss=sun(Observer(lat,lng),date=t.date(),tzinfo=timezone.utc);out.update(sunrise=ss['sunrise'].isoformat(),sunset=ss['sunset'].isoformat())
    except (ImportError,ValueError): pass
    if online:
        try:
            historical=t.date()<(datetime.now(timezone.utc).date()-timedelta(days=5)); endpoint='https://archive-api.open-meteo.com/v1/archive' if historical else 'https://api.open-meteo.com/v1/forecast'
            q={'latitude':lat,'longitude':lng,'start_date':t.date().isoformat(),'end_date':t.date().isoformat(),'hourly':'precipitation,temperature_2m','daily':'sunrise,sunset','timezone':'UTC'}
            r=httpx.get(endpoint,params=q,timeout=5); r.raise_for_status(); d=r.json(); hours=d['hourly']; i=min(range(len(hours['time'])),key=lambda i:abs((datetime.fromisoformat(hours['time'][i]).replace(tzinfo=timezone.utc)-t).total_seconds())); daily=d['daily']; out.update(source='Open-Meteo archive' if historical else 'Open-Meteo forecast',rain_mm=hours['precipitation'][i],temperature_c=hours['temperature_2m'][i],sunrise=daily['sunrise'][0]+'Z' if daily['sunrise'][0] else None,sunset=daily['sunset'][0]+'Z' if daily['sunset'][0] else None)
        except Exception as e: out.update(source='default dry-weather exercise assumption (not an observation)',rain_mm=0.,temperature_c=None,warning='Weather unavailable: '+type(e).__name__) 
    return out

def synthetic_graph(city):
    g=nx.Graph(); lat,lng=city['lat'],city['lng']; features=city['roads']['features']
    for f in features:
        coords=f['geometry']['coordinates']; prev=None
        for lon,la in coords:
            n=(round(lon,7),round(la,7)); g.add_node(n,x=lon,y=la)
            if prev is not None: g.add_edge(prev,n,length=distance(prev,n,lat))
            prev=n
    return g

def distance(a,b,lat): return math.hypot((a[0]-b[0])*111320*math.cos(math.radians(lat)),(a[1]-b[1])*110574)
def graph(city,online):
    if online:
        try:
            import osmnx as ox
            key=hashlib.sha256(f"{city['lat']:.5f},{city['lng']:.5f}".encode()).hexdigest()[:16]; path=DATA_DIR/('walk-'+key+'.graphml'); ox.settings.requests_timeout=8; ox.settings.use_cache=True; ox.settings.cache_folder=str(DATA_DIR/'osm-cache')
            if path.exists(): g=ox.load_graphml(path)
            else:
                g=ox.graph_from_point((city['lat'],city['lng']),dist=1100,network_type='walk'); ox.save_graphml(g,path)
            return g.to_undirected(),'OSM walk network (fictional camera overlay)'
        except Exception as e: return synthetic_graph(city),'synthetic fallback: '+type(e).__name__
    return synthetic_graph(city),'synthetic grid'

def entropy(p): return -sum(x*math.log2(x) for x in (p,1-p) if x>0)
def search(city,cameras,pois,familiar,sighting,age,elapsed,online=False,rain_override=None,night_override=None,history=None,cleared=None):
    g,source=graph(city,online); lat=city['lat']; nodes=list(g.nodes); xy={n:(float(g.nodes[n]['x']),float(g.nodes[n]['y'])) for n in nodes}; near=lambda p:min(nodes,key=lambda n:distance(xy[n],(p['lng'],p['lat']),lat)); p0=(sighting['lng'],sighting['lat']); origin=near(sighting); offset_m=distance(xy[origin],p0,lat)
    if offset_m>400: raise ValueError('Sighting is outside the modeled road network; choose a pin inside the exercise zone.')
    speed,spread=PROFILES[ALIASES.get(age,age) if ALIASES.get(age,age) in PROFILES else 'UNKNOWN']; timestamp=sighting.get('timestamp_est'); when=datetime.fromisoformat(timestamp)+timedelta(minutes=elapsed) if timestamp else None; wx=weather(lat,city['lng'],when,online); rain=(rain_override if rain_override is not None else (wx['rain_mm'] or 0)>0); night=night_override if night_override is not None else wx['night']; shelter_fraction=min(.85,.15+max(0,elapsed-60)*.008+(.25 if rain else 0)+(.20 if night else 0))
    spatial=sighting.get('spatial_uncertainty_m',0); tu=sighting.get('time_uncertainty_min',0); starts=sorted(nodes,key=lambda n:distance(xy[n],p0,lat)); starts=[n for n in starts if distance(xy[n],p0,lat)<=max(spatial,offset_m+1)][:24] or [origin]; dists=nx.multi_source_dijkstra_path_length(g,starts,weight='length')
    from backend.geo.recalibration import recalibrate,attenuation
    motion=recalibrate(g,city,history or [],sighting,pois)
    if motion['status']=='RECALIBRATED' and motion['speed_interval_mps'][0]>0 and motion['speed_mps']<=1.8:
        speed=.5*speed+.5*max(.25,motion['speed_mps'])
    heading=motion['heading_deg']
    direction=np.ones(len(nodes))
    if heading is not None:
        for i,n in enumerate(nodes):
            dx=(xy[n][0]-p0[0])*math.cos(math.radians(lat)); dy=xy[n][1]-p0[1]
            if dx or dy: direction[i]=.6+.8*(1+math.cos(math.atan2(dx,dy)-math.radians(heading)))/2
    # Model an elapsed-time scenario, integrating three bounded time alternatives when a timestamp exists.
    scenarios=[max(0,elapsed-tu),elapsed,min(360,elapsed+tu)] if timestamp else [elapsed]; weights=np.zeros(len(nodes)); attractions={}; shelter=set()
    for p in pois:
        n=near(p); attractions[n]=attractions.get(n,0)+.6
        if p.get('sheltered'): shelter.add(n)
    for p in familiar:
        n=near(p); attractions[n]=attractions.get(n,0)+min(5,p['weight'])*1.4
    for minutes in scenarios:
        reach=max(70,speed*minutes*60*1.5); scale=max(70,speed*minutes*60*spread); scores=np.array([math.exp(-.5*(dists.get(n,float('inf'))/scale)**2)*(1+attractions.get(n,0)) if dists.get(n,float('inf'))<=reach else 0. for n in nodes]); scores*=direction; scores/=max(scores.sum(),1e-12); weights+=scores/len(scenarios)
    shelters=np.array([w if n in shelter else 0 for n,w in zip(nodes,weights)]); effective=0.
    if shelters.sum()>0: weights=(1-shelter_fraction)*weights+shelter_fraction*shelters/shelters.sum(); effective=shelter_fraction
    # A small, explicitly hypothetical transit mixture; no real route feeds or timetable claims.
    branches=motion['transit_branches'] if elapsed>=10 else []
    if branches:
        transit=np.array([sum(math.exp(-.5*(distance(xy[n],(b['lng'],b['lat']),lat)/150)**2) for b in branches) for n in nodes]); weights=.85*weights+.15*transit/transit.sum()
    factors,pruning=attenuation(g,xy,origin,starts,cleared or [],lat,timestamp,elapsed)
    weights*=np.array([factors[n] for n in nodes]); weights/=weights.sum(); ranked=sorted(range(len(nodes)),key=lambda i:(-weights[i],str(nodes[i]))); features=[]; quantiles=[]; chosen=set(); running=0.; idx=0
    # Buffer network nodes in a local metric plane; polygons represent high-mass node sets, not precise boundaries.
    sx=111320*math.cos(math.radians(lat)); sy=110574; ref=city['lng'],lat
    local=lambda p:((p[0]-ref[0])*sx,(p[1]-ref[1])*sy)
    for q in [.25,.5,.75,.95]:
        while running<q and idx<len(ranked):
            i=ranked[idx]; idx+=1; chosen.add(i); running+=float(weights[i])
        poly=unary_union([Point(*local(xy[nodes[i]])).buffer(70,quad_segs=5) for i in chosen]); geo=transform(lambda x,y,z=None:(np.asarray(x)/sx+ref[0],np.asarray(y)/sy+ref[1]),poly)
        features.append({'type':'Feature','properties':{'quantile':int(q*100),'mass':round(running,4)},'geometry':mapping(geo)}); quantiles.append({'quantile':int(q*100),'mass':round(running,4),'nodes':len(chosen),'max_network_distance_m':round(max(dists.get(nodes[i],0) for i in chosen))})
    priorities=[]
    for c in cameras:
        pos=(c['lng'],c['lat']); covered=[i for i in chosen if distance(xy[nodes[i]],pos,lat)<=115]
        if not covered: continue
        mass=float(sum(weights[i] for i in covered)); reliability=.75 if c['tier']=='TIER_1_PUBLIC' else .55 if c['tier']=='TIER_2_COMMERCIAL' else .35; reliability*=1/(1+c['clock_drift_uncertainty_min']/60); # binary observation with erasure probability
        eig=reliability*entropy(mass)
        priorities.append({'id':c['id'],'name':c['name'],'tier':c['tier'],'expected_information_gain_bits':round(eig,5),'modeled_coverage_mass':round(mass,5),'clock_uncertainty_min':c['clock_drift_uncertainty_min'],'action':{'TIER_1_PUBLIC':'Simulated scan','TIER_2_COMMERCIAL':'Coordinator approval','TIER_3_PRIVATE':'Authorized request only'}[c['tier']]})
    priorities.sort(key=lambda x:-x['expected_information_gain_bits'])
    return {'motion':motion,'pruning':pruning,'graph_source':source,'profile':{'age':age,'speed_mps':speed,'dispersion_factor':spread,'calibration':'Illustrative ISRID-inspired, not published urban quantiles'},'elapsed_min':elapsed,'elapsed_scenarios_min':scenarios,'weather':wx,'rain_used':rain,'night_used':night,'shelter_mixture':round(effective,3),'rings':{'type':'FeatureCollection','features':features[::-1]},'quantiles':quantiles,'priorities':priorities,'node_count':len(nodes),'warnings':['Conditional distribution within finite modeled network; outer mass or travel beyond boundary is not represented.','Camera coverage and reliability are assumed; EIG is binary observation entropy times modeled reliability, not measured camera coverage.','Unknown time requires explicit elapsed scenario, not inferred current time; timestamp uncertainty is applied only when a timestamp is supplied.','No real camera feeds, identities or dispatch.']}
