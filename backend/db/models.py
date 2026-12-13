from sqlalchemy import String, Float, Integer, Text, ForeignKey, UniqueConstraint, CheckConstraint, JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase): pass

class City(Base):
    __tablename__ = 'cities'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    label: Mapped[str] = mapped_column(String)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    roads: Mapped[dict] = mapped_column(JSON)

class Case(Base):
    __tablename__ = 'cases'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str] = mapped_column(String)
    child_age_bracket: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default='ACTIVE')
    created_at: Mapped[str] = mapped_column(String)
    city_id: Mapped[str] = mapped_column(ForeignKey('cities.id'))

class SightingHypothesis(Base):
    __tablename__ = 'sightings'
    __table_args__ = (CheckConstraint("status IN ('CONFIRMED','CANDIDATE','REJECTED')"), CheckConstraint('confidence_score BETWEEN 0 AND 1'),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey('cases.id'), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    timestamp_est: Mapped[str | None] = mapped_column(String, nullable=True)
    time_uncertainty_min: Mapped[int] = mapped_column(Integer)
    spatial_uncertainty_m: Mapped[int] = mapped_column(Integer)
    lighting_regime: Mapped[str] = mapped_column(String)
    confidence_score: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String)
    frame_path: Mapped[str] = mapped_column(String)
    frame_sha256: Mapped[str] = mapped_column(String)
    bbox_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    attributes_json: Mapped[dict] = mapped_column(JSON)

class CameraNode(Base):
    __tablename__ = 'cameras'
    __table_args__ = (CheckConstraint("tier IN ('TIER_1_PUBLIC','TIER_2_COMMERCIAL','TIER_3_PRIVATE')"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    city_id: Mapped[str] = mapped_column(ForeignKey('cities.id'), index=True)
    name: Mapped[str] = mapped_column(String)
    tier: Mapped[str] = mapped_column(String)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    organization: Mapped[str] = mapped_column(String)
    contact_info: Mapped[str] = mapped_column(String)
    clock_drift_uncertainty_min: Mapped[int] = mapped_column(Integer)
    stream_status: Mapped[str] = mapped_column(String)
    mock_feed_path: Mapped[str] = mapped_column(String)

class POI(Base):
    __tablename__ = 'pois'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    city_id: Mapped[str] = mapped_column(ForeignKey('cities.id'), index=True)
    label: Mapped[str] = mapped_column(String)
    place_type: Mapped[str] = mapped_column(String)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    sheltered: Mapped[bool] = mapped_column()

class FamiliarPlace(Base):
    __tablename__ = 'familiar_places'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey('cases.id'), index=True)
    label: Mapped[str] = mapped_column(String)
    place_type: Mapped[str] = mapped_column(String)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    weight: Mapped[float] = mapped_column(Float)

class OutreachRequest(Base):
    __tablename__ = 'outreach_requests'
    __table_args__ = (CheckConstraint("status IN ('PENDING_APPROVAL','SENT','UPLOADED')"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey('cases.id'), index=True)
    camera_id: Mapped[str] = mapped_column(ForeignKey('cameras.id'))
    status: Mapped[str] = mapped_column(String)
    drafted_message: Mapped[str] = mapped_column(Text)
    upload_token: Mapped[str] = mapped_column(String, unique=True)
    expires_at: Mapped[str] = mapped_column(String)

class EvidenceEvent(Base):
    __tablename__ = 'evidence_events'
    __table_args__ = (UniqueConstraint('case_id', 'seq_num'),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey('cases.id'), index=True)
    seq_num: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String)
    summary: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(JSON)
    timestamp: Mapped[str] = mapped_column(String)
    prev_hash: Mapped[str] = mapped_column(String(64))
    event_hash: Mapped[str] = mapped_column(String(64))

class SearchRun(Base):
    __tablename__ = 'search_runs'
    case_id: Mapped[str] = mapped_column(ForeignKey('cases.id'), primary_key=True)
    inputs: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String)

class OutreachWindow(Base):
    __tablename__ = 'outreach_windows'
    request_id: Mapped[str] = mapped_column(ForeignKey('outreach_requests.id'), primary_key=True)
    window: Mapped[dict] = mapped_column(JSON)
    anchor_id: Mapped[str] = mapped_column(ForeignKey('sightings.id'))
