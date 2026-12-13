from datetime import date
from typing import Literal
import hashlib
import cv2
from fastapi import APIRouter,HTTPException,UploadFile,File
from pydantic import BaseModel,Field,model_validator
from sqlalchemy import select
from backend.core.config import FRAME_DIR
from backend.db.models import Case,City,CameraNode,POI,FamiliarPlace,SightingHypothesis
from backend.db.session import transaction,record
from backend.vision.synthetic import seed_frames
from backend.vision.forensics import metadata,illumination,scene_clues,solar_estimate
from backend.vision.reid import profile,compute_match_score
from backend.geo.sar_engine import search

router=APIRouter(prefix='/api',tags=['Stage 2 synthetic intelligence'])
Fixture=Literal['daylight.png','dusk_dawn.png','night_rgb.png','night_ir.png']
Regime=Literal['DAYLIGHT','DUSK_DAWN','NIGHT_RGB','NIGHT_IR','UNKNOWN']
class FrameInput(BaseModel):
    frame_path:Fixture
class MatchInput(BaseModel):
    anchor:Fixture
    candidate:Fixture
    anchor_bbox:tuple[float,float,float,float]
    candidate_bbox:tuple[float,float,float,float]
    anchor_lighting:Regime|None=None
    candidate_lighting:Regime|None=None
    @model_validator(mode='after')
    def validate_boxes(self):
        for x,y,u,v in (self.anchor_bbox,self.candidate_bbox):
            if not (0<=x<u<=1 and 0<=y<v<=1): raise ValueError('Box must use normalized xyxy coordinates inside the frame.')
        return self
class SolarInput(BaseModel):
    object_line:tuple[tuple[float,float],tuple[float,float]]
    shadow_line:tuple[tuple[float,float],tuple[float,float]]
    lat:float=Field(ge=-75,le=75)
    lng:float=Field(ge=-180,le=180)
    day:date
    utc_offset_min:int=Field(ge=-720,le=840)
    scale_ratio:float|None=Field(None,gt=0,le=100)
    shadow_bearing_deg:float|None=Field(None,ge=0,lt=360)
class SearchInput(BaseModel):
    elapsed_min:int=Field(30,ge=0,le=360)
    online:bool=False
    rain_override:bool|None=None
    night_override:bool|None=None
    sighting_id:str|None=None

def load(name):
    seed_frames(); p=FRAME_DIR/name; im=cv2.imread(str(p));
    if im is None: raise HTTPException(422,'Fixture unreadable')
    return p,im

@router.post('/vision/upload')
async def upload(file:UploadFile=File(...)):
    # Accept only byte-identical local synthetic fixtures; no actual surveillance ingestion.
    data=await file.read(8*1024*1024+1); await file.close()
    if len(data)>8*1024*1024: raise HTTPException(413,'Maximum upload is 8 MiB')
    digest=hashlib.sha256(data).hexdigest(); fixture=next((f for f in seed_frames() if f['sha256']==digest),None)
    if fixture is None: raise HTTPException(422,'Synthetic exercise only: download a provided fixture and upload the original PNG.')
    return fixture
@router.post('/vision/forensics')
def forensics(body:FrameInput):
    path,im=load(body.frame_path); gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY); blur=float(cv2.Laplacian(gray,cv2.CV_64F).var()); quality={'laplacian_variance':round(blur,2),'warnings':(['Low resolution; request original fixture.'] if min(im.shape[:2])<240 else [])+(['Possible blur; similarity may be unreliable.'] if blur<80 else [])}; return {'quality':quality,'metadata':metadata(path),'lighting':illumination(im),'ocr':scene_clues(im),'width':im.shape[1],'height':im.shape[0],'frame_path':body.frame_path,'synthetic':True}
@router.post('/vision/match')
def match(body:MatchInput):
    _,a=load(body.anchor); _,b=load(body.candidate)
    try:
        ap=profile(a,body.anchor_bbox,body.anchor_lighting); bp=profile(b,body.candidate_bbox,body.candidate_lighting); return compute_match_score(ap,bp,bp['lighting'])
    except ValueError as e: raise HTTPException(422,str(e)) from e
@router.post('/vision/solar')
def solar(body:SolarInput):
    try: return solar_estimate(**body.model_dump())
    except ValueError as e: raise HTTPException(422,str(e)) from e
@router.post('/cases/{key}/search')
async def search_case(key:str,body:SearchInput):
    from backend.core.operations_api import compute_search
    from backend.core.live import broadcast
    from starlette.concurrency import run_in_threadpool
    result=await run_in_threadpool(compute_search,key,body.model_dump()); await broadcast(key); return result
