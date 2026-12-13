"""Conditional kinematics for the fictional network; never infer chronology from upload time."""
from datetime import datetime, timedelta
import math
import networkx as nx
from backend.geo.sar_engine import distance


def recalibrate(g, city, sightings, origin, pois):
    xy={n:(float(g.nodes[n]['x']),float(g.nodes[n]['y'])) for n in g}; lat=city['lat']
    near=lambda p:min(xy,key=lambda n:distance(xy[n],(p['lng'],p['lat']),lat))
    t=lambda p:datetime.fromisoformat(p['timestamp_est'])
    result={'status':'BASELINE','reason':'Need two confirmed, non-overlapping capture windows.','speed_mps':None,'speed_interval_mps':None,'heading_deg':None,'transit_branches':[]}
    if not origin.get('timestamp_est'): return result
    prev=[s for s in sightings if s['id']!=origin['id'] and s.get('timestamp_est') and t(s)<t(origin)]
    if not prev: return result
    a=max(prev,key=t); b=origin; dt=(t(b)-t(a)).total_seconds(); uncertainty=60*(a['time_uncertainty_min']+b['time_uncertainty_min'])
    if dt<=uncertainty: return {**result,'status':'AMBIGUOUS_TIME','reason':'Capture windows overlap; no directional or speed assumption applied.'}
    try: d=nx.shortest_path_length(g,near(a),near(b),weight='length')
    except nx.NetworkXNoPath: return {**result,'status':'DISCONNECTED','reason':'No pedestrian connection between sightings.'}
    v=d/dt; spatial=a['spatial_uncertainty_m']+b['spatial_uncertainty_m']; low=max(0,d-spatial)/(dt+uncertainty); high=(d+spatial)/(dt-uncertainty)
    dx=(b['lng']-a['lng'])*math.cos(math.radians(lat)); dy=b['lat']-a['lat']; bearing=(math.degrees(math.atan2(dx,dy))+360)%360 if distance((a['lng'],a['lat']),(b['lng'],b['lat']),lat)>spatial else None
    stations=[p for p in pois if p['place_type']=='transit_station']; nearest=sorted(stations,key=lambda p:distance((p['lng'],p['lat']),(b['lng'],b['lat']),lat)); branches=[]
    if len(nearest)>1 and (distance((nearest[0]['lng'],nearest[0]['lat']),(b['lng'],b['lat']),lat)<=180 or low>1.8):
        # Explicit fictional route connects the seeded station sequence, not a real transit schedule.
        route=sorted(stations,key=lambda p:p['id']); i=route.index(nearest[0]); branches=[{'from':route[i]['label'],'to':route[j]['label'],'lat':route[j]['lat'],'lng':route[j]['lng']} for j in (i-1,i+1) if 0<=j<len(route)]
    return {'status':'RECALIBRATED','reason':'Network pace estimate; spatial and clock uncertainty retained.','distance_m':round(d,2),'elapsed_seconds':dt,'speed_mps':round(v,3),'speed_interval_mps':[round(low,3),round(high,3)],'heading_deg':bearing,'transit_branches':branches,'previous_id':a['id'],'origin_id':b['id']}


def attenuation(g,xy,origin,starts,cleared,lat,origin_time,elapsed):
    """Only downweight routes for which removing the covered node materially lengthens the best path.
    A cleared camera is not evidence of impossibility. Alternative routes are preserved.
    """
    factors={n:1. for n in g}; reports=[]
    if not origin_time or elapsed<=0: return factors,reports
    start=datetime.fromisoformat(origin_time); end=start+timedelta(minutes=elapsed)
    base=nx.multi_source_dijkstra_path_length(g,starts,weight='length')
    for c in cleared:
        lo=datetime.fromisoformat(c['start']); hi=datetime.fromisoformat(c['end']); overlap=max(0,(min(end,hi)-max(start,lo)).total_seconds())/(elapsed*60)
        if overlap<=0: continue
        choke=min(xy,key=lambda n:distance(xy[n],(c['lng'],c['lat']),lat)); gap=distance(xy[choke],(c['lng'],c['lat']),lat)
        if gap>115 or choke in starts: continue
        view=nx.subgraph_view(g,filter_node=lambda n:n!=choke); alt=nx.multi_source_dijkstra_path_length(view,starts,weight='length'); impacted=0
        for n,d in base.items():
            if n==choke or alt.get(n,math.inf)>d+max(30,d*.15):
                factors[n]*=max(.25,1-.65*overlap*c['coverage']); impacted+=1
        reports.append({'camera_id':c['camera_id'],'affected_nodes':impacted,'window_overlap':round(overlap,3)})
    return factors,reports
