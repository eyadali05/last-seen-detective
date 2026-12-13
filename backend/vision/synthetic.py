"""Generate fictional, non-photoreal CCTV scenes; no real child imagery."""
import hashlib, random
from PIL import Image, ImageDraw, ImageEnhance, ImageOps, ImageFilter
from backend.core.config import FRAME_DIR
REGIMES = ('DAYLIGHT','DUSK_DAWN','NIGHT_RGB','NIGHT_IR')

def person(d,x,y,scale,shirt,bag=False):
    s=scale
    def box(a,b,c,e): return (int(x+a*s),int(y+b*s),int(x+c*s),int(y+e*s))
    d.ellipse(box(-12,-7,12,4),fill=(43,48,50))
    d.line([box(-3,-30,-3,-30)[:2],box(-7,-3,-7,-3)[:2]],fill=(39,49,65),width=max(2,int(7*s)))
    d.line([box(3,-30,3,-30)[:2],box(8,-3,8,-3)[:2]],fill=(39,49,65),width=max(2,int(7*s)))
    d.rounded_rectangle(box(-13,-64,13,-27),radius=5,fill=shirt)
    d.line([box(-11,-58,-11,-58)[:2],box(-18,-36,-18,-36)[:2]], fill=(168,128,96),width=max(2,int(6*s)))
    d.line([box(11,-58,11,-58)[:2],box(17,-37,17,-37)[:2]], fill=(168,128,96),width=max(2,int(6*s)))
    d.ellipse(box(-10,-84,10,-64),fill=(183,143,108)); d.pieslice(box(-11,-86,11,-66),180,360,fill=(43,34,32))
    if bag:
        d.rounded_rectangle(box(-15,-60,1,-34),radius=4,fill=(232,167,45),outline=(62,57,46),width=2)
        d.line([box(0,-57,0,-57)[:2],box(9,-46,9,-46)[:2]],fill=(237,198,94),width=3)
    d.rectangle(box(-12,-4,-3,1),fill=(231,231,225)); d.rectangle(box(5,-4,14,1),fill=(231,231,225))

def make_frame(path, regime, seed):
    rng=random.Random(seed); w,h=640,360
    im=Image.new('RGB',(w,h),(149,166,170)); d=ImageDraw.Draw(im)
    d.rectangle((0,0,w,165),fill=(108,126,141))
    for i in range(6):
        x=i*112; top=rng.randint(8,55)
        d.rectangle((x,top,x+104,188),fill=(rng.randint(105,155),rng.randint(105,150),rng.randint(100,145)))
        for j in range(2): d.rectangle((x+13+j*43,top+15,x+42+j*43,top+48),fill=(54,76,84))
        d.rectangle((x+8,123,x+96,180),fill=(66,83,91))
        d.rectangle((x+8,101,x+96,122),fill=(35,50,62)); d.text((x+15,107),['DEMO MART','TRANSIT','CAFE','PARK','PLAZA','SHOP'][i],fill='white')
    d.polygon([(0,180),(640,170),(640,360),(0,360)],fill=(116,121,125))
    d.polygon([(0,190),(640,179),(640,215),(0,250)],fill=(181,180,167))
    for x in range(0,640,95): d.line((x,257,x+40,252),fill=(224,218,188),width=4)
    for x,y in [(100,235),(220,264),(480,252),(555,210)]: person(d,x,y,rng.uniform(.8,1.15),(rng.randint(55,175),rng.randint(65,155),rng.randint(80,190)))
    person(d,338,287,1.05,(48,132,192),True)
    if regime=='DUSK_DAWN': im=Image.blend(ImageEnhance.Brightness(im).enhance(.66),Image.new('RGB',im.size,(119,62,38)),.19)
    elif regime=='NIGHT_RGB': im=ImageEnhance.Brightness(im).enhance(.31)
    elif regime=='NIGHT_IR': im=ImageOps.grayscale(im).convert('RGB'); im=ImageEnhance.Contrast(im).enhance(1.5); im=ImageEnhance.Brightness(im).enhance(.74)
    im=im.filter(ImageFilter.GaussianBlur(.4)); d=ImageDraw.Draw(im)
    d.rectangle((0,0,w,22),fill=(13,17,22)); d.text((9,6),f'SYNTHETIC CCTV | {regime} | CLOCK UNKNOWN',fill=(230,230,230))
    d.rectangle((0,h-20,w,h),fill=(13,17,22)); d.text((9,h-14),'FICTIONAL TEST FRAME - NOT A REAL SIGHTING',fill=(230,230,230))
    im.save(path,format='PNG')

def seed_frames():
    items=[]
    for i,regime in enumerate(REGIMES):
        name=regime.lower()+'.png'; path=FRAME_DIR/name
        if not path.exists(): make_frame(path,regime,101+i)
        items.append({'id':regime.lower(),'lighting_regime':regime,'frame_path':name,'url':'/api/frames/'+name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bbox':{'x':.49,'y':.54,'w':.08,'h':.27},'synthetic':True})
    return items
