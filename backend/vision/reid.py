"""Synthetic appearance comparison; never an identity determination."""
import os, math, threading
from functools import lru_cache
from pathlib import Path
import cv2
import numpy as np
from backend.vision.forensics import illumination

_GRABCUT_LOCK=threading.Lock()
ATTRIBUTES={'backpack':('wearing a backpack','without a backpack'),'hat':('wearing a hat or cap','without a hat'),'stripes':('wearing striped clothing','wearing plain clothing'),'jacket':('wearing a jacket','without a jacket'),'shorts':('wearing shorts','wearing long pants'),'sneakers':('wearing sneakers','wearing other shoes'),'carrying':('carrying an object in the hand','empty hands')}
@lru_cache(maxsize=1)
def yolo():
    from ultralytics import YOLO
    path=Path(os.environ['LAST_SEEN_YOLO_WEIGHTS']); assert path.is_file(); return YOLO(str(path))
@lru_cache(maxsize=1)
def clip_model():
    import open_clip, torch
    path=Path(os.environ['LAST_SEEN_CLIP_WEIGHTS']); assert path.is_file()
    model,_,preprocess=open_clip.create_model_and_transforms('ViT-B-16',pretrained=str(path),device='cpu'); model.eval()
    tokenizer=open_clip.get_tokenizer('ViT-B-16'); prompts=['a fictional illustrated figure '+s for pair in ATTRIBUTES.values() for s in pair]
    with torch.inference_mode(): text=model.encode_text(tokenizer(prompts)); text=text/text.norm(dim=-1,keepdim=True)
    return model,preprocess,text

def isolate(image,box):
    h,w=image.shape[:2]; x1,y1,x2,y2=box
    x1,y1,x2,y2=map(int,(x1*w,y1*h,x2*w,y2*h)); crop=image[y1:y2,x1:x2].copy()
    if min(crop.shape[:2])<12: raise ValueError('Box must be at least 12 pixels on each side.')
    if max(crop.shape[:2])>512:
        f=512/max(crop.shape[:2]); crop=cv2.resize(crop,None,fx=f,fy=f)
    ch,cw=crop.shape[:2]; method='GrabCut'; notes=[]; mask=np.full((ch,cw),cv2.GC_PR_BGD,np.uint8)
    mask[2:-2,2:-2]=cv2.GC_PR_FGD; mask[[0,-1],:]=cv2.GC_BGD; mask[:,[0,-1]]=cv2.GC_BGD
    mask[ch//4:3*ch//4,cw//3:2*cw//3]=cv2.GC_FGD
    if os.getenv('LAST_SEEN_YOLO_WEIGHTS'):
        try:
            res=yolo().predict(crop,classes=[0],imgsz=320,device='cpu',verbose=False)[0]; boxes=res.boxes.xyxy.cpu().numpy()
            if len(boxes):
                a,b,c,d=map(int,max(boxes,key=lambda r:(r[2]-r[0])*(r[3]-r[1]))); mask[max(2,b):min(ch-2,d),max(2,a):min(cw-2,c)]=cv2.GC_PR_FGD; method='YOLO box + GrabCut'
            else: notes.append('YOLO found no person in the illustration; using operator ROI.')
        except Exception as e: notes.append('YOLO unavailable; GrabCut used: '+type(e).__name__)
    try:
        with _GRABCUT_LOCK:
            cv2.setRNGSeed(42)
            cv2.grabCut(crop,mask,None,np.zeros((1,65),np.float64),np.zeros((1,65),np.float64),3,cv2.GC_INIT_WITH_MASK)
        fg=np.isin(mask,[cv2.GC_FGD,cv2.GC_PR_FGD]).astype(np.uint8)*255
        if not .08<np.mean(fg>0)<.95: raise ValueError('Unusable segmentation')
    except (cv2.error,ValueError): fg=np.full((ch,cw),255,np.uint8); method='Operator crop'; notes.append('Segmentation failed quality check; background may influence score.')
    return crop,fg,method,notes

def norm(x):
    x=np.asarray(x,dtype=np.float32).ravel(); return x/max(float(np.linalg.norm(x)),1e-8)

def profile(image,box,lighting=None):
    lighting=lighting or illumination(image)['regime']; crop,mask,method,notes=isolate(image,box)
    lab=cv2.cvtColor(crop,cv2.COLOR_BGR2LAB); lab[:,:,0]=cv2.createCLAHE(2,(4,4)).apply(lab[:,:,0]); enhanced=cv2.cvtColor(lab,cv2.COLOR_LAB2BGR)
    hsv=cv2.cvtColor(crop,cv2.COLOR_BGR2HSV); colors=[]
    for start,end in [(0,.5),(.5,1)]:
        a,b=int(start*len(mask)),int(end*len(mask)); m=mask[a:b]; rgb=hsv[a:b]; l=lab[a:b]; colors.extend(norm(cv2.calcHist([rgb],[0,1],m,[12,8],[0,180,0,256]))); colors.extend(norm(cv2.calcHist([l],[1,2],m,[8,8],[0,256,0,256])))
    gray=cv2.cvtColor(enhanced,cv2.COLOR_BGR2GRAY); gray[mask==0]=0; gray=cv2.resize(gray,(64,128)); sil=cv2.resize(mask,(16,32),interpolation=cv2.INTER_AREA).astype('float32')/255
    hog=cv2.HOGDescriptor((64,128),(16,16),(8,8),(8,8),9).compute(gray); structure=norm(np.concatenate([norm(hog),norm(sil)]))
    attrs=None; engine='HOG + silhouette'
    if os.getenv('LAST_SEEN_CLIP_WEIGHTS'):
        try:
            import torch
            from PIL import Image
            model,prep,text=clip_model(); rgb=cv2.cvtColor(enhanced,cv2.COLOR_BGR2RGB); rgb[mask==0]=127; mono=cv2.cvtColor(cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY),cv2.COLOR_GRAY2RGB)
            with torch.inference_mode(): f=model.encode_image(prep(Image.fromarray(mono)).unsqueeze(0)); f=f/f.norm(dim=-1,keepdim=True); probs=(100*f@text.T).reshape(-1,2).softmax(dim=1)[:,0].tolist()
            attrs=dict(zip(ATTRIBUTES,probs)); engine+=' + OpenCLIP'
        except Exception as e: notes.append('OpenCLIP unavailable: '+type(e).__name__)
    else: notes.append('No local OpenCLIP checkpoint configured; attribute stream omitted, not fabricated.')
    return {'lighting':lighting,'color':norm(colors),'structure':structure,'attributes':attrs,'segmentation':method,'engine':engine,'notes':notes}

def cosine(a,b): return float(np.clip(np.dot(a,b),0,1))
def compute_match_score(anchor_profile,candidate_crop,candidate_lighting):
    # candidate_crop is a precomputed profile or an image already cropped by operator.
    b=candidate_crop if isinstance(candidate_crop,dict) else profile(candidate_crop,[0,0,1,1],candidate_lighting); a=anchor_profile
    restricted={'NIGHT_IR','DUSK_DAWN','UNKNOWN'}; cw=0.0 if a['lighting'] in restricted or candidate_lighting in restricted else .35
    if 'NIGHT_RGB' in (a['lighting'],candidate_lighting): cw=min(cw,.15)
    attrs=None
    if a['attributes'] is not None and b['attributes'] is not None: attrs=1-float(np.mean([abs(a['attributes'][k]-b['attributes'][k]) for k in ATTRIBUTES]))
    aw=(1-cw)*.30 if attrs is not None else 0.; sw=1-cw-aw; components={'color':cosine(a['color'],b['color']),'structure':cosine(a['structure'],b['structure']),'attributes':attrs}; weights={'color':cw,'structure':sw,'attributes':aw}
    score=sum(weights[k]*(components[k] or 0) for k in weights)
    return {'score':round(score,4),'components':components,'weights':weights,'anchor_lighting':a['lighting'],'candidate_lighting':candidate_lighting,'anchor_attributes':a['attributes'],'candidate_attributes':b['attributes'],'segmentation':[a['segmentation'],b['segmentation']],'engines':[a['engine'],b['engine']],'warnings':a['notes']+b['notes']+['Uncalibrated appearance similarity, not identity probability; candidate needs human review.','Color disabled for dusk/IR/unknown.' if cw==0 else 'Color contribution limited by lighting.']}
