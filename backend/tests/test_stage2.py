from backend.tests.test_stage1 import client,create
from backend.vision.forensics import solar_position
from datetime import datetime,timezone
import pytest

def test_forensics_and_upload(client):
    fixtures=client.get('/api/demo/frames').json()
    for f in fixtures:
        img=client.get(f['url']).content
        r=client.post('/api/vision/upload',files={'file':('original.png',img,'image/png')}); assert r.status_code==200,r.text
        assert r.json()['id']==f['id']
        r=client.post('/api/vision/forensics',json={'frame_path':f['frame_path']}); assert r.status_code==200,r.text
        d=r.json(); print(f['lighting_regime'],d['lighting']['regime'],d['lighting']['mean_luminance']); assert d['metadata']['timestamp'] is None and d['metadata']['gps'] is None
        assert d['lighting']['regime']==f['lighting_regime']; assert len(d['lighting']['histogram'])==16
    assert client.post('/api/vision/upload',files={'file':('bad.png',b'other','image/png')}).status_code==422

def test_matching(client):
    f=client.get('/api/demo/frames').json(); b=[.49,.54,.57,.81]
    payload={'anchor':'daylight.png','candidate':'night_ir.png','anchor_bbox':b,'candidate_bbox':b}
    for candidate in ['daylight.png','dusk_dawn.png','night_rgb.png','night_ir.png']:
        r=client.post('/api/vision/match',json={**payload,'candidate':candidate}); assert r.status_code==200,r.text; d=r.json(); assert 0<=d['score']<=1 and abs(sum(d['weights'].values())-1)<1e-6
        if candidate in ('dusk_dawn.png','night_ir.png'): assert d['weights']['color']==0
        if candidate=='daylight.png': assert d['score']>.99
    assert client.post('/api/vision/match',json={**payload,'anchor_bbox':[0,0,2,2]}).status_code==422

def test_solar(client):
    p={'lat':3.1466,'lng':101.7113,'day':'2026-12-13','utc_offset_min':480,'object_line':[[50,100],[50,50]],'shadow_line':[[50,100],[100,100]]}
    r=client.post('/api/vision/solar',json=p); assert r.json()['status']=='NEEDS_CALIBRATION'
    r=client.post('/api/vision/solar',json={**p,'scale_ratio':1}); assert r.status_code==200,r.text; d=r.json(); assert d['status']=='CONDITIONAL_ESTIMATE' and len(d['windows'])>=1 and len(d['transitions'])==2

def test_search(client):
    k=create(client); base='/api/cases/'+k
    assert client.post(base+'/search',json={}).status_code==422
    sight=client.post(base+'/sightings',json={'lat':3.1466,'lng':101.7113,'frame_path':'daylight.png','status':'CONFIRMED','spatial_uncertainty_m':50}).json()
    p={'elapsed_min':30,'sighting_id':sight['id'],'rain_override':False,'night_override':False}
    r=client.post(base+'/search',json=p); assert r.status_code==200,r.text; d=r.json(); assert d['graph_source']=='synthetic grid' and d['node_count']==121; assert d['weather']['night'] is None
    assert [q['quantile'] for q in d['quantiles']]==[25,50,75,95]
    assert all(q['mass']>=q['quantile']/100 for q in d['quantiles']); assert len(d['rings']['features'])==4
    assert d['priorities']; assert all(d['priorities'][i]['expected_information_gain_bits']>=d['priorities'][i+1]['expected_information_gain_bits'] for i in range(len(d['priorities'])-1))
    wet=client.post(base+'/search',json={**p,'rain_override':True,'night_override':True}).json(); assert wet['shelter_mixture']>d['shelter_mixture']
    assert client.get(base+'/evidence/verify').json()['valid']
