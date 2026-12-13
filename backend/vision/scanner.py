"""Bounded parallel scan of locally generated illustrations only; no stream connectors."""
import asyncio, threading
from datetime import datetime,timedelta
import cv2
from backend.core.config import FRAME_DIR
from backend.vision.synthetic import seed_frames
from backend.vision.reid import profile,compute_match_score,yolo
from backend.vision.forensics import illumination
import os

MODEL_LOCK=threading.RLock()
# The fixture generator draws these five figures; fallback uses known illustration ROIs, not detection on real footage.
FIXTURE_BOXES=[(.49,.54,.57,.81),(.12,.38,.19,.66),(.30,.43,.39,.75),(.71,.40,.79,.71),(.83,.32,.90,.59)]

def xyxy(b): return (b['x'],b['y'],b['x']+b['w'],b['y']+b['h'])
def bbox(b): return dict(x=b[0],y=b[1],w=b[2]-b[0],h=b[3]-b[1])
def load_fixture(name):
    f=next((f for f in seed_frames() if f['frame_path']==name),None)
    if not f: raise ValueError('Only original synthetic frames are permitted.')
    image=cv2.imread(str(FRAME_DIR/name))
    if image is None: raise ValueError('Fixture unreadable.')
    return f,image

def make_anchor(sight):
    if not sight.get('bbox_json'): raise ValueError('Anchor requires an operator bounding box.')
    _,im=load_fixture(sight['frame_path'])
    with MODEL_LOCK: return profile(im,xyxy(sight['bbox_json']),illumination(im)['regime'])

def compare_frame(anchor,name):
    f,im=load_fixture(name); lighting=illumination(im)['regime']; boxes=FIXTURE_BOXES; detector='Known synthetic fixture ROIs'
    if os.getenv('LAST_SEEN_YOLO_WEIGHTS'):
        try:
            with MODEL_LOCK:
                res=yolo().predict(im,classes=[0],imgsz=320,device='cpu',verbose=False)[0]
            raw=res.boxes.xyxyn.cpu().numpy().tolist(); valid=[tuple(max(0.,min(1.,x)) for x in b) for b in raw]; valid=[b for b in valid if (b[2]-b[0])*im.shape[1]>=12 and (b[3]-b[1])*im.shape[0]>=12]
            if valid: boxes=valid[:12]; detector='YOLOv8 person boxes (synthetic)'
        except Exception: detector+='; YOLO unavailable'
    results=[]
    for b in boxes:
        with MODEL_LOCK:
            candidate=profile(im,b,lighting); m=compute_match_score(anchor,candidate,lighting)
        results.append({'bbox':bbox(b),'match':m,'detector':detector})
    return sorted(results,key=lambda x:-x['match']['score'])

def time_window(sight,elapsed,drift):
    if not sight.get('timestamp_est'): return None
    t=datetime.fromisoformat(sight['timestamp_est']); u=sight['time_uncertainty_min']+drift
    return {'start':(t-timedelta(minutes=u)).isoformat(),'end':(t+timedelta(minutes=elapsed+u)).isoformat(),'clock_drift_min':drift,'anchor_uncertainty_min':sight['time_uncertainty_min']}

def mock_archive(camera,origin,elapsed):
    """Scenario-relative archive with explicit synthetic DVR offsets and a time filter.
    Each camera has one in-window illustration and a deliberately stale entry.
    Unknown absolute time keeps both the capture time and requested window null.
    """
    win=time_window(origin,elapsed,camera['clock_drift_uncertainty_min'])
    if win is None: return [{'frame_path':camera['mock_feed_path'],'timestamp_est':None,'dvr_timestamp':None,'window':None}]
    t=datetime.fromisoformat(origin['timestamp_est']); drift=camera['clock_drift_uncertainty_min']; nominal=t+timedelta(minutes=elapsed/2); skew=drift/2 if int(camera['id'][-2:])%2 else -drift/2
    dvr=nominal+timedelta(minutes=skew); stale=datetime.fromisoformat(win['start'])-timedelta(minutes=30)
    archive=[{'frame_path':camera['mock_feed_path'],'timestamp_est':nominal.isoformat(),'dvr_timestamp':dvr.isoformat(),'window':win},{'frame_path':camera['mock_feed_path'],'timestamp_est':stale.isoformat(),'dvr_timestamp':stale.isoformat(),'window':win}]
    return [r for r in archive if datetime.fromisoformat(win['start'])<=datetime.fromisoformat(r['dvr_timestamp'])<=datetime.fromisoformat(win['end'])]

async def scan_ranked(anchor,cameras,priorities,origin,elapsed,limit=6):
    # Four fixtures are reused intentionally. Score each distinct frame once, then fan out to camera observations.
    selected=[(c,p) for p in priorities for c in cameras if c['id']==p['id'] and c['tier']=='TIER_1_PUBLIC'][:limit]
    sem=asyncio.Semaphore(3)
    async def scan_frame(name):
        async with sem: return await asyncio.to_thread(compare_frame,anchor,name)
    names=sorted({c['mock_feed_path'] for c,p in selected}); results=await asyncio.gather(*(scan_frame(n) for n in names),return_exceptions=True); by_name=dict(zip(names,results)); out=[]; errors=[]
    for c,p in selected:
        archive=mock_archive(c,origin,elapsed); matches=by_name[c['mock_feed_path']]
        if isinstance(matches,Exception): errors.append({'camera_id':c['id'],'error':type(matches).__name__}); continue
        for entry in archive:
            if not matches or matches[0]['match']['score']<.25: continue
            out.append({'camera':c,'priority':p,**entry,'time_uncertainty_min':origin['time_uncertainty_min']+c['clock_drift_uncertainty_min'],'candidate':matches[0],'people_scored':len(matches)})
    return out,errors
