from __future__ import annotations

import asyncio
import json
import logging
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import or_, text
from sqlalchemy.orm import Session

from .config import AppConfig, compute_profile_hash, load_config
from .database import get_db, get_engine
from .models import FetchLog, Paper
from .pipeline import rescore_all_papers, run_daily_fetch

logger = logging.getLogger(__name__)

PROFILE_HASH_FILE = Path(__file__).parent.parent / "data" / "profile.hash"

config: AppConfig = load_config()
scheduler = BackgroundScheduler(daemon=True)
_fetch_lock = threading.Lock()
_fetch_in_progress = False


# ---------------------------------------------------------------------------
# Startup / shutdown
# ---------------------------------------------------------------------------

def _check_rescore_needed():
    """If the profile hash changed, re-score all existing papers."""
    current_hash = compute_profile_hash(config)
    stored_hash = PROFILE_HASH_FILE.read_text().strip() if PROFILE_HASH_FILE.exists() else ""
    if current_hash != stored_hash:
        logger.info(
            "Profile hash changed (%s → %s). Re-scoring all papers in background...",
            stored_hash or "none",
            current_hash,
        )
        from .database import get_session_factory
        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            rescore_all_papers(config, db)
            PROFILE_HASH_FILE.parent.mkdir(parents=True, exist_ok=True)
            PROFILE_HASH_FILE.write_text(current_hash)
        finally:
            db.close()


def _scheduled_fetch():
    """Called by APScheduler — runs the pipeline synchronously."""
    global _fetch_in_progress
    if not _fetch_lock.acquire(blocking=False):
        logger.info("Fetch already in progress, skipping scheduled run.")
        return
    _fetch_in_progress = True
    from .database import get_session_factory
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        asyncio.run(run_daily_fetch(config, db))
    except Exception:
        logger.exception("Scheduled fetch failed")
    finally:
        db.close()
        _fetch_in_progress = False
        _fetch_lock.release()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting RSS Papers Feed...")

    # Ensure DB is initialized
    get_engine()

    # Check if re-scoring is needed (background thread so startup isn't blocked)
    rescore_thread = threading.Thread(target=_check_rescore_needed, daemon=True)
    rescore_thread.start()

    # Set up daily scheduler
    scheduler.add_job(
        _scheduled_fetch,
        "cron",
        hour=config.schedule.fetch_hour,
        minute=config.schedule.fetch_minute,
        id="daily_fetch",
        replace_existing=True,
    )
    scheduler.start()
    logger.info(
        "Scheduler started. Daily fetch at %02d:%02d local time.",
        config.schedule.fetch_hour,
        config.schedule.fetch_minute,
    )

    yield

    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped.")


app = FastAPI(title="RSS Papers Feed", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
async def index():
    return (STATIC_DIR / "index.html").read_text()


# ---------------------------------------------------------------------------
# API models
# ---------------------------------------------------------------------------

class PaperOut(BaseModel):
    id: int
    dedup_key: str
    title: str
    abstract: Optional[str]
    authors: Optional[list[str]]
    url: str
    pdf_url: Optional[str]
    source: str
    categories: Optional[list[str]]
    published_date: Optional[str]
    fetched_at: str
    score: Optional[float]
    relevance_summary: Optional[str]
    is_read: bool
    is_starred: bool
    topic_scores: Optional[dict] = None
    primary_topic: Optional[str] = None
    is_boosted: bool = False
    raw_score: Optional[float] = None

    @classmethod
    def from_orm(cls, p: Paper) -> "PaperOut":
        return cls(
            id=p.id,
            dedup_key=p.dedup_key,
            title=p.title,
            abstract=p.abstract,
            authors=json.loads(p.authors) if p.authors else None,
            url=p.url,
            pdf_url=p.pdf_url,
            source=p.source,
            categories=json.loads(p.categories) if p.categories else None,
            published_date=p.published_date,
            fetched_at=p.fetched_at,
            score=p.score,
            relevance_summary=p.relevance_summary,
            is_read=bool(p.is_read),
            is_starred=bool(p.is_starred),
            topic_scores=json.loads(p.topic_scores) if p.topic_scores else None,
            primary_topic=p.primary_topic,
            is_boosted=bool(p.is_boosted),
            raw_score=p.raw_score,
        )


class PaperPatch(BaseModel):
    is_read: Optional[bool] = None
    is_starred: Optional[bool] = None


class PapersResponse(BaseModel):
    papers: list[PaperOut]
    total: int
    page: int
    per_page: int
    total_pages: int


# ---------------------------------------------------------------------------
# Paper routes
# ---------------------------------------------------------------------------

@app.get("/api/papers", response_model=PapersResponse)
def list_papers(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    source: Optional[str] = None,
    min_score: Optional[float] = None,
    max_score: Optional[float] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    is_read: Optional[bool] = None,
    is_starred: Optional[bool] = None,
    q: Optional[str] = None,
    topic: Optional[str] = None,
    db: Session = Depends(get_db),
):
    import math

    query = db.query(Paper)

    if topic:
        query = query.filter(Paper.primary_topic == topic)
    if source:
        query = query.filter(Paper.source == source)
    if min_score is not None:
        query = query.filter(Paper.score >= min_score)
    if max_score is not None:
        query = query.filter(Paper.score <= max_score)
    if date_from:
        query = query.filter(
            or_(Paper.published_date >= date_from, Paper.fetched_at >= date_from)
        )
    if date_to:
        query = query.filter(
            or_(Paper.published_date <= date_to, Paper.fetched_at <= date_to)
        )
    if is_read is not None:
        query = query.filter(Paper.is_read == (1 if is_read else 0))
    if is_starred is not None:
        query = query.filter(Paper.is_starred == (1 if is_starred else 0))
    if q:
        term = f"%{q}%"
        query = query.filter(
            or_(Paper.title.ilike(term), Paper.abstract.ilike(term))
        )

    total = query.count()

    if topic:
        order = query.order_by(
            text(f"CAST(json_extract(topic_scores, '$.{topic}') AS REAL) DESC"),
            Paper.fetched_at.desc(),
        )
    else:
        order = query.order_by(Paper.score.desc().nullslast(), Paper.fetched_at.desc())

    papers = order.offset((page - 1) * per_page).limit(per_page).all()

    return PapersResponse(
        papers=[PaperOut.from_orm(p) for p in papers],
        total=total,
        page=page,
        per_page=per_page,
        total_pages=max(1, math.ceil(total / per_page)),
    )


@app.get("/api/papers/{paper_id}", response_model=PaperOut)
def get_paper(paper_id: int, db: Session = Depends(get_db)):
    paper = db.query(Paper).filter(Paper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    return PaperOut.from_orm(paper)


@app.patch("/api/papers/{paper_id}", response_model=PaperOut)
def patch_paper(paper_id: int, patch: PaperPatch, db: Session = Depends(get_db)):
    paper = db.query(Paper).filter(Paper.id == paper_id).first()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if patch.is_read is not None:
        paper.is_read = 1 if patch.is_read else 0
        if patch.is_read:
            paper.read_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    if patch.is_starred is not None:
        paper.is_starred = 1 if patch.is_starred else 0
    db.commit()
    db.refresh(paper)
    return PaperOut.from_orm(paper)


# ---------------------------------------------------------------------------
# Fetch trigger + status
# ---------------------------------------------------------------------------

@app.post("/api/fetch/trigger")
async def trigger_fetch(db: Session = Depends(get_db)):
    global _fetch_in_progress
    if _fetch_in_progress:
        return {"status": "already_running", "message": "A fetch is already in progress."}

    async def _run():
        global _fetch_in_progress
        if not _fetch_lock.acquire(blocking=False):
            return
        _fetch_in_progress = True
        from .database import get_session_factory
        SessionLocal = get_session_factory()
        bg_db = SessionLocal()
        try:
            await run_daily_fetch(config, bg_db)
        except Exception:
            logger.exception("Triggered fetch failed")
        finally:
            bg_db.close()
            _fetch_in_progress = False
            _fetch_lock.release()

    asyncio.create_task(_run())
    return {"status": "started", "message": "Fetch triggered. Check /api/status for progress."}


@app.get("/api/status")
def get_status(db: Session = Depends(get_db)):
    from .sources.google_sheet import load_cached_liked_papers

    last_log = (
        db.query(FetchLog)
        .filter(FetchLog.status != "running")
        .order_by(FetchLog.id.desc())
        .first()
    )
    running_log = (
        db.query(FetchLog)
        .filter(FetchLog.status == "running")
        .order_by(FetchLog.id.desc())
        .first()
    )
    total_papers = db.query(Paper).count()

    next_job = scheduler.get_job("daily_fetch")
    next_run = None
    if next_job and next_job.next_run_time:
        next_run = next_job.next_run_time.isoformat()

    sheet_cache = load_cached_liked_papers(config)

    return {
        "scheduler_running": scheduler.running,
        "fetch_in_progress": _fetch_in_progress,
        "next_fetch": next_run,
        "total_papers": total_papers,
        "liked_papers": {
            "config_count": len(config.profile.liked_examples),
            "sheet_count": len(sheet_cache),
        },
        "last_fetch": {
            "started_at": last_log.started_at if last_log else None,
            "finished_at": last_log.finished_at if last_log else None,
            "status": last_log.status if last_log else None,
            "papers_found": last_log.papers_found if last_log else 0,
            "papers_new": last_log.papers_new if last_log else 0,
            "papers_scored": last_log.papers_scored if last_log else 0,
            "error_msg": last_log.error_msg if last_log else None,
        },
        "current_fetch": {
            "started_at": running_log.started_at if running_log else None,
        } if running_log else None,
    }


@app.get("/api/topics")
def list_topics():
    return [{"id": t.id, "name": t.name} for t in config.topics]


@app.get("/api/config")
def get_ui_config():
    return {
        "default_min_score": config.ui.default_min_score,
        "papers_per_page": config.ui.papers_per_page,
    }
