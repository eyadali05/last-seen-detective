"""Read-only horizon previews and synthetic responder briefing export."""
from fastapi import APIRouter,HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from fpdf import FPDF
from backend.db.models import Case,SearchRun,EvidenceEvent
from backend.db.session import transaction
from backend.db.evidence import verify
from backend.core.operations_api import search_context,require,current
from backend.core.stage2_api import SearchInput
from backend.geo.sar_engine import search
from backend.agents.preservation_pdf import safe
router=APIRouter(prefix='/api',tags=['Stage 5 briefing and preview'])
@router.post('/cases/{key}/search/preview')
def preview(key:str,body:SearchInput):
    with transaction() as s:
        run=current(s,key); old=run.inputs; c,city,history,origin,cams,pois,familiar,cleared=search_context(s,key,old['sighting_id'])
    try: return search(city,cams,pois,familiar,origin,c['child_age_bracket'],body.elapsed_min,False,old['rain_override'],old['night_override'],history,cleared)
    except ValueError as e: raise HTTPException(422,str(e)) from e
@router.get('/cases/{key}/briefing-pdf')
def briefing(key:str):
    from backend.main import verify_chain
    with transaction() as s:
        run=current(s,key); c,city,history,origin,cams,pois,familiar,cleared=search_context(s,key,run.inputs['sighting_id']); result=run.result; events=s.scalars(select(EvidenceEvent).where(EvidenceEvent.case_id==key).order_by(EvidenceEvent.seq_num)).all(); check=verify(events); snapshots=[(e.seq_num,e.event_type,e.event_hash) for e in events]
    full=verify_chain(key)
    if not check['valid'] or not full['valid'] or check['head_hash']!=full['head_hash']: raise HTTPException(409,'Evidence changed or failed integrity verification; retry.')
    p=FPDF();p.set_auto_page_break(True,16);p.add_page();p.set_text_color(20,41,52)
    def line(text,size=10,bold=False):
        p.set_font('Helvetica','B' if bold else '',size);p.multi_cell(0,6,safe(text),new_x='LMARGIN',new_y='NEXT')
    line('LAST SEEN / RESPONDER BRIEFING',17,True);line('SYNTHETIC EXERCISE ONLY - NOT AN OPERATIONAL REPORT',10,True);line(c['title']);line('Case: '+key);line(f"Zone: {city['label'].replace('•','-')} | {city['lat']:.6f}, {city['lng']:.6f}");line(f"Committed horizon: {result['elapsed_min']} min | Graph: {result['graph_source']} | Shelter mixture: {result['shelter_mixture']:.1%}");line(f"Verified events: {check['checked']} | SHA-256 head:");line(check['head_hash'],9);p.ln(3)
    # Schematic vector snapshot of committed polygons and priority coordinates, no external tiles.
    x,y,w,h=12,p.get_y(),186,72; p.set_fill_color(16,28,39);p.rect(x,y,w,h,'F'); features=result['rings']['features']; points=[]
    for f in features:
        g=f['geometry']; polys=[g['coordinates']] if g['type']=='Polygon' else g['coordinates'];points.extend(q for poly in polys for q in poly[0])
    if points:
        lo=min(q[0] for q in points); hi=max(q[0] for q in points); bottom=min(q[1] for q in points); top=max(q[1] for q in points);scale=min((w-10)/max(hi-lo,1e-8),(h-10)/max(top-bottom,1e-8));xy=lambda q:(x+w/2+(q[0]-(lo+hi)/2)*scale,y+h/2-(q[1]-(bottom+top)/2)*scale)
        colors={95:(105,94,165),75:(41,157,158),50:(230,174,65),25:(237,102,106)}
        for f in features:
            p.set_draw_color(*colors[f['properties']['quantile']]);g=f['geometry'];polys=[g['coordinates']] if g['type']=='Polygon' else g['coordinates'];
            for poly in polys:
                for a,b in zip(poly[0],poly[0][1:]):p.line(*xy(a),*xy(b))
        p.set_fill_color(90,205,205); by_cam={c['id']:c for c in cams}
        for r in result['priorities'][:15]:
            cam=by_cam[r['id']];px,py=xy((cam['lng'],cam['lat']))
            if x<px<x+w and y<py<y+h:p.rect(px-.7,py-.7,1.4,1.4,'F')
        p.set_fill_color(255,255,255)
        for a in history:
            px,py=xy((a['lng'],a['lat']))
            if x<px<x+w and y<py<y+h:p.ellipse(px-1,py-1,2,2,'F')
    p.set_y(y+h+2);line('Schematic probability contours: 25% red / 50% amber / 75% teal / 95% violet. White dots = confirmed exercise sightings; cyan squares = priority cameras.',9);line('Confirmed sightings',12,True)
    for a in history:line(f"{a['timestamp_est'] or 'Unknown'} (+/- {a['time_uncertainty_min']} min) | {a['lat']:.6f}, {a['lng']:.6f} | {a['lighting_regime']}")
    line('Priority cameras (modeled information gain)',12,True); by={c['id']:c for c in cams}
    for r in result['priorities'][:15]:
        cam=by[r['id']];line(f"{cam['name']} | {cam['lat']:.6f}, {cam['lng']:.6f} | {r['expected_information_gain_bits']:.3f} bits | +/-{cam['clock_drift_uncertainty_min']} min",9)
    p.add_page();line('Evidence snapshot',16,True);line('Verified local chain head: '+check['head_hash'],9)
    for n,t,hsh in snapshots:line(f"#{n} {t} | {hsh}",8)
    line('Limitations: illustrative finite network; no actual CCTV, identity verification, or dispatch. Local hashes are not independently anchored.',9)
    return Response(bytes(p.output()),media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="LAST-SEEN-exercise-briefing.pdf"'})
