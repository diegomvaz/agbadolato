"""Fila de jobs e indicador do worker."""

from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response
from sqlmodel import Session, func, select

from app import jobs
from app.models import Job, JobStatus, Video, WorkerHeartbeat
from app.web import SessionDep, templates

router = APIRouter()

WORKER_TIMEOUT_S = 15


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


@router.get("/jobs", response_class=HTMLResponse)
def jobs_page(request: Request, session: SessionDep):
    return templates.TemplateResponse(request, "jobs.html", {"active_nav": "jobs", **_jobs_context(session)})


@router.get("/partials/jobs", response_class=HTMLResponse)
def jobs_list(request: Request, session: SessionDep):
    return templates.TemplateResponse(request, "partials/jobs_list.html", _jobs_context(session))


@router.post("/jobs/{job_id}/cancel", response_class=HTMLResponse)
def cancel_job(request: Request, session: SessionDep, job_id: int):
    if job := session.get(Job, job_id):
        jobs.cancel(session, job)
    return _jobs_response(request, session)


@router.post("/jobs/{job_id}/retry", response_class=HTMLResponse)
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


@router.get("/partials/worker-status", response_class=HTMLResponse)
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
