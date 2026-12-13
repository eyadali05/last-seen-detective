"""Durable approval boundary: graph drafts, SQLite persists, explicit approval resumes.
No actual messaging adapter; every venue is fictional and every dispatch is simulated.
"""
from datetime import datetime,timedelta,timezone
from typing import TypedDict
import secrets,uuid,os
from sqlalchemy import select
from backend.db.models import OutreachRequest,OutreachWindow
from backend.db.session import record
from backend.db.evidence import append,now
from backend.vision.scanner import time_window

class State(TypedDict,total=False):
    cameras:list; priorities:list; contacted:list; origin:dict; elapsed:int; selected:list; drafts:list; phase:str; approved:bool

def select_venues(state:State):
    cams={c['id']:c for c in state['cameras']}; selected=[cams[p['id']] for p in state['priorities'] if p['id'] in cams and cams[p['id']]['tier']=='TIER_2_COMMERCIAL' and p['id'] not in state['contacted']][:5]
    return {'selected':selected if state['origin'].get('timestamp_est') else []}

def draft_requests(state:State):
    drafts=[]
    for c in state['selected']:
        win=time_window(state['origin'],state['elapsed'],c['clock_drift_uncertainty_min']); token=secrets.token_urlsafe(32); link=os.getenv('LAST_SEEN_PORTAL_URL','http://127.0.0.1:3000').rstrip('/')+'/venue-upload/'+token
        text=f"Dear {c['name']} team, this is a fictional responder exercise. Please preserve and submit only the supplied synthetic CCTV fixture for {win['start']} to {win['end']} (UTC, including clock uncertainty). Exercise description: illustrated figure with backpack. Please do not share publicly or approach anyone. Optional demo upload: {link}. Thank you."
        drafts.append({'camera_id':c['id'],'window':win,'upload_token':token,'drafted_message':text})
    return {'drafts':drafts}

def human_approval_gate(state:State): return {'phase':'APPROVED' if state.get('approved') else 'PENDING_APPROVAL'}
def dispatch_and_monitor(state:State):
    if state.get('phase')!='APPROVED': raise ValueError('Approval required')
    return {'phase':'SENT'}

def workflow(state,dispatch=False):
    # LangGraph optional for offline installation. Both paths execute the same nodes.
    try: from langgraph.graph import StateGraph,START,END
    except ImportError:
        if dispatch: state.update(human_approval_gate(state)); state.update(dispatch_and_monitor(state))
        else:
            for node in (select_venues,draft_requests,human_approval_gate): state.update(node(state))
        return state,'Python offline workflow'
    graph=StateGraph(State)
    if dispatch:
        graph.add_node('human_approval_gate',human_approval_gate); graph.add_node('dispatch_and_monitor',dispatch_and_monitor); graph.add_edge(START,'human_approval_gate'); graph.add_edge('human_approval_gate','dispatch_and_monitor'); graph.add_edge('dispatch_and_monitor',END)
    else:
        graph.add_node('select_venues',select_venues); graph.add_node('draft_requests',draft_requests); graph.add_node('human_approval_gate',human_approval_gate); graph.add_edge(START,'select_venues'); graph.add_edge('select_venues','draft_requests'); graph.add_edge('draft_requests','human_approval_gate'); graph.add_edge('human_approval_gate',END)
    return graph.compile().invoke(state),'LangGraph + durable SQLite approval boundary'

def draft_batch(s,case_id,cameras,priorities,origin,elapsed):
    existing=s.scalars(select(OutreachRequest).where(OutreachRequest.case_id==case_id)).all()
    # No duplicate or repeated requests to a venue for this exercise case.
    state,engine=workflow({'cameras':cameras,'priorities':priorities,'contacted':[r.camera_id for r in existing],'origin':origin,'elapsed':elapsed})
    for d in state['drafts']:
        r=OutreachRequest(id=str(uuid.uuid4()),case_id=case_id,camera_id=d['camera_id'],status='PENDING_APPROVAL',drafted_message=d['drafted_message'],upload_token=d['upload_token'],expires_at=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()); s.add(r); s.flush(); s.add(OutreachWindow(request_id=r.id,window=d['window'],anchor_id=origin['id'])); append(s,case_id,'OUTREACH_DRAFTED','Fictional venue request queued for coordinator review',{'request_id':r.id,'camera_id':r.camera_id,'window':d['window'],'engine':engine})
    return len(state['drafts']),engine

def approve(s,r,message):
    if r.status!='PENDING_APPROVAL': raise ValueError('Request is not pending.')
    if datetime.fromisoformat(r.expires_at)<=datetime.now(timezone.utc): raise ValueError('Request expired; create a new exercise case.')
    if message is not None:
        if '/venue-upload/'+r.upload_token not in message: raise ValueError('Edited draft must retain its own upload link.')
        r.drafted_message=message
    state,engine=workflow({'approved':True},dispatch=True); r.status=state['phase']; append(s,r.case_id,'OUTREACH_SENT','Coordinator approved simulated dispatch; no external message sent',{'request_id':r.id,'camera_id':r.camera_id,'engine':engine,'approved_at':now()})
    return public_record(r)

def public_record(r):
    d=record(r); d['status']='FOOTAGE_RECEIVED' if r.status=='UPLOADED' else r.status; return d
