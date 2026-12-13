from backend.tests.test_stage1 import client,create
from backend.db.session import transaction
from backend.db.models import OutreachRequest
from backend.geo.recalibration import attenuation,recalibrate
from backend.geo.sar_engine import synthetic_graph
from datetime import datetime,timezone,timedelta
import networkx as nx

def setup(client,known=True):
    k=create(client); base='/api/cases/'+k
    stamp='2026-12-13T04:00:00+00:00' if known else None
    a=client.post(base+'/sightings',json={'lat':3.1466,'lng':101.7113,'frame_path':'daylight.png','status':'CONFIRMED','timestamp_est':stamp,'time_uncertainty_min':0,'spatial_uncertainty_m':25,'bbox_json':{'x':.49,'y':.54,'w':.08,'h':.27}}); assert a.status_code==201,a.text
    r=client.post(base+'/search',json={'elapsed_min':40,'sighting_id':a.json()['id']}); assert r.status_code==200,r.text
    return base,a.json(),r.json()

def test_scan_review_and_recalibrate(client):
    base,a,search=setup(client)
    with client.websocket_connect('/ws') as ws:
        ws.receive_json(); r=client.post(base+'/scan',json={'limit':4}); assert r.status_code==200,r.text; assert ws.receive_json()['type']=='CASE_UPDATED'
    hits=r.json()['candidates']; assert len(hits)==4; assert all(h['status']=='CANDIDATE' for h in hits)
    for h in hits:
        m=h['attributes_json']['match']; assert abs(sum(m['weights'].values())-1)<1e-6
        if h['lighting_regime'] in ('NIGHT_IR','DUSK_DAWN'): assert m['weights']['color']==0
        assert h['attributes_json']['window']['clock_drift_min']>=2
    assert client.post(base+'/scan',json={'limit':4}).json()['candidates']==[]
    h=hits[0]; r=client.post(base+'/sightings/'+h['id']+'/review',json={'decision':'CONFIRMED','timestamp_est':'2026-12-13T04:20:00Z','time_uncertainty_min':0}); assert r.status_code==200,r.text
    active=client.get(base+'/search/active').json(); assert active['sighting_id']==h['id']; assert active['motion']['status']=='RECALIBRATED'; assert active['motion']['speed_mps']>=0
    assert client.post(base+'/sightings/'+h['id']+'/review',json={'decision':'REJECTED'}).status_code==409
    cam=search['priorities'][0]['id']; r=client.post(base+'/clear-camera',json={'camera_id':cam,'start':'2026-12-13T04:20:00Z','end':'2026-12-13T05:00:00Z','coverage':.9,'note':'Verified fictional interval'}); assert r.status_code==200,r.text
    ev=client.get(base+'/evidence').json(); assert {'INITIAL_FRAME','ISOCHRONE_COMPUTED','CANDIDATE_FOUND','SIGHTING_CONFIRMED','CLOCK_SKEW_ADJUSTED','NEGATIVE_EVIDENCE'}<={e['event_type'] for e in ev}; assert client.get(base+'/evidence/verify').json()['valid']

def test_outreach_token_pdf_and_upload(client):
    base,a,search=setup(client); drafts=client.get(base+'/outreach').json(); assert drafts and all(r['status']=='PENDING_APPROVAL' for r in drafts)
    r=drafts[0]; path='/api/venue-upload/'+r['upload_token']; assert client.get(path).status_code==409
    assert client.post(base+'/outreach/'+r['id']+'/approve',json={'message':'no token'}).status_code==409
    assert client.post(base+'/outreach/'+r['id']+'/approve',json={}).json()['status']=='SENT'; assert client.get(path).status_code==200
    assert client.post(path,files={'file':('real.png',b'not a fixture','image/png')}).status_code==422
    f=client.get('/api/frames/night_ir.png').content
    with client.websocket_connect('/ws') as ws:
        ws.receive_json(); resp=client.post(path,files={'file':('fixture.png',f,'image/png')}); assert resp.status_code==200,resp.text; assert ws.receive_json()['type']=='CASE_UPDATED'
    assert client.get(path).status_code==409; assert client.post(path,files={'file':('fixture.png',f,'image/png')}).status_code==409
    assert any(x['status']=='FOOTAGE_RECEIVED' for x in client.get(base+'/outreach').json())
    tier3=next(c for c in client.get('/api/cameras').json() if c['tier']=='TIER_3_PRIVATE'); p=client.get(base+'/cameras/'+tier3['id']+'/preservation-pdf'); assert p.status_code==200,p.text; assert p.content.startswith(b'%PDF'); assert p.headers['content-type']=='application/pdf'
    assert client.get(base+'/cameras/'+r['camera_id']+'/preservation-pdf').status_code==422
    assert client.get(base+'/evidence/verify').json()['valid']
    second=drafts[1]; assert client.post(base+'/outreach/'+second['id']+'/approve',json={}).status_code==200
    with transaction(write=True) as s: s.get(OutreachRequest,second['id']).expires_at='2000-01-01T00:00:00Z'
    assert client.get('/api/venue-upload/'+second['upload_token']).status_code==410

def test_unknown_time_and_choke_point(client):
    base,a,search=setup(client,False); assert client.get(base+'/outreach').json()==[]; assert search['motion']['status']=='BASELINE'
    cam=next(c for c in client.get('/api/cameras').json() if c['tier']=='TIER_3_PRIVATE'); assert client.get(base+'/cameras/'+cam['id']+'/preservation-pdf').status_code==422
    g=nx.path_graph(4); nx.set_edge_attributes(g,125,'length'); xy={n:(101.7+n*.001,3.14) for n in g}; clear={'camera_id':'fake','lat':3.14,'lng':101.701,'start':'2026-12-13T04:00:00Z','end':'2026-12-13T04:30:00Z','coverage':1}
    factors,reports=attenuation(g,xy,0,[0],[clear],3.14,'2026-12-13T04:00:00Z',30); assert factors[0]==1 and factors[2]<1 and reports[0]['affected_nodes']==3
    factors,_=attenuation(g,xy,0,[0],[clear],3.14,'2026-12-13T05:00:00Z',30); assert all(v==1 for v in factors.values())
