"""App web (FastAPI + Jinja2 + HTMX)."""

from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated

from fastapi import Depends, FastAPI, Form, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session, func, select

from app import jobs
from app.config import get_settings
from app.db import init_db
from app.models import (
    ACTIVE_JOB_STATUSES,
    Job,
    JobStatus,
    JobType,
    Transcript,
    TranscriptSegment,
    Video,
    VideoStatus,
    WorkerHeartbeat,
)
from app.routes import review
from app.services import paths
from app.web import APP_DIR, SessionDep, templates
from app.web import flash as _flash
from app.web import get_video as _get_video
from app.web import not_found as _not_found

PAGE_SIZE = 50
WORKER_TIMEOUT_S = 15


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_settings()  # falha cedo se o .env estiver inválido
    init_db()
    yield


app = FastAPI(title="Coleção AG Badolato", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
app.include_router(review.router)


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


def video_filters(
    status: Annotated[list[str], Query()] = [],  # noqa: B006
    q: str = "",
    date_from: str = "",
    date_to: str = "",
    tab: str = "",
) -> VideoFilters:
    return VideoFilters(status=status, q=q.strip(), date_from=date_from, date_to=date_to, tab=tab)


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
    }


# ---------- vídeos ----------


@app.get("/", response_class=HTMLResponse)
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


@app.get("/partials/videos", response_class=HTMLResponse)
def videos_table(request: Request, session: SessionDep, filters: FiltersDep, page: int = 1):
    return templates.TemplateResponse(
        request, "partials/videos_table.html", _videos_context(session, filters, page)
    )


@app.post("/sync", response_class=HTMLResponse)
def sync(request: Request, session: SessionDep):
    jobs.enqueue(session, JobType.sync)
    return _flash(request, "Sincronização do canal colocada na fila.")


@app.post("/videos/process", response_class=HTMLResponse)
def process_videos(request: Request, session: SessionDep, ids: Annotated[list[str], Form()] = []):  # noqa: B006
    if not ids:
        return _flash(request, "Nenhum vídeo selecionado.", "error")
    count = jobs.process_videos(session, ids)
    steps = "baixar, transcrever e analisar" if get_settings().analyze_after_transcribe else "baixar e transcrever"
    return _flash(
        request,
        f"{count} vídeo(s) na fila para {steps}.",
        **{"HX-Trigger": "refreshVideos, selectionProcessed"},
    )


@app.get("/videos/analyze/estimate", response_class=HTMLResponse)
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


@app.post("/videos/analyze", response_class=HTMLResponse)
def analyze_selected(request: Request, session: SessionDep, ids: Annotated[list[str], Form()] = []):  # noqa: B006
    count = jobs.analyze_videos(session, ids)
    if not count:
        return _flash(request, "Nenhum dos vídeos selecionados está transcrito e pendente de análise.", "error")
    return _flash(
        request, f"{count} vídeo(s) na fila de análise.", **{"HX-Trigger": "refreshVideos, selectionProcessed"}
    )


@app.post("/videos/{youtube_id}/analyze", response_class=HTMLResponse)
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


@app.post("/videos/{youtube_id}/download", response_class=HTMLResponse)
def download_video(request: Request, session: SessionDep, youtube_id: str, force: Annotated[bool, Form()] = False):
    video = _get_video(session, youtube_id)
    if video is None:
        return _not_found(request)
    jobs.enqueue(session, JobType.download, video, force)
    if request.headers.get("HX-Target") == "flash":
        return _flash(request, f"“{video.title}” na fila.", **{"HX-Trigger": "refreshVideos"})
    return Response(headers={"HX-Redirect": f"/videos/{youtube_id}"})


@app.post("/videos/{youtube_id}/transcribe", response_class=HTMLResponse)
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


@app.get("/videos/{youtube_id}", response_class=HTMLResponse)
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
    }
    return templates.TemplateResponse(request, "video.html", context)


@app.get("/partials/videos/{youtube_id}/status", response_class=HTMLResponse)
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


@app.get("/videos/{youtube_id}/transcript.{fmt}")
def transcript_file(request: Request, youtube_id: str, fmt: str):
    if fmt not in ("txt", "srt", "json"):
        return _not_found(request)
    path = paths.video_dir(youtube_id) / f"transcript.{fmt}"
    if not path.exists():
        return _not_found(request)
    return FileResponse(path, filename=f"{youtube_id}.{fmt}")


# ---------- fila ----------


def _jobs_context(session: Session) -> dict:
    running = session.exec(select(Job).where(Job.status == JobStatus.running)).all()
    queued = session.exec(
        select(Job).where(Job.status == JobStatus.queued).order_by(Job.created_at, Job.id)
    ).all()
    recent = session.exec(
        select(Job)
        .where(Job.status.in_((JobStatus.done, JobStatus.failed, JobStatus.canceled)))
        .order_by(Job.finished_at.desc())
        .limit(50)
    ).all()
    video_ids = {j.video_id for j in [*running, *queued, *recent] if j.video_id}
    videos = {v.id: v for v in session.exec(select(Video).where(Video.id.in_(video_ids))).all()}
    return {"running": running, "queued": queued, "recent": recent, "videos": videos}


@app.get("/jobs", response_class=HTMLResponse)
def jobs_page(request: Request, session: SessionDep):
    return templates.TemplateResponse(request, "jobs.html", {"active_nav": "jobs", **_jobs_context(session)})


@app.get("/partials/jobs", response_class=HTMLResponse)
def jobs_list(request: Request, session: SessionDep):
    return templates.TemplateResponse(request, "partials/jobs_list.html", _jobs_context(session))


@app.post("/jobs/{job_id}/cancel", response_class=HTMLResponse)
def cancel_job(request: Request, session: SessionDep, job_id: int):
    if job := session.get(Job, job_id):
        jobs.cancel(session, job)
    return _jobs_response(request, session)


@app.post("/jobs/{job_id}/retry", response_class=HTMLResponse)
def retry_job(request: Request, session: SessionDep, job_id: int):
    if job := session.get(Job, job_id):
        jobs.retry(session, job)
    return _jobs_response(request, session)


def _jobs_response(request: Request, session: Session) -> Response:
    # na página da fila devolve a lista atualizada; nas outras, recarrega a página
    if request.headers.get("HX-Target") == "jobs":
        return templates.TemplateResponse(request, "partials/jobs_list.html", _jobs_context(session))
    return Response(headers={"HX-Refresh": "true"})


# ---------- worker ----------


@app.get("/partials/worker-status", response_class=HTMLResponse)
def worker_status(request: Request, session: SessionDep):
    """Indicador do worker: uma linha de heartbeat por pista (1 = mídia, 2 = IA)."""
    fresh = [
        hb for hb in session.exec(select(WorkerHeartbeat).order_by(WorkerHeartbeat.id))
        if (datetime.now() - hb.last_seen).total_seconds() < WORKER_TIMEOUT_S
    ]
    running = []
    for hb in fresh:
        job = session.get(Job, hb.current_job_id) if hb.current_job_id else None
        if job is not None:
            running.append((job, session.get(Video, job.video_id) if job.video_id else None))
    queued = session.exec(select(func.count()).select_from(Job).where(Job.status == JobStatus.queued)).one()
    return templates.TemplateResponse(
        request,
        "partials/worker_status.html",
        {"alive": bool(fresh), "running": running, "queued": queued},
    )
