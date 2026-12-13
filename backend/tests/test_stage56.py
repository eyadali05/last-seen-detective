from backend.tests.test_stage1 import client

def test_complete_demo_and_briefing(client):
    r=client.post('/api/demo/scenario'); assert r.status_code==200,r.text
    demo=r.json(); key=demo['case_id']; base='/api/cases/'+key
    assert demo['step']==1
    e=client.get(base+'/evidence').json(); n=len(e)
    p=client.post(base+'/search/preview',json={'elapsed_min':120}); assert p.status_code==200,p.text
    assert len(client.get(base+'/evidence').json())==n
    assert client.get(base+'/search/active').json()['elapsed_min']==35
    assert not client.get(base+'/outreach').json()
    r=client.post('/api/demo/scenario/'+key+'/advance'); assert r.status_code==200,r.text
    sid=r.json()['candidate_id']; assert client.post('/api/demo/scenario/'+key+'/advance').status_code==409
    r=client.post(base+'/sightings/'+sid+'/review',json={'decision':'CONFIRMED'}); assert r.status_code==200,r.text
    assert client.get(base+'/search/active').json()['motion']['status']=='RECALIBRATED'
    r=client.post('/api/demo/scenario/'+key+'/advance'); assert r.status_code==200,r.text
    rid=r.json()['request_id']; active=client.get(base+'/search/active').json(); assert active['rain_used'] and active['night_used']; assert active['shelter_mixture']>.4
    r=next(r for r in client.get(base+'/outreach').json() if r['id']==rid); assert r['status']=='PENDING_APPROVAL'
    assert client.post(base+'/outreach/'+rid+'/approve',json={}).status_code==200
    f=client.get('/api/frames/night_ir.png').content
    r=client.post('/api/venue-upload/'+r['upload_token'],files={'file':('night_ir.png',f,'image/png')}); assert r.status_code==200,r.text
    hit=next(x for x in client.get(base).json()['sightings'] if x['id']==r.json()['sighting_id']); assert hit['attributes_json']['match']['weights']['color']==0 and hit['timestamp_est']
    assert client.get(base+'/evidence/verify').json()['valid']
    p=client.get(base+'/briefing-pdf'); assert p.status_code==200,p.text; assert p.content.startswith(b'%PDF')
    import os
    if os.getenv('LAST_SEEN_TEST_PDF'): open(os.environ['LAST_SEEN_TEST_PDF'],'wb').write(p.content)

def test_empty_scan_bounded_retry_and_weather_fallback(client,monkeypatch):
    from backend.core import operations_api
    from backend.geo import sar_engine
    from datetime import datetime,timezone
    calls=[]
    async def empty(anchor,cameras,priorities,origin,elapsed,limit):
        calls.append((origin['time_uncertainty_min'],limit));return [],[]
    monkeypatch.setattr(operations_api,'scan_ranked',empty)
    a=client.post('/api/demo/scenario').json(); key=a['case_id']; base='/api/cases/'+key
    r=client.post(base+'/scan',json={'limit':4}); assert r.status_code==200,r.text
    assert calls==[(4,4),(19,8)] and r.json()['widened_clock_window'] and r.json()['next_action']
    assert client.get(base+'/evidence/verify').json()['valid']
    def fail(*a,**kw): raise TimeoutError('offline')
    monkeypatch.setattr(sar_engine.httpx,'get',fail)
    w=sar_engine.weather(3.1466,101.7113,datetime(2026,12,13,tzinfo=timezone.utc),True)
    assert w['rain_mm']==0 and 'assumption' in w['source'] and 'TimeoutError' in w['warning']
