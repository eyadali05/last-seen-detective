import hashlib, json, uuid, hmac
from datetime import datetime, timezone
from sqlalchemy import select
from backend.db.models import EvidenceEvent
from backend.db.session import record
GENESIS = '0' * 64
PAYLOAD_FIELDS = ('id','case_id','seq_num','event_type','summary','metadata_json','timestamp','prev_hash')
def now(): return datetime.now(timezone.utc).isoformat(timespec='microseconds')
def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')
def digest(payload):
    return hashlib.sha256(canonical({k: payload[k] for k in PAYLOAD_FIELDS})).hexdigest()
def append(s, case_id, event_type, summary, metadata):
    # Caller holds BEGIN IMMEDIATE so concurrent writes cannot fork the chain.
    last = s.scalar(select(EvidenceEvent).where(EvidenceEvent.case_id == case_id).order_by(EvidenceEvent.seq_num.desc()).limit(1))
    p = dict(id=str(uuid.uuid4()), case_id=case_id, seq_num=last.seq_num+1 if last else 1, event_type=event_type, summary=summary, metadata_json=metadata, timestamp=now(), prev_hash=last.event_hash if last else GENESIS)
    e = EvidenceEvent(**p, event_hash=digest(p)); s.add(e); s.flush(); return e

def verify(events):
    prev = GENESIS
    for i,e in enumerate(events,1):
        p=record(e)
        if e.seq_num != i or e.prev_hash != prev or not hmac.compare_digest(e.event_hash,digest(p)):
            return dict(valid=False, checked=i-1, first_invalid_seq=e.seq_num, head_hash=prev)
        prev=e.event_hash
    return dict(valid=bool(events), checked=len(events), first_invalid_seq=None, head_hash=prev)
