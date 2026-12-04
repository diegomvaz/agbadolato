"""Vídeos do canal: lista, seleção, download, transcrição, análise e página do vídeo."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlmodel import Session, func, select

from app import jobs
from app.config import get_settings
from app.models import ACTIVE_JOB_STATUSES, Job, JobStatus, JobType, Transcript, TranscriptSegment, Video, VideoStatus
from app.services import paths
from app.web import SessionDep, templates
from app.web import flash as _flash
from app.web import get_video as _get_video
from app.web import not_found as _not_found

router = APIRouter()

PAGE_SIZE = 50


# ---------- auxiliares ----------


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _active_jobs_by_video(session: Session) -> dict[int, Job]:
    active = session.exec(select(Job).where(Job.status.in_(ACTIVE_JOB_STATUSES), Job.video_id.is_not(None)))
    result: dict[int, Job] = {}
    for job in active:
        # o job em execução tem prioridade sobre o que está na fila
        if job.video_id not in result or job.status == JobStatus.running:
            result[job.video_id] = job
    return result


def _has_active_jobs(session: Session) -> bool:
    return session.exec(select(Job.id).where(Job.status.in_(ACTIVE_JOB_STATUSES)).limit(1)).first() is not None


@dataclass
class VideoFilters:
    status: list[str]
    q: str
    date_from: str
    date_to: str
    tab: str
    members: str  # "" = todos, "hide" = sem os exclusivos para membros, "only" = só eles


def video_filters(
    status: Annotated[list[str], Query()] = [],  # noqa: B006
    q: str = "",
    date_from: str = "",
    date_to: str = "",
    tab: str = "",
    members: str = "",
) -> VideoFilters:
    return VideoFilters(
        status=status, q=q.strip(), date_from=date_from, date_to=date_to, tab=tab, members=members
    )


FiltersDep = Annotated[VideoFilters, Depends(video_filters)]


def _videos_context(session: Session, filters: VideoFilters, page: int) -> dict:
    stmt = select(Video)
    if filters.status:
        stmt = stmt.where(Video.status.in_(filters.status))
    if filters.q:
        stmt = stmt.where(Video.title.ilike(f"%{filters.q}%"))
    if d := _parse_date(filters.date_from):
        stmt = stmt.where(Video.published_at >= datetime.combine(d, time.min))
    if d := _parse_date(filters.date_to):
        stmt = stmt.where(Video.published_at < datetime.combine(d + timedelta(days=1), time.min))
    if filters.tab:
        stmt = stmt.where(Video.source_tab == filters.tab)
    if filters.members == "hide":
        stmt = stmt.where(Video.members_only.is_(False))
    elif filters.members == "only":
        stmt = stmt.where(Video.members_only.is_(True))

    total = session.exec(select(func.count()).select_from(stmt.subquery())).one()
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(max(page, 1), pages)
    videos = session.exec(
        stmt.order_by(Video.published_at.desc().nulls_last(), Video.id.desc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).all()
    return {
        "videos": videos,
        "total": total,
        "page": page,
        "pages": pages,
        "active_jobs": _active_jobs_by_video(session),
        "has_active": _has_active_jobs(session),
        "members_ok": bool(get_settings().ytdlp_cookies_browser),
    }


# ---------- vídeos ----------


@router.get("/", response_class=HTMLResponse)
def videos_page(request: Request, session: SessionDep, filters: FiltersDep, page: int = 1):
    counts = dict(session.exec(select(Video.status, func.count()).group_by(Video.status)).all())
    last_sync = session.exec(
        select(Job.finished_at)
        .where(Job.type == JobType.sync, Job.status == JobStatus.done)
        .order_by(Job.finished_at.desc())
    ).first()
    tabs = session.exec(select(Video.source_tab).distinct()).all()
    context = {
        "active_nav": "videos",
        "filters": filters,
        "counts": counts,
        "total_videos": sum(counts.values()),
        "statuses": list(VideoStatus),
        "tabs": sorted(tabs),
        "last_sync": last_sync,
        **_videos_context(session, filters, page),
    }
    return templates.TemplateResponse(request, "videos.html", context)


@router.get("/partials/videos", response_class=HTMLResponse)
def videos_table(request: Request, session: SessionDep, filters: FiltersDep, page: int = 1):
    return templates.TemplateResponse(
        request, "partials/videos_table.html", _videos_context(session, filters, page)
    )


@router.post("/sync", response_class=HTMLResponse)
def sync(request: Request, session: SessionDep):
    jobs.enqueue(session, JobType.sync)
    return _flash(request, "Sincronização do canal colocada na fila.")


@router.post("/videos/process", response_class=HTMLResponse)
def process_videos(request: Request, session: SessionDep, ids: Annotated[list[str], Form()] = []):  # noqa: B006
    if not ids:
        return _flash(request, "Nenhum vídeo selecionado.", "error")
    count, skipped = jobs.process_videos(session, ids)
    steps = "baixar, transcrever e analisar" if get_settings().analyze_after_transcribe else "baixar e transcrever"
    message = f"{count} vídeo(s) na fila para {steps}."
    if skipped:
        message += f" {skipped} pulado(s) por ser(em) exclusivo(s) para membros."
    return _flash(
        request,
        message,
        **{"HX-Trigger": "refreshVideos, selectionProcessed"},
    )


@router.get("/videos/analyze/estimate", response_class=HTMLResponse)
def analyze_estimate(request: Request, session: SessionDep, ids: Annotated[list[str], Query()] = []):  # noqa: B006
    """Confirmação de "Analisar selecionados" com a estimativa de custo."""
    videos = [v for v in jobs.transcribed_videos(session, ids) if v.status not in (VideoStatus.analyzed, VideoStatus.reviewed)]
    per_minute, based_on = jobs.analysis_cost_per_minute(session)
    minutes = sum((v.duration_s or 0) for v in videos) / 60
    return templates.TemplateResponse(
        request,
        "partials/analyze_confirm.html",
        {
            "n_selected": len(ids),
            "n_videos": len(videos),
            "minutes": minutes,
            "estimate": minutes * per_minute,
            "based_on": based_on,
            "model": get_settings().claude_model,
            "effort": get_settings().claude_effort,
        },
    )


@router.post("/videos/analyze", response_class=HTMLResponse)
def analyze_selected(request: Request, session: SessionDep, ids: Annotated[list[str], Form()] = []):  # noqa: B006
    count = jobs.analyze_videos(session, ids)
    if not count:
        return _flash(request, "Nenhum dos vídeos selecionados está transcrito e pendente de análise.", "error")
    return _flash(
        request, f"{count} vídeo(s) na fila de análise.", **{"HX-Trigger": "refreshVideos, selectionProcessed"}
    )


@router.post("/videos/{youtube_id}/analyze", response_class=HTMLResponse)
def analyze_video(request: Request, session: SessionDep, youtube_id: str, force: Annotated[bool, Form()] = False):
    video = _get_video(session, youtube_id)
    if video is None:
        return _not_found(request)
    if session.exec(select(Transcript.id).where(Transcript.video_id == video.id)).first() is None:
        return _flash(request, "O vídeo ainda não foi transcrito.", "error", 409)
    if video.status == VideoStatus.reviewed:
        return _flash(request, "Este vídeo já foi revisado; a reanálise duplicaria eventos no catálogo.", "error", 409)
    jobs.enqueue(session, JobType.analyze, video, force)
    return Response(headers={"HX-Redirect": f"/videos/{youtube_id}"})


@router.post("/videos/{youtube_id}/download", response_class=HTMLResponse)
def download_video(request: Request, session: SessionDep, youtube_id: str, force: Annotated[bool, Form()] = False):
    video = _get_video(session, youtube_id)
    if video is None:
        return _not_found(request)
    if not jobs.can_download(video):
        return _flash(request, jobs.MEMBERS_ONLY_MESSAGE, "error", 409)
    jobs.enqueue(session, JobType.download, video, force)
    if request.headers.get("HX-Target") == "flash":
        return _flash(request, f"“{video.title}” na fila.", **{"HX-Trigger": "refreshVideos"})
    return Response(headers={"HX-Redirect": f"/videos/{youtube_id}"})


@router.post("/videos/{youtube_id}/transcribe", response_class=HTMLResponse)
def transcribe_video(
    request: Request, session: SessionDep, youtube_id: str, force: Annotated[bool, Form()] = False
):
    video = _get_video(session, youtube_id)
    if video is None:
        return _not_found(request)
    if not paths.audio_path(youtube_id).exists():
        return _flash(request, "O áudio ainda não foi baixado. Baixe o vídeo antes de transcrever.", "error", 409)
    jobs.enqueue(session, JobType.transcribe, video, force)
    return Response(headers={"HX-Redirect": f"/videos/{youtube_id}"})


def _video_jobs(session: Session, video: Video) -> list[Job]:
    return session.exec(
        select(Job).where(Job.video_id == video.id).order_by(Job.created_at.desc(), Job.id.desc()).limit(20)
    ).all()


def _current_job(video_jobs: list[Job]) -> Job | None:
    active = [j for j in video_jobs if j.status in ACTIVE_JOB_STATUSES]
    running = [j for j in active if j.status == JobStatus.running]
    return (running or active or [None])[0]


@router.get("/videos/{youtube_id}", response_class=HTMLResponse)
def video_page(request: Request, session: SessionDep, youtube_id: str):
    video = _get_video(session, youtube_id)
    if video is None:
        return _not_found(request)
    transcript = session.exec(select(Transcript).where(Transcript.video_id == video.id)).first()
    segments = (
        session.exec(
            select(TranscriptSegment)
            .where(TranscriptSegment.transcript_id == transcript.id)
            .order_by(TranscriptSegment.idx)
        ).all()
        if transcript
        else []
    )
    video_jobs = _video_jobs(session, video)
    context = {
        "video": video,
        "transcript": transcript,
        "segments": segments,
        "jobs": video_jobs,
        "current_job": _current_job(video_jobs),
        "has_audio": paths.audio_path(youtube_id).exists(),
        "members_ok": bool(get_settings().ytdlp_cookies_browser),
    }
    return templates.TemplateResponse(request, "video.html", context)


@router.get("/partials/videos/{youtube_id}/status", response_class=HTMLResponse)
def video_status(request: Request, session: SessionDep, youtube_id: str, was_active: int = 0):
    video = _get_video(session, youtube_id)
    if video is None:
        return _not_found(request)
    current_job = _current_job(_video_jobs(session, video))
    if was_active and current_job is None:
        # o job acabou: recarrega a página para mostrar a transcrição e as novas ações
        return Response(headers={"HX-Refresh": "true"})
    return templates.TemplateResponse(
        request, "partials/video_status.html", {"video": video, "current_job": current_job}
    )


@router.get("/videos/{youtube_id}/transcript.{fmt}")
def transcript_file(request: Request, youtube_id: str, fmt: str):
    if fmt not in ("txt", "srt", "json"):
        return _not_found(request)
    path = paths.video_dir(youtube_id) / f"transcript.{fmt}"
    if not path.exists():
        return _not_found(request)
    return FileResponse(path, filename=f"{youtube_id}.{fmt}")
