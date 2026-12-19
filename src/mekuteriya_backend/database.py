from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from mekuteriya_backend.config import settings

# pool_pre_ping: a connection broken by a database restart is noticed and
# replaced, instead of failing the next request. At most 20 connections per
# server process, and a request waits at most 10 s for one: keep
# (processes x 20) below PostgreSQL's max_connections (100 by default).
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=10,
    pool_timeout=10,
    # A database that does not answer fails a request in 5 s, not minutes.
    connect_args={"connect_timeout": 5},
    # A database error's log line leaves out the values (e.g. users' emails).
    hide_parameters=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False)

class Base(DeclarativeBase):
    pass

def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()