"""Local image forensics. No inferred capture time from file modification time."""
from datetime import datetime, date, timedelta, timezone
from pathlib import Path
import json, math, shutil, subprocess, os
from functools import lru_cache
import cv2
import numpy as np
from PIL import Image, ExifTags


def metadata(path, drift=25):
    result={'timestamp':None,'gps':None,'confidence':'MISSING','clock_uncertainty_min':drift,'warnings':[],'source':None}
    def coord(values, ref):
        v=sum(float(x)/60**i for i,x in enumerate(values)); return -v if ref in ('S','W') else v
    try:
        with Image.open(path) as image:
            ex=image.getexif(); sub=ex.get_ifd(34665) if 34665 in ex else {}
            raw=sub.get(36867) or ex.get(36867) or ex.get(306)
            if raw:
                try:
                    dt=datetime.strptime(str(raw),'%Y:%m:%d %H:%M:%S'); zone=sub.get(36881) or ex.get(36881)
                    result.update(timestamp=dt.isoformat()+(str(zone) if zone else ''),source='EXIF',confidence='UNVERIFIED_METADATA')
                    if not zone: result['warnings'].append('EXIF has no UTC offset; do not assume timezone.')
                except ValueError: result['warnings'].append('Malformed EXIF time.')
            gps=ex.get_ifd(34853) if 34853 in ex else {}
            if all(k in gps for k in (1,2,3,4)):
                result['gps']={'lat':coord(gps[2],gps[1]),'lng':coord(gps[4],gps[3])}; result['confidence']='UNVERIFIED_METADATA'; result['source']='EXIF'
    except (OSError,ValueError,TypeError):
        if shutil.which('ffprobe'):
            try:
                p=subprocess.run(['ffprobe','-v','error','-show_entries','format_tags:stream_tags','-of','json',str(path)],capture_output=True,text=True,timeout=8,check=True)
                d=json.loads(p.stdout); tags={k.lower():v for item in [d.get('format',{}),*d.get('streams',[])] for k,v in item.get('tags',{}).items()}
                result.update(timestamp=tags.get('creation_time'),source='CONTAINER_TAGS',confidence='UNVERIFIED_METADATA' if tags else 'MISSING')
                import re
                loc=tags.get('location') or tags.get('com.apple.quicktime.location.iso6709') or ''
                m=re.match(r'^([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)',loc)
                if m: result['gps']={'lat':float(m[1]),'lng':float(m[2])}
            except (OSError,subprocess.SubprocessError,ValueError): result['warnings'].append('Container metadata unreadable.')
        else: result['warnings'].append('ffprobe unavailable.')
    if not result['timestamp']: result['warnings'].append('No capture timestamp; leave unknown.')
    if not result['gps']: result['warnings'].append('No GPS; use scene clues or manual pin.')
    result['warnings'].append(f'DVR clock drift assumption ±{drift} minutes; metadata is not independently verified.')
    return result


def illumination(bgr):
    # Ignore border overlays; do not infer IR sensor modality from monochrome alone.
    h,w=bgr.shape[:2]; image=bgr[int(h*.08):max(int(h*.92),1),int(w*.03):max(int(w*.97),1)]
    if not image.size: image=bgr
    lab=cv2.cvtColor(image,cv2.COLOR_BGR2LAB).astype('float32'); gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    chroma=float(np.mean(np.var(lab[:,:,1:],axis=(0,1)))); mean=float(gray.mean()); p10,p90=np.percentile(gray,[10,90]); saturation=float(cv2.cvtColor(image,cv2.COLOR_BGR2HSV)[:,:,1].mean())
    regime='NIGHT_IR' if chroma<3 and saturation<8 else 'NIGHT_RGB' if mean<58 else 'DUSK_DAWN' if mean<105 else 'DAYLIGHT'
    return {'regime':regime,'mean_luminance':round(mean,2),'chromaticity_variance':round(chroma,3),'saturation_mean':round(saturation,2),'luminance_p10':float(p10),'luminance_p90':float(p90),'histogram':np.histogram(gray,bins=16,range=(0,256))[0].tolist(),'confidence':'HEURISTIC','warnings':['Exposure and grayscale processing can mimic a different lighting regime. Monochrome is not proof of IR; lighting is not a clock.']}

@lru_cache(maxsize=1)
def reader():
    import easyocr
    return easyocr.Reader(['en'],gpu=False,download_enabled=False)

def scene_clues(bgr):
    try:
        if os.getenv('LAST_SEEN_EASYOCR')=='1':
            rows=reader().readtext(bgr); return {'engine':'EasyOCR','clues':[{'text':s,'confidence':float(c),'box':np.asarray(b).tolist()} for b,s,c in rows if c>=.25]}
    except Exception: pass
    gray=cv2.cvtColor(bgr,cv2.COLOR_BGR2GRAY); gray=cv2.createCLAHE(2,(8,8)).apply(gray)
    if shutil.which('tesseract'):
        try:
            ok,png=cv2.imencode('.png',cv2.resize(gray,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)); p=subprocess.run(['tesseract','stdin','stdout','--psm','11','tsv'],input=png.tobytes(),capture_output=True,timeout=10,check=True)
            import csv,io
            rows=csv.DictReader(io.StringIO(p.stdout.decode(errors='replace')),delimiter='\t'); out=[]
            for r in rows:
                if r.get('text','').strip() and float(r['conf'])>=35: out.append({'text':r['text'],'confidence':float(r['conf'])/100,'box_xywh':[int(r[k])/2 for k in ['left','top','width','height']]})
            return {'engine':'OpenCV + Tesseract','clues':out,'warning':'Text is a clue, not a geolocation.'}
        except Exception: pass
    grad=cv2.morphologyEx(gray,cv2.MORPH_GRADIENT,cv2.getStructuringElement(cv2.MORPH_RECT,(3,3))); _,bw=cv2.threshold(grad,0,255,cv2.THRESH_BINARY+cv2.THRESH_OTSU); bw=cv2.morphologyEx(bw,cv2.MORPH_CLOSE,np.ones((3,13),np.uint8)); contours,_=cv2.findContours(bw,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    boxes=[list(cv2.boundingRect(c)) for c in contours]; return {'engine':'OpenCV region proposals only','clues':[],'regions':[b for b in boxes if b[2]>22 and 5<b[3]<60 and b[2]>1.5*b[3]][:30],'warning':'No OCR model available; text regions require manual reading.'}


def solar_position(lat,lng,t):
    try:
        from astral import Observer
        from astral.sun import elevation,azimuth
        o=Observer(lat,lng); return elevation(o,t),azimuth(o,t),'astral'
    except ImportError:
        # NOAA fractional-year approximation, UTC, no refraction correction.
        gamma=2*math.pi/365*(t.timetuple().tm_yday-1+(t.hour+t.minute/60-12)/24)
        eq=229.18*(.000075+.001868*math.cos(gamma)-.032077*math.sin(gamma)-.014615*math.cos(2*gamma)-.040849*math.sin(2*gamma)); dec=.006918-.399912*math.cos(gamma)+.070257*math.sin(gamma)-.006758*math.cos(2*gamma)+.000907*math.sin(2*gamma)-.002697*math.cos(3*gamma)+.00148*math.sin(3*gamma)
        ha=math.radians((t.hour*60+t.minute+eq+4*lng)/4-180); phi=math.radians(lat); elev=math.degrees(math.asin(max(-1,min(1,math.sin(phi)*math.sin(dec)+math.cos(phi)*math.cos(dec)*math.cos(ha))))); az=(math.degrees(math.atan2(math.sin(ha),math.cos(ha)*math.sin(phi)-math.tan(dec)*math.cos(phi)))+180)%360
        return elev,az,'NOAA approximation'


def solar_estimate(object_line,shadow_line,lat,lng,day,utc_offset_min,scale_ratio=None,shadow_bearing_deg=None):
    # Pixel lengths are not metric lengths unless independently rectified/calibrated.
    if scale_ratio is None: return {'status':'NEEDS_CALIBRATION','windows':[],'warning':'Perspective prevents deriving physical shadow elevation from two image lines. Supply vertical-to-ground meters-per-pixel ratio from calibrated geometry; map bearing is optional.'}
    a,b=map(np.asarray,object_line); c,d=map(np.asarray,shadow_line); h=float(np.linalg.norm(b-a)); s=float(np.linalg.norm(d-c))
    if min(h,s)<2: raise ValueError('Both segments must be at least 2 pixels.')
    target=math.degrees(math.atan(scale_ratio*h/s)); tz=timezone(timedelta(minutes=utc_offset_min)); start=datetime.combine(day,datetime.min.time(),tzinfo=tz); hits=[]; engine=''; transitions=[]; last=None
    for minute in range(0,1440,5):
        t=start+timedelta(minutes=minute); e,a,engine=solar_position(lat,lng,t.astimezone(timezone.utc)); daylight=e>=-.833
        if last is not None and last!=daylight: transitions.append({'time':t.isoformat(),'type':'sunrise' if daylight else 'sunset'})
        last=daylight
        azerr=abs((a-(shadow_bearing_deg+180)+180)%360-180) if shadow_bearing_deg is not None else 0
        if e>0 and abs(e-target)<=8 and azerr<=20: hits.append(minute)
    groups=[]
    for m in hits:
        if not groups or m-groups[-1][-1]>5: groups.append([m])
        else: groups[-1].append(m)
    return {'status':'CONDITIONAL_ESTIMATE' if groups else 'NO_COMPATIBLE_WINDOW','elevation_deg':round(target,2),'engine':engine,'windows':[{'start':(start+timedelta(minutes=g[0])).isoformat(),'end':(start+timedelta(minutes=min(1439,g[-1]+5))).isoformat()} for g in groups],'transitions':transitions,'warning':'Conditional on known date, flat ground, vertical object, direct sunlight and calibrated lengths; ±8° elevation and ±20° azimuth are assumed tolerances, not calibrated confidence.'}
