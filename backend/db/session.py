from contextlib import contextmanager
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from backend.core.config import DATA_DIR
from backend.db.models import Base
engine = create_engine(f'sqlite:///{DATA_DIR / "last_seen.sqlite3"}', connect_args={'check_same_thread': False, 'timeout': 15})
@event.listens_for(engine, 'connect')
def configure_sqlite(connection, _):
    c = connection.cursor()
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('PRAGMA busy_timeout=15000')
    c.execute('PRAGMA journal_mode=WAL')
    c.close()
Session = sessionmaker(bind=engine, expire_on_commit=False)
def init_db():
    Base.metadata.create_all(engine)
@contextmanager
def transaction(write=False):
    with Session() as s:
        try:
            if write:
                s.execute(text('BEGIN IMMEDIATE'))
            yield s
            if write: s.commit()
        except BaseException:
            s.rollback()
            raise

def record(obj):
    return {c.key: getattr(obj, c.key) for c in obj.__table__.columns}
