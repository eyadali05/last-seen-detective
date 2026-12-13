import os, tempfile
from pathlib import Path
# Keep tests entirely separate from operator data.
_TEMP=tempfile.TemporaryDirectory()
os.environ['LAST_SEEN_DATA_DIR']=_TEMP.name
from fastapi.testclient import TestClient
from backend.main import app
from backend.db.session import transaction
from backend.db.models import EvidenceEvent
from sqlalchemy import select
from concurrent.futures import ThreadPoolExecutor
import pytest

@pytest.fixture(scope='module')
def client():
    with TestClient(app) as c: yield c

def create(c):
    r=c.post('/api/cases',json={'title':'Fictional exercise','child_age_bracket':'7-12'}); assert r.status_code==201,r.text; return r.json()['id']
def test_seed(client):
    assert client.get('/api/health').json()['mode']=='SYNTHETIC_ONLY'
    cams=client.get('/api/cameras').json(); assert len(cams)==55
    assert [sum(c['tier']==t for c in cams) for t in ['TIER_1_PUBLIC','TIER_2_COMMERCIAL','TIER_3_PRIVATE']]==[20,23,12]
    assert all(2<=c['clock_drift_uncertainty_min']<=25 and c['contact_info'].endswith('@example.invalid') for c in cams)
    assert len(client.get('/api/pois').json())==24
    for f in client.get('/api/demo/frames').json():
        assert client.get(f['url']).content.startswith(b'\x89PNG')
    assert client.post('/api/demo/seed',json={}).json()['camera_count']==55
    r=client.post('/api/demo/seed',json={'lat':3.2,'lng':101.6,'label':'Other demo'}).json(); assert r['camera_count']==55
    assert len(client.get('/api/cameras',params={'city_id':r['city']['id']}).json())==55

def test_case_sighting_chain(client):
    k=create(client); base='/api/cases/'+k
    p={'lat':3.1466,'lng':101.7113,'frame_path':'night_ir.png','lighting_regime':'NIGHT_IR','status':'CANDIDATE','bbox_json':{'x':.4,'y':.2,'w':.2,'h':.3}}
    r=client.post(base+'/sightings',json=p); assert r.status_code==201,r.text; assert r.json()['timestamp_est'] is None
    r=client.post(base+'/sightings',json={**p,'timestamp_est':'2026-12-13T15:00:00'}); assert r.status_code==422
    assert client.post(base+'/sightings',json={**p,'bbox_json':{'x':.9,'y':.1,'w':.5,'h':.2}}).status_code==422
    assert client.post(base+'/familiar-places',json={'label':'Demo school','lat':3.14,'lng':101.71,'place_type':'school'}).status_code==201
    cam=client.get('/api/cameras').json()[0]['id']; assert client.post(base+'/evidence',json={'event_type':'NEGATIVE_EVIDENCE','camera_id':cam,'summary':'Demo coverage review','note':'Synthetic window only'}).status_code==201
    assert len(client.get(base).json()['sightings'])==1
    v=client.get(base+'/evidence/verify').json(); assert v['valid'] and v['checked']==4 and v['frame_checks'][0]['valid']
    with transaction(write=True) as s:
        e=s.scalar(select(EvidenceEvent).where(EvidenceEvent.case_id==k,EvidenceEvent.seq_num==2)); e.summary='tampered'
    v=client.get(base+'/evidence/verify').json(); assert not v['valid'] and v['first_invalid_seq']==2

def test_websocket_and_concurrent_append(client):
    k=create(client); base='/api/cases/'+k; cam=client.get('/api/cameras').json()[0]['id']
    payload={'event_type':'CLOCK_SKEW_ADJUSTMENT','camera_id':cam,'summary':'Demo clock review','note':'Clock uncertain'}
    with client.websocket_connect('/ws') as ws:
        assert ws.receive_json()['type']=='CONNECTED'
        assert client.post(base+'/evidence',json=payload).status_code==201
        assert ws.receive_json()['case_id']==k
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:client.post(base+'/evidence',json=payload).status_code,range(8)))
    assert results==[201]*8
    assert client.get(base+'/evidence/verify').json()['checked']==10
    assert client.get(base+'/evidence/verify').json()['valid']
