import argparse, hashlib, random
from sqlalchemy import select
from backend.core.config import DEFAULT_LAT, DEFAULT_LNG
from backend.db.models import City,CameraNode,POI
from backend.db.session import init_db, transaction, record
from backend.geo.grid import offset,roads
from backend.agents.policy import policy
from backend.vision.synthetic import seed_frames

def city_key(lat,lng): return 'demo-'+hashlib.sha256(f'{lat:.5f},{lng:.5f}'.encode()).hexdigest()[:12]
DEFAULT_CITY=city_key(DEFAULT_LAT,DEFAULT_LNG)
def seed_city(lat=DEFAULT_LAT,lng=DEFAULT_LNG,label='Bukit Bintang • Synthetic Zone'):
    if not (-75<=lat<=75 and -179.9<=lng<=179.9): raise ValueError('Demo grid requires latitude ±75 and longitude ±179.9.')
    lat,lng=round(lat,5),round(lng,5); key=city_key(lat,lng); frames=seed_frames(); rng=random.Random(key)
    with transaction(write=True) as s:
        if not s.get(City,key):
            s.add(City(id=key,label=label,lat=lat,lng=lng,roads=roads(lat,lng))); s.flush()
            poi_types=['park','playground','convenience_store','transit_station','mall','covered_walkway','fast_food','pharmacy']
            for i in range(24):
                kind=poi_types[i%len(poi_types)]; x,y=offset(lat,lng,rng.randint(-540,540),rng.randint(-540,540))
                s.add(POI(id=f'{key}-p{i+1:02}',city_id=key,label=f'Demo {kind.replace("_"," ").title()} {i+1:02}',place_type=kind,lat=y,lng=x,sheltered=kind not in ('park','playground')))
            tiers=[('TIER_1_PUBLIC',20,['Junction','Pedestrian crossing','Transit entrance']),('TIER_2_COMMERCIAL',23,['Cafe','Mini market','Mall entrance','Pharmacy']),('TIER_3_PRIVATE',12,['Residence perimeter','Bank exterior','Office lobby'])]
            i=0
            for tier,count,types in tiers:
                for j in range(count):
                    i+=1; x,y=offset(lat,lng,rng.randint(-590,590),rng.randint(-590,590)); typ=types[j%len(types)]; p=policy(tier)
                    s.add(CameraNode(id=f'{key}-c{i:02}',city_id=key,name=f'Demo {typ} {i:02}',tier=tier,lat=y,lng=x,organization=f'Fictional {typ} Operator',contact_info=f'camera{i:02}@example.invalid',clock_drift_uncertainty_min=rng.randint(2,25),stream_status=p['stream_status'],mock_feed_path=frames[(i-1)%len(frames)]['frame_path']))
            s.flush()
        cams=s.scalars(select(CameraNode).where(CameraNode.city_id==key)).all(); pois=s.scalars(select(POI).where(POI.city_id==key)).all()
        return {'city':record(s.get(City,key)),'camera_count':len(cams),'poi_count':len(pois),'synthetic':True}

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--lat',type=float,default=DEFAULT_LAT); p.add_argument('--lng',type=float,default=DEFAULT_LNG); p.add_argument('--label',default='Synthetic urban zone'); a=p.parse_args(); init_db(); r=seed_city(a.lat,a.lng,a.label); print(r['city']['id'],r['camera_count'],'cameras;',r['poi_count'],'POIs')
