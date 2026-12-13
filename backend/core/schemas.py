from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from backend.demo_data.seed_city import DEFAULT_CITY
from backend.core.config import DEFAULT_LAT, DEFAULT_LNG

class CityInput(BaseModel):
    lat: float=Field(DEFAULT_LAT,ge=-75,le=75)
    lng: float=Field(DEFAULT_LNG,ge=-179.9,le=179.9)
    label: str=Field('Synthetic urban zone',min_length=1,max_length=100)
class CaseInput(BaseModel):
    title: str=Field(min_length=1,max_length=120)
    child_age_bracket: Literal['1-3','4-6','7-9','10-12','13-15','0-3','7-12','13-17','UNKNOWN']='UNKNOWN'
    city_id: str=DEFAULT_CITY
class BBox(BaseModel):
    x: float=Field(ge=0,le=1)
    y: float=Field(ge=0,le=1)
    w: float=Field(gt=0,le=1)
    h: float=Field(gt=0,le=1)
    @model_validator(mode='after')
    def bounds(self):
        if self.x+self.w>1 or self.y+self.h>1: raise ValueError('Bounding box extends beyond image')
        return self
class SightingInput(BaseModel):
    lat: float=Field(ge=-90,le=90)
    lng: float=Field(ge=-180,le=180)
    timestamp_est: datetime|None=None
    time_uncertainty_min: int=Field(120,ge=0,le=10080)
    spatial_uncertainty_m: int=Field(250,ge=1,le=10000)
    lighting_regime: Literal['DAYLIGHT','DUSK_DAWN','NIGHT_RGB','NIGHT_IR','UNKNOWN']='UNKNOWN'
    confidence_score: float=Field(.5,ge=0,le=1)
    status: Literal['CONFIRMED','CANDIDATE','REJECTED']='CANDIDATE'
    frame_path: Literal['daylight.png','dusk_dawn.png','night_rgb.png','night_ir.png']
    bbox_json: BBox|None=None
    attributes_json: dict[str,str]=Field(default_factory=dict)
    @model_validator(mode='after')
    def timezone_required(self):
        if self.timestamp_est is not None and self.timestamp_est.utcoffset() is None: raise ValueError('Timestamp must include timezone offset')
        return self
class FamiliarInput(BaseModel):
    label: str=Field(min_length=1,max_length=100)
    place_type: Literal['home','school','relative','favorite_shop','other']='other'
    lat: float=Field(ge=-90,le=90)
    lng: float=Field(ge=-180,le=180)
    weight: float=Field(1,gt=0,le=10)
class EvidenceInput(BaseModel):
    event_type: Literal['NEGATIVE_EVIDENCE','CLOCK_SKEW_ADJUSTMENT','UNVERIFIED_LEAD']
    summary: str=Field(min_length=1,max_length=500)
    camera_id: str
    note: str=Field(min_length=1,max_length=1000)
