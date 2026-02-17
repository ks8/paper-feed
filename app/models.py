from __future__ import annotations

from sqlalchemy import Column, Float, Integer, Text
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class Paper(Base):
    __tablename__ = "papers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    dedup_key = Column(Text, nullable=False, unique=True)
    title = Column(Text, nullable=False)
    abstract = Column(Text)
    authors = Column(Text)           # JSON array as text
    url = Column(Text, nullable=False)
    pdf_url = Column(Text)
    source = Column(Text, nullable=False)   # 'arxiv' | 'huggingface' | 'paperswithcode'
    source_id = Column(Text)
    categories = Column(Text)        # JSON array as text
    published_date = Column(Text)
    fetched_at = Column(Text, nullable=False, server_default="(datetime('now'))")
    score = Column(Float)
    score_version = Column(Integer, default=1)
    relevance_summary = Column(Text)
    enriched_at = Column(Text)
    is_read = Column(Integer, nullable=False, default=0)
    is_starred = Column(Integer, nullable=False, default=0)
    read_at = Column(Text)
    topic_scores = Column(Text)        # JSON: {"cv": 0.45, "drug": 0.12}
    primary_topic = Column(Text)       # topic id with highest score
    raw_score = Column(Float)          # pre-boost score (None if no boost applied)
    is_boosted = Column(Integer, default=0)  # 1 if author boost was applied


class FetchLog(Base):
    __tablename__ = "fetch_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    started_at = Column(Text, nullable=False, server_default="(datetime('now'))")
    finished_at = Column(Text)
    source = Column(Text)
    papers_found = Column(Integer, default=0)
    papers_new = Column(Integer, default=0)
    papers_scored = Column(Integer, default=0)
    papers_enriched = Column(Integer, default=0)
    status = Column(Text, default="running")   # 'running' | 'success' | 'error'
    error_msg = Column(Text)
