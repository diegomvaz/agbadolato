"""Consultas das telas do admin: vídeos, jobs e status do worker. Só leem o banco."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlmodel import Session, func, select

from app.models import ACTIVE_JOB_STATUSES, Job, JobStatus, JobType, Video, VideoStatus, WorkerHeartbeat

PAGE_SIZE = 50
WORKER_TIMEOUT_S = 15


@dataclass
class VideoFilters:
    status: list[str]
    q: str = ""
    date_from: str = ""
    date_to: str = ""
    tab: str = ""
    members: str = ""  # "" = todos, "hide" = sem os exclusivos para membros, "only" = só eles


@dataclass
class VideoPage:
    videos: list[Video]
    total: int
    page: int
    pages: int


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def search_videos(session: Session, f: VideoFilters, page: int) -> VideoPage:
    stmt = select(Video)
    if f.status:
        stmt = stmt.where(Video.status.in_(f.status))
    if f.q:
        stmt = stmt.where(Video.title.ilike(f"%{f.q}%"))
    if d := _parse_date(f.date_from):
        stmt = stmt.where(Video.published_at >= datetime.combine(d, time.min))
    if d := _parse_date(f.date_to):
        stmt = stmt.where(Video.published_at < datetime.combine(d + timedelta(days=1), time.min))
    if f.tab:
        stmt = stmt.where(Video.source_tab == f.tab)
    if f.members == "hide":
        stmt = stmt.where(Video.members_only.is_(False))
    elif f.members == "only":
        stmt = stmt.where(Video.members_only.is_(True))

    total = session.exec(select(func.count()).select_from(stmt.subquery())).one()
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(max(page, 1), pages)
    videos = session.exec(
        stmt.order_by(Video.published_at.desc().nulls_last(), Video.id.desc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).all()
    return VideoPage(list(videos), total, page, pages)


def video_status_counts(session: Session, members: str = "") -> dict[str, int]:
    """Vídeos por status, respeitando só o filtro de membros (os atalhos de status ficam coerentes com a lista)."""
    stmt = select(Video.status, func.count()).group_by(Video.status)
    if members == "hide":
        stmt = stmt.where(Video.members_only.is_(False))
    elif members == "only":
        stmt = stmt.where(Video.members_only.is_(True))
    return {str(k): n for k, n in session.exec(stmt).all()}


def video_tabs(session: Session) -> list[str]:
    return sorted(session.exec(select(Video.source_tab).distinct()).all())


def last_sync(session: Session) -> datetime | None:
    return session.exec(
        select(Job.finished_at)
        .where(Job.type == JobType.sync, Job.status == JobStatus.done)
        .order_by(Job.finished_at.desc())
    ).first()


def active_jobs_by_video(session: Session) -> dict[int, Job]:
    """O job ativo de cada vídeo; o que está rodando tem prioridade sobre o que está na fila."""
    result: dict[int, Job] = {}
    for job in session.exec(select(Job).where(Job.status.in_(ACTIVE_JOB_STATUSES), Job.video_id.is_not(None))):
        if job.video_id not in result or job.status == JobStatus.running:
            result[job.video_id] = job
    return result


def video_jobs(session: Session, video: Video, limit: int = 20) -> list[Job]:
    return list(
        session.exec(
            select(Job).where(Job.video_id == video.id).order_by(Job.created_at.desc(), Job.id.desc()).limit(limit)
        ).all()
    )


def current_job(jobs: list[Job]) -> Job | None:
    active = [j for j in jobs if j.status in ACTIVE_JOB_STATUSES]
    running = [j for j in active if j.status == JobStatus.running]
    return (running or active or [None])[0]


@dataclass
class JobsOverview:
    running: list[Job]
    queued: list[Job]
    recent: list[Job]
    videos: dict[int, Video]


def jobs_overview(session: Session, recent_limit: int = 50) -> JobsOverview:
    running = session.exec(select(Job).where(Job.status == JobStatus.running)).all()
    queued = session.exec(select(Job).where(Job.status == JobStatus.queued).order_by(Job.created_at, Job.id)).all()
    recent = session.exec(
        select(Job)
        .where(Job.status.in_((JobStatus.done, JobStatus.failed, JobStatus.canceled)))
        .order_by(Job.finished_at.desc())
        .limit(recent_limit)
    ).all()
    return JobsOverview(list(running), list(queued), list(recent), videos_of(session, [*running, *queued, *recent]))


def videos_of(session: Session, jobs: list[Job]) -> dict[int, Video]:
    ids = {j.video_id for j in jobs if j.video_id}
    if not ids:
        return {}
    return {v.id: v for v in session.exec(select(Video).where(Video.id.in_(ids))).all()}


@dataclass
class WorkerStatus:
    alive: bool
    running: list[Job]
    queued: int


def worker_status(session: Session) -> WorkerStatus:
    """Uma linha de heartbeat por pista (1 = mídia, 2 = IA); o worker está vivo se alguma for recente."""
    fresh = [
        hb
        for hb in session.exec(select(WorkerHeartbeat).order_by(WorkerHeartbeat.id))
        if (datetime.now() - hb.last_seen).total_seconds() < WORKER_TIMEOUT_S
    ]
    running = [job for hb in fresh if hb.current_job_id and (job := session.get(Job, hb.current_job_id))]
    queued = session.exec(select(func.count()).select_from(Job).where(Job.status == JobStatus.queued)).one()
    return WorkerStatus(bool(fresh), running, queued)


def review_count(session: Session) -> int:
    return session.exec(select(func.count()).select_from(Video).where(Video.status == VideoStatus.analyzed)).one()


def get_video(session: Session, youtube_id: str) -> Video | None:
    return session.exec(select(Video).where(Video.youtube_id == youtube_id)).first()


def has_active_jobs(session: Session) -> bool:
    return session.exec(select(Job.id).where(Job.status.in_(ACTIVE_JOB_STATUSES)).limit(1)).first() is not None
