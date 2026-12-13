from contextlib import asynccontextmanager
from datetime import timezone
import hashlib,uuid
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from backend.core.config import FRAME_DIR,ORIGINS
from backend.core.schemas import CityInput,CaseInput,SightingInput,FamiliarInput,EvidenceInput
from backend.db.models import Case,City,CameraNode,POI,SightingHypothesis,FamiliarPlace,EvidenceEvent,SearchRun
from backend.db.session import init_db,transaction,record
from backend.db.evidence import append,verify,now
from backend.demo_data.seed_city import seed_city,DEFAULT_CITY
from backend.vision.synthetic import seed_frames
from backend.agents.policy import policy

@asynccontextmanager
async def lifespan(app):
    await run_in_threadpool(init_db); await run_in_threadpool(seed_city); yield
app=FastAPI(title='LAST SEEN • Stages 1-6',version='6.0.0',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=ORIGINS,allow_credentials=False,allow_methods=['GET','POST'],allow_headers=['Content-Type'])
from backend.core.live import clients,broadcast
@app.websocket('/ws')
async def ws_endpoint(ws:WebSocket):
    if ws.headers.get('origin') not in ORIGINS and ws.headers.get('origin') is not None:
        await ws.close(code=1008); return
    await ws.accept(); clients.add(ws)
    try:
        await ws.send_json({'type':'CONNECTED'})
        while True: await ws.receive_text()
    except WebSocketDisconnect: pass
    finally: clients.discard(ws)
def require(s,model,key):
    obj=s.get(model,key)
    if obj is None: raise HTTPException(404,'Resource not found')
    return obj
def all_for(s,model,column,key): return [record(x) for x in s.scalars(select(model).where(column==key).order_by(model.id)).all()]
def events_for(s,key): return s.scalars(select(EvidenceEvent).where(EvidenceEvent.case_id==key).order_by(EvidenceEvent.seq_num)).all()
@app.get('/api/health')
def health(): return {'status':'ok','stage':6,'mode':'SYNTHETIC_ONLY','default_city_id':DEFAULT_CITY}
@app.post('/api/demo/seed')
def seed(body:CityInput): return seed_city(body.lat,body.lng,body.label)
@app.get('/api/cities')
def cities():
    with transaction() as s: return [record(c) for c in s.scalars(select(City).order_by(City.id)).all()]
@app.get('/api/cameras')
def cameras(city_id:str=DEFAULT_CITY):
    with transaction() as s:
        require(s,City,city_id); return [{**c,**policy(c['tier'])} for c in all_for(s,CameraNode,CameraNode.city_id,city_id)]
@app.get('/api/pois')
def pois(city_id:str=DEFAULT_CITY):
    with transaction() as s:
        require(s,City,city_id); return all_for(s,POI,POI.city_id,city_id)
@app.get('/api/demo/frames')
def frames(): return seed_frames()
@app.get('/api/frames/{name}')
def frame(name:str):
    allowed={f['frame_path'] for f in seed_frames()}
    if name not in allowed: raise HTTPException(404,'Unknown synthetic frame')
    return FileResponse(FRAME_DIR/name,media_type='image/png')
@app.get('/api/cases')
def cases():
    with transaction() as s: return [record(c) for c in s.scalars(select(Case).order_by(Case.created_at.desc())).all()]
def create_case(body):
    with transaction(write=True) as s:
        require(s,City,body.city_id)
        c=Case(id=str(uuid.uuid4()),**body.model_dump(),status='ACTIVE',created_at=now()); s.add(c); s.flush()
        append(s,c.id,'CASE_CREATED','Synthetic exercise case opened',record(c)); return record(c)
@app.post('/api/cases',status_code=201)
async def case_create(body:CaseInput):
    c=await run_in_threadpool(create_case,body); await broadcast(c['id']); return c
@app.get('/api/cases/{key}')
def case_detail(key:str):
    with transaction() as s:
        c=require(s,Case,key); return {**record(c),'sightings':all_for(s,SightingHypothesis,SightingHypothesis.case_id,key),'familiar_places':all_for(s,FamiliarPlace,FamiliarPlace.case_id,key)}
def add_sighting(key,body):
    with transaction(write=True) as s:
        require(s,Case,key)
        p=body.model_dump(); p['timestamp_est']=body.timestamp_est.astimezone(timezone.utc).isoformat() if body.timestamp_est else None
        p['frame_sha256']=hashlib.sha256((FRAME_DIR/body.frame_path).read_bytes()).hexdigest()
        sight=SightingHypothesis(id=str(uuid.uuid4()),case_id=key,**p); s.add(sight); s.flush()
        types={'CONFIRMED':'INITIAL_FRAME' if not s.scalar(select(EvidenceEvent).where(EvidenceEvent.case_id==key,EvidenceEvent.event_type.in_(['INITIAL_FRAME','CONFIRMED_SIGHTING','SIGHTING_CONFIRMED'])).limit(1)) else 'SIGHTING_CONFIRMED','CANDIDATE':'UNVERIFIED_LEAD','REJECTED':'REJECTED_LEAD'}
        append(s,key,types[sight.status],f'Operator-recorded synthetic {sight.status.lower()} sighting',record(sight)); return record(sight)
@app.post('/api/cases/{key}/sightings',status_code=201)
async def sighting_create(key:str,body:SightingInput):
    r=await run_in_threadpool(add_sighting,key,body)
    if r['status']=='CONFIRMED':
        with transaction() as s:
            run=s.get(SearchRun,key); inputs=dict(run.inputs) if run else None
        if inputs:
            from backend.core.operations_api import compute_search
            inputs['sighting_id']=r['id']
            try: await run_in_threadpool(compute_search,key,inputs)
            except HTTPException as exc: r['recalculation_warning']=exc.detail
    await broadcast(key); return r
def add_familiar(key,body):
    with transaction(write=True) as s:
        require(s,Case,key); p=FamiliarPlace(id=str(uuid.uuid4()),case_id=key,**body.model_dump()); s.add(p); s.flush(); append(s,key,'FAMILIAR_PLACE_ADDED','Operator recorded a fictional familiar place',record(p)); return record(p)
@app.post('/api/cases/{key}/familiar-places',status_code=201)
async def familiar_create(key:str,body:FamiliarInput):
    r=await run_in_threadpool(add_familiar,key,body); await broadcast(key); return r
@app.get('/api/cases/{key}/evidence')
def evidence(key:str):
    with transaction() as s: require(s,Case,key); return [record(e) for e in events_for(s,key)]
def add_evidence(key,body):
    with transaction(write=True) as s:
        c=require(s,Case,key); cam=require(s,CameraNode,body.camera_id)
        if cam.city_id!=c.city_id: raise HTTPException(422,'Camera belongs to a different city')
        return record(append(s,key,'CLOCK_SKEW_ADJUSTED' if body.event_type=='CLOCK_SKEW_ADJUSTMENT' else body.event_type,body.summary,{'camera_id':cam.id,'note':body.note,'synthetic':True,'operator_assertion':True}))
@app.post('/api/cases/{key}/evidence',status_code=201)
async def evidence_create(key:str,body:EvidenceInput):
    r=await run_in_threadpool(add_evidence,key,body); await broadcast(key); return r
@app.get('/api/cases/{key}/evidence/verify')
def verify_chain(key:str):
    with transaction() as s:
        require(s,Case,key); ev=events_for(s,key); result=verify(ev); files=[]
        for e in ev:
            p=e.metadata_json; name=p.get('frame_path'); expected=p.get('frame_sha256')
            if name and expected:
                allowed={'daylight.png','dusk_dawn.png','night_rgb.png','night_ir.png'}
                path=FRAME_DIR/name if name in allowed else None
                files.append({'seq_num':e.seq_num,'valid':bool(path and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==expected)})
        result['frame_checks']=files; result['valid']=result['valid'] and all(f['valid'] for f in files); return result

from backend.core.stage2_api import router as stage2_router
app.include_router(stage2_router)

from backend.core.operations_api import router as operations_router
app.include_router(operations_router)

from backend.demo_data.scenario_runner import router as scenario_router
from backend.core.stage5_api import router as stage5_router
app.include_router(scenario_router)
app.include_router(stage5_router)
