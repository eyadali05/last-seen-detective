"""Stage 3/4 synthetic-only operations, persisted and audited."""
from datetime import datetime,timedelta,timezone
import hashlib,uuid,asyncio
from fastapi import APIRouter,HTTPException,UploadFile,File
from fastapi.responses import Response
from pydantic import BaseModel,Field,model_validator
from typing import Literal
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from backend.db.models import Case,City,CameraNode,POI,FamiliarPlace,SightingHypothesis,EvidenceEvent,SearchRun,OutreachRequest,OutreachWindow
from backend.db.session import transaction,record
from backend.db.evidence import append,verify,now
from backend.core.live import broadcast
from backend.geo.sar_engine import search
from backend.vision.scanner import make_anchor,compare_frame,scan_ranked,time_window
from backend.vision.synthetic import seed_frames
from backend.agents.outreach_agent import draft_batch,approve,public_record
from backend.agents.preservation_pdf import preservation
router=APIRouter(prefix='/api',tags=['Stages 3-4 exercise operations'])

def require(s,model,key):
    row=s.get(model,key)
    if row is None: raise HTTPException(404,'Resource not found')
    return row

def rows(s,model,col,key): return [record(x) for x in s.scalars(select(model).where(col==key)).all()]
def case_camera(s,key,camera_id,tier=None):
    c=require(s,Case,key); cam=require(s,CameraNode,camera_id)
    if cam.city_id!=c.city_id or (tier and cam.tier!=tier): raise HTTPException(422,'Camera not eligible for this case or access tier.')
    return cam

def search_context(s,key,origin_id=None):
    c=require(s,Case,key); history=[r for r in rows(s,SightingHypothesis,SightingHypothesis.case_id,key) if r['status']=='CONFIRMED']; eligible=[r for r in history if not origin_id or r['id']==origin_id]
    if len(eligible)!=1: raise HTTPException(422,'Select one confirmed synthetic sighting explicitly.')
    origin=eligible[0]; cams=rows(s,CameraNode,CameraNode.city_id,c.city_id); pois=rows(s,POI,POI.city_id,c.city_id); familiar=rows(s,FamiliarPlace,FamiliarPlace.case_id,key); city=record(require(s,City,c.city_id)); cleared=[e.metadata_json for e in s.scalars(select(EvidenceEvent).where(EvidenceEvent.case_id==key,EvidenceEvent.event_type=='NEGATIVE_EVIDENCE')).all() if all(k in e.metadata_json for k in ('start','end','coverage','lat','lng'))]
    return record(c),city,history,origin,cams,pois,familiar,cleared

def compute_search(key,inputs):
    with transaction() as s: c,city,history,origin,cams,pois,familiar,cleared=search_context(s,key,inputs.get('sighting_id'))
    try: result=search(city,cams,pois,familiar,origin,c['child_age_bracket'],inputs['elapsed_min'],inputs['online'],inputs['rain_override'],inputs['night_override'],history,cleared)
    except ValueError as e: raise HTTPException(422,str(e)) from e
    result.update(sighting_id=origin['id'],synthetic=True)
    with transaction(write=True) as s:
        # Confirm origin remains eligible before storing.
        if require(s,SightingHypothesis,origin['id']).status!='CONFIRMED': raise HTTPException(409,'Origin changed.')
        old=s.get(SearchRun,key); inputs={**inputs,'sighting_id':origin['id']}; stamp=now(); result['run_id']=str(uuid.uuid4())
        if old: old.inputs=inputs; old.result=result; old.created_at=stamp
        else: s.add(SearchRun(case_id=key,inputs=inputs,result=result,created_at=stamp))
        append(s,key,'ISOCHRONE_COMPUTED','Conditional fictional network search recalculated',{'run_id':result['run_id'],'origin_id':origin['id'],'elapsed_min':inputs['elapsed_min'],'motion':result['motion'],'pruning':result['pruning'],'graph_source':result['graph_source']})
        count,engine=(0,'Scripted exercise: outreach held until rain phase') if c['title']=='Live exercise / The missing backpack' and not inputs['rain_override'] else draft_batch(s,key,cams,result['priorities'],origin,inputs['elapsed_min']); result={**result,'outreach_drafted':count,'outreach_engine':engine}; s.flush()
        s.get(SearchRun,key).result=result
    return result

@router.get('/cases/{key}/search/active')
def active(key:str):
    with transaction() as s:
        require(s,Case,key); run=s.get(SearchRun,key); return run.result if run else None

def current(s,key):
    run=s.get(SearchRun,key)
    if not run: raise HTTPException(422,'Generate probability regions first.')
    return run

def initial_anchor(s,key,origin):
    # Earliest *recorded* confirmed frame with a box, not earliest inferred capture time.
    entries=s.scalars(select(EvidenceEvent).where(EvidenceEvent.case_id==key).order_by(EvidenceEvent.seq_num)).all()
    for e in entries:
        if e.event_type in ('INITIAL_FRAME','CONFIRMED_SIGHTING','SIGHTING_CONFIRMED'):
            row=s.get(SightingHypothesis,e.metadata_json.get('id')) if e.metadata_json.get('id') else None
            if row and row.case_id==key and row.status=='CONFIRMED' and row.bbox_json: return record(row)
    if origin.get('bbox_json'): return origin
    raise HTTPException(422,'Record a confirmed exercise frame with a bounding box first.')

def create_candidate(s,key,cam,anchor,frame,candidate,stamp,uncertainty,window,spatial,source,run_id=None,dvr_timestamp=None):
    f=next(x for x in seed_frames() if x['frame_path']==frame); m=candidate['match']; data={'source':source,'run_id':run_id,'simulated_dvr_timestamp':dvr_timestamp,'camera_id':cam['id'],'anchor_id':anchor['id'],'anchor_frame':anchor['frame_path'],'anchor_bbox':anchor['bbox_json'],'anchor_lighting':m['anchor_lighting'],'match':m,'detector':candidate['detector'],'window':window,'spatial_plausibility':spatial,'synthetic':True}
    row=SightingHypothesis(id=str(uuid.uuid4()),case_id=key,lat=cam['lat'],lng=cam['lng'],timestamp_est=stamp,time_uncertainty_min=uncertainty,spatial_uncertainty_m=100,lighting_regime=m['candidate_lighting'],confidence_score=m['score'],status='CANDIDATE',frame_path=frame,frame_sha256=f['sha256'],bbox_json=candidate['bbox'],attributes_json=data); s.add(row); s.flush(); append(s,key,'CANDIDATE_FOUND','Synthetic appearance lead requires operator review',record(row)); return record(row)

class ScanInput(BaseModel): limit:int=Field(6,ge=1,le=20)
@router.post('/cases/{key}/scan')
async def scan(key:str,body:ScanInput):
    with transaction() as s:
        run=current(s,key); inputs=run.inputs; result=run.result; _,_,_,origin,cams,_,_,_=search_context(s,key,inputs['sighting_id']); anchor=initial_anchor(s,key,origin)
    try: ap=await run_in_threadpool(make_anchor,anchor)
    except ValueError as e: raise HTTPException(422,str(e)) from e
    hits,errors=await scan_ranked(ap,cams,result['priorities'],origin,inputs['elapsed_min'],body.limit)
    expanded=False
    if not hits:
        expanded=True
        wider={**origin,'time_uncertainty_min':min(10080,origin['time_uncertainty_min']+15)}
        hits,retry_errors=await scan_ranked(ap,cams,result['priorities'],wider,inputs['elapsed_min'],min(20,body.limit+4)); errors+=retry_errors
    def persist():
        with transaction(write=True) as s:
            if current(s,key).result['run_id']!=result['run_id']: raise HTTPException(409,'Search changed during scan; retry.')
            old=rows(s,SightingHypothesis,SightingHypothesis.case_id,key); seen={(r['attributes_json'].get('camera_id'),r['attributes_json'].get('anchor_id'),r['attributes_json'].get('source'),r['attributes_json'].get('run_id')) for r in old}; out=[]
            for h in hits:
                if (h['camera']['id'],anchor['id'],'TIER_1_SCAN',result['run_id']) in seen: continue
                out.append(create_candidate(s,key,h['camera'],anchor,h['frame_path'],h['candidate'],h['timestamp_est'],h['time_uncertainty_min'],h['window'],h['priority']['modeled_coverage_mass'],'TIER_1_SCAN',result['run_id'],h['dvr_timestamp']))
            append(s,key,'SCAN_COMPLETED','Bounded parallel synthetic fixture scan completed',{'new_candidates':len(out),'cameras_scanned':len(hits),'errors':errors,'run_id':result['run_id'],'widened_clock_window':expanded})
            return out
    out=await run_in_threadpool(persist); await broadcast(key); return {'candidates':out,'scanned':len(hits),'errors':errors,'synthetic':True,'widened_clock_window':expanded,'next_action':'Review source availability; consider expanding commercial outreach with coordinator approval.' if not hits else None}

class ReviewInput(BaseModel):
    decision:Literal['CONFIRMED','REJECTED']
    timestamp_est:datetime|None=None
    time_uncertainty_min:int|None=Field(None,ge=0,le=10080)
    @model_validator(mode='after')
    def valid_time(self):
        if self.timestamp_est and self.timestamp_est.utcoffset() is None: raise ValueError('Explicit UTC offset required.')
        return self
@router.post('/cases/{key}/sightings/{sid}/review')
async def review(key:str,sid:str,body:ReviewInput):
    with transaction(write=True) as s:
        row=require(s,SightingHypothesis,sid)
        if row.case_id!=key or row.status!='CANDIDATE': raise HTTPException(409,'Only pending candidates of this case may be reviewed.')
        row.status=body.decision
        if body.timestamp_est is not None or body.time_uncertainty_min is not None:
            before={'timestamp_est':row.timestamp_est,'time_uncertainty_min':row.time_uncertainty_min}
            if body.timestamp_est: row.timestamp_est=body.timestamp_est.astimezone(timezone.utc).isoformat()
            if body.time_uncertainty_min is not None: row.time_uncertainty_min=body.time_uncertainty_min
            append(s,key,'CLOCK_SKEW_ADJUSTED','Operator revised synthetic capture-time assumption',{'id':sid,'before':before,'after':{'timestamp_est':row.timestamp_est,'time_uncertainty_min':row.time_uncertainty_min}})
        r=record(row); append(s,key,'SIGHTING_CONFIRMED' if body.decision=='CONFIRMED' else 'SIGHTING_REJECTED','Operator reviewed fictional candidate',r); run=s.get(SearchRun,key); inputs=dict(run.inputs) if run and body.decision=='CONFIRMED' else None
    if inputs:
        inputs['sighting_id']=sid
        try: await run_in_threadpool(compute_search,key,inputs)
        except HTTPException as e: await broadcast(key); return {'sighting':r,'recalculation_warning':e.detail}
    await broadcast(key); return {'sighting':r}

class ClearInput(BaseModel):
    camera_id:str; start:datetime; end:datetime; coverage:float=Field(.8,gt=0,le=1); note:str=Field(min_length=1,max_length=500)
    @model_validator(mode='after')
    def times(self):
        if self.start.utcoffset() is None or self.end.utcoffset() is None or self.end<=self.start: raise ValueError('Supply an ordered, timezone-aware covered interval.')
        return self
@router.post('/cases/{key}/clear-camera')
async def clear(key:str,body:ClearInput):
    with transaction(write=True) as s:
        cam=case_camera(s,key,body.camera_id); run=current(s,key); inputs=dict(run.inputs); append(s,key,'NEGATIVE_EVIDENCE','Operator asserted complete fictional coverage for interval; not proof of absence',{'camera_id':cam.id,'lat':cam.lat,'lng':cam.lng,'start':body.start.isoformat(),'end':body.end.isoformat(),'coverage':body.coverage,'note':body.note})
    result=await run_in_threadpool(compute_search,key,inputs); await broadcast(key); return result

@router.get('/cases/{key}/outreach')
def outreach(key:str):
    with transaction() as s:
        require(s,Case,key); return [{**public_record(r),'window':s.get(OutreachWindow,r.id).window if s.get(OutreachWindow,r.id) else None} for r in s.scalars(select(OutreachRequest).where(OutreachRequest.case_id==key)).all()]
class Approval(BaseModel): message:str|None=Field(None,min_length=1,max_length=2500)
@router.post('/cases/{key}/outreach/{rid}/approve')
async def approval(key:str,rid:str,body:Approval):
    with transaction(write=True) as s:
        r=require(s,OutreachRequest,rid)
        if r.case_id!=key: raise HTTPException(404,'Request not found')
        try: out=approve(s,r,body.message)
        except ValueError as e: raise HTTPException(409,str(e)) from e
    await broadcast(key); return out

def token_request(s,token):
    r=s.scalar(select(OutreachRequest).where(OutreachRequest.upload_token==token))
    if not r: raise HTTPException(404,'Invalid upload link.')
    if datetime.fromisoformat(r.expires_at)<=datetime.now(timezone.utc): raise HTTPException(410,'Upload link expired.')
    if r.status!='SENT': raise HTTPException(409,'Link not approved or already used.')
    return r
@router.get('/venue-upload/{token}')
def portal(token:str):
    with transaction() as s:
        r=token_request(s,token); cam=require(s,CameraNode,r.camera_id); w=require(s,OutreachWindow,r.id); return {'venue':cam.name,'window':w.window,'expires_at':r.expires_at,'fixtures':seed_frames(),'synthetic':True}
@router.post('/venue-upload/{token}')
async def submit(token:str,file:UploadFile=File(...)):
    data=await file.read(8*1024*1024+1); await file.close()
    if len(data)>8*1024*1024: raise HTTPException(413,'Maximum 8 MiB.')
    digest=hashlib.sha256(data).hexdigest(); fixture=next((f for f in seed_frames() if f['sha256']==digest),None)
    if not fixture: raise HTTPException(422,'Only original provided synthetic PNG fixtures are accepted.')
    with transaction() as s:
        r=token_request(s,token); w=require(s,OutreachWindow,r.id); origin=record(require(s,SightingHypothesis,w.anchor_id)); anchor=initial_anchor(s,r.case_id,origin); key=r.case_id; cam=record(case_camera(s,key,r.camera_id,'TIER_2_COMMERCIAL')); win=w.window
    try: ap=await run_in_threadpool(make_anchor,anchor); matches=await run_in_threadpool(compare_frame,ap,fixture['frame_path'])
    except ValueError as e: raise HTTPException(422,str(e)) from e
    with transaction(write=True) as s:
        r=token_request(s,token); r.status='UPLOADED'; # Original bytes already exist as content-verified fixture; no arbitrary file is persisted.
        append(s,key,'VENUE_FOOTAGE_RECEIVED','Approved fictional venue supplied an original fixture',{'request_id':r.id,'camera_id':cam['id'],'frame_path':fixture['frame_path'],'frame_sha256':digest,'window':win})
        demo=s.scalar(select(EvidenceEvent).where(EvidenceEvent.case_id==key,EvidenceEvent.event_type=='DEMO_STEP').order_by(EvidenceEvent.seq_num.desc()).limit(1))
        scripted=bool(demo and demo.metadata_json.get('step')==3 and demo.metadata_json.get('request_id')==r.id and fixture['frame_path']=='night_ir.png')
        sight=create_candidate(s,key,cam,anchor,fixture['frame_path'],matches[0],demo.metadata_json['clock'] if scripted else None,3 if scripted else origin['time_uncertainty_min']+cam['clock_drift_uncertainty_min'],win,None,'VENUE_UPLOAD')
        append(s,key,'FIXTURE_COMPARISONS','All fictional ROI scores; lower-ranked alternatives are not verified negatives',{'camera_id':cam['id'],'candidate_id':sight['id'],'comparisons':[{'bbox':m['bbox'],'score':m['match']['score'],'weights':m['match']['weights']} for m in matches]})
    await broadcast(key); return {'received':True,'sighting_id':sight['id'],'synthetic':True}

@router.get('/cases/{key}/cameras/{camera_id}/preservation-pdf')
def pdf(key:str,camera_id:str):
    with transaction(write=True) as s:
        cam=record(case_camera(s,key,camera_id,'TIER_3_PRIVATE')); c=record(require(s,Case,key)); run=current(s,key); origin=record(require(s,SightingHypothesis,run.inputs['sighting_id'])); win=time_window(origin,run.inputs['elapsed_min'],cam['clock_drift_uncertainty_min'])
        if not win: raise HTTPException(422,'Known exercise timestamp required for a bounded preservation request.')
        events=s.scalars(select(EvidenceEvent).where(EvidenceEvent.case_id==key).order_by(EvidenceEvent.seq_num)).all(); check=verify(events)
        if not check['valid']: raise HTTPException(409,'Evidence chain integrity check failed.')
        data=preservation(c,cam,win,check['head_hash']); append(s,key,'PRESERVATION_PDF_GENERATED','Watermarked exercise draft generated; no request transmitted',{'camera_id':camera_id,'window':win,'snapshot_head_hash':check['head_hash'],'pdf_sha256':hashlib.sha256(data).hexdigest()})
    return Response(data,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="LAST-SEEN-exercise-preservation.pdf"'})
