"""Scripted exercise clock, not inferred capture times or real surveillance."""
from datetime import datetime
import asyncio
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from backend.core.schemas import CaseInput,SightingInput,FamiliarInput
from backend.core.operations_api import compute_search, rows, require, create_candidate, initial_anchor
from backend.db.models import Case,CameraNode,POI,SightingHypothesis,EvidenceEvent,SearchRun,OutreachRequest
from backend.db.session import transaction,record
from backend.db.evidence import append
from backend.core.live import broadcast
from backend.demo_data.seed_city import DEFAULT_CITY
from backend.vision.scanner import make_anchor,compare_frame,time_window
from backend.vision.synthetic import seed_frames
from backend.vision.forensics import solar_estimate,metadata
from backend.core.config import FRAME_DIR
from backend.geo.sar_engine import distance
router=APIRouter(prefix='/api/demo',tags=['Stage 5 scripted exercise'])
lock=asyncio.Lock()
DAY='2026-12-13'
def stamp(h): return f'{DAY}T{h}:00+08:00'
def inputs(sid,elapsed,rain=False,night=False): return dict(sighting_id=sid,elapsed_min=elapsed,online=False,rain_override=rain,night_override=night)
def state(key):
    with transaction() as s:
        require(s,Case,key)
        events=s.scalars(select(EvidenceEvent).where(EvidenceEvent.case_id==key,EvidenceEvent.event_type=='DEMO_STEP').order_by(EvidenceEvent.seq_num)).all()
        if not events: raise HTTPException(404,'Not a scripted exercise case')
        return dict(events[-1].metadata_json)
def log(key,step,clock,summary,**extra):
    data=dict(step=step,clock=clock,**extra)
    with transaction(write=True) as s: append(s,key,'DEMO_STEP',summary,data)
    return data

def start():
    from backend.main import create_case,add_sighting,add_familiar
    from datetime import date
    c=create_case(CaseInput(title='Live exercise / The missing backpack',child_age_bracket='7-9',city_id=DEFAULT_CITY)); key=c['id']
    f=seed_frames()[0]; lat,lng=3.1466,101.7113
    solar=solar_estimate(((338,287),(338,197)),((338,287),(400,287)),lat,lng,date.fromisoformat(DAY),480)
    a=add_sighting(key,SightingInput(lat=lat,lng=lng,timestamp_est=datetime.fromisoformat(stamp('16:45')),time_uncertainty_min=4,spatial_uncertainty_m=25,lighting_regime='DAYLIGHT',status='CONFIRMED',confidence_score=1,frame_path=f['frame_path'],bbox_json=f['bbox'],attributes_json={'source':'scripted operator assertion','metadata':'stripped; time supplied by exercise facilitator'}))
    with transaction(write=True) as s:
        append(s,key,'FORENSICS_REVIEWED','Metadata stripped; manual pin and scripted time supplied by exercise facilitator. Solar estimate withheld: no calibrated shadow.',{'metadata':metadata(FRAME_DIR/f['frame_path']),'solar':solar,'lat':lat,'lng':lng})
    add_familiar(key,FamiliarInput(label='Fictional school',place_type='school',lat=lat+.002,lng=lng+.002,weight=1.5))
    compute_search(key,inputs(a['id'],35))
    return {'case_id':key,**log(key,1,stamp('16:45'),'Daylight anchor; missing EXIF; manual exercise pin/time.',anchor_id=a['id'])}

def advance(key):
    st=state(key)
    if st['step']==1:
        with transaction() as s:
            a=record(require(s,SightingHypothesis,st['anchor_id'])); c=require(s,Case,key); cams=rows(s,CameraNode,CameraNode.city_id,c.city_id); pois=rows(s,POI,POI.city_id,c.city_id); run=require(s,SearchRun,key)
            ranked={p['id']:p for p in run.result['priorities']}; stations=[p for p in pois if p['place_type']=='transit_station']; possible=[cam for cam in cams if cam['tier']=='TIER_1_PUBLIC']; cam=min(possible,key=lambda cam:min(distance((cam['lng'],cam['lat']),(p['lng'],p['lat']),a['lat']) for p in stations)); spatial=ranked.get(cam['id'],{}).get('modeled_coverage_mass')
        matches=compare_frame(make_anchor(a),'dusk_dawn.png'); win=time_window(a,35,cam['clock_drift_uncertainty_min'])
        with transaction(write=True) as s:
            hit=create_candidate(s,key,cam,a,'dusk_dawn.png',matches[0],datetime.fromisoformat(stamp('17:20')).isoformat(),3,win,spatial,'SCRIPTED_TRANSIT_FIXTURE',dvr_timestamp=None)
            append(s,key,'DEMO_ARCHIVE','Scripted dusk exposure, not astronomical dusk; facilitator supplied corrected capture time.',{'camera_id':cam['id'],'lat':cam['lat'],'lng':cam['lng'],'candidate_id':hit['id'],'scores':[m['match']['score'] for m in matches]})
        return log(key,2,stamp('17:20'),'Transit candidate ready; review before advancing.',anchor_id=a['id'],candidate_id=hit['id'])
    if st['step']==2:
        with transaction() as s:
            h=require(s,SightingHypothesis,st['candidate_id'])
            if h.status!='CONFIRMED': raise HTTPException(409,'Confirm the scripted transit candidate first. If rejected, restart the scenario.')
            sid=h.id
        result=compute_search(key,inputs(sid,130,True,True))
        with transaction(write=True) as s:
            # Earlier pending drafts are exercise requests for the old window; expire them logically and draft refreshed requests.
            from backend.agents.outreach_agent import draft_batch
            from backend.db.models import OutreachWindow
            old=s.scalars(select(OutreachRequest).where(OutreachRequest.case_id==key)).all()
            # Keep history, but only offer drafts with the new origin/window. Choose fresh venues where possible.
            pending=[r for r in old if r.status=='PENDING_APPROVAL' and s.get(OutreachWindow,r.id).anchor_id==sid]
            if not pending: raise HTTPException(409,'No fresh venue draft available; restart the exercise.')
            rid=pending[0].id
            append(s,key,'DEMO_WEATHER','Scripted rain and IR/night context; not a live Open-Meteo observation.',{'rain':True,'night':True,'shelter_mixture':result['shelter_mixture'],'request_id':rid})
        return log(key,3,stamp('19:30'),'Rain and night sheltering active; approve highlighted venue, then submit the IR fixture.',anchor_id=st['anchor_id'],candidate_id=sid,request_id=rid)
    raise HTTPException(409,'Final demo phase: approve the venue and upload the Night IR fixture through its portal.')
@router.post('/scenario')
async def launch():
    async with lock: out=await run_in_threadpool(start)
    await broadcast(out['case_id']); return out
@router.get('/scenario/{key}')
def status(key:str): return state(key)
@router.post('/scenario/{key}/advance')
async def step(key:str):
    async with lock: out=await run_in_threadpool(advance,key)
    await broadcast(key); return out
