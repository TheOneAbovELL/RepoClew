"""Database connection shared by the whole backend."""

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = "sqlite:///bookshop.db"
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    """Every database model builds on this class."""


def create_tables():
    """Create the tables that do not exist yet."""
    Base.metadata.create_all(engine)


def get_session():
    """Open a database session for one request and close it afterwards."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
