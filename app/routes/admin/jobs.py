"""Fila de jobs, status do worker e contador do menu."""

from fastapi import APIRouter

from app import admin_schemas as s
from app import jobs
from app.models import Job
from app.routes.admin.common import SessionDep, job_out, not_found
from app.services import admin_views

router = APIRouter(tags=["admin: fila"])


@router.get("/status", response_model=s.Status)
def status(session: SessionDep):
    """Polling do menu (a cada poucos segundos): vídeos aguardando revisão e o worker."""
    w = admin_views.worker_status(session)
    videos = admin_views.videos_of(session, w.running)
    return s.Status(
        review_count=admin_views.review_count(session),
        worker=s.WorkerOut(alive=w.alive, running=[job_out(j, videos) for j in w.running], queued=w.queued),
    )


@router.get("/jobs", response_model=s.JobsList)
def list_jobs(session: SessionDep):
    o = admin_views.jobs_overview(session)
    return s.JobsList(
        running=[job_out(j, o.videos) for j in o.running],
        queued=[job_out(j, o.videos) for j in o.queued],
        recent=[job_out(j, o.videos) for j in o.recent],
    )


@router.post("/jobs/{job_id}/cancel", response_model=s.Message)
def cancel(session: SessionDep, job_id: int):
    job = session.get(Job, job_id)
    if job is None:
        raise not_found("Job não encontrado.")
    jobs.cancel(session, job)
    return s.Message(message="Cancelamento pedido." if job.cancel_requested else "Job cancelado.")


@router.post("/jobs/{job_id}/retry", response_model=s.Message)
def retry(session: SessionDep, job_id: int):
    job = session.get(Job, job_id)
    if job is None:
        raise not_found("Job não encontrado.")
    jobs.retry(session, job)
    return s.Message(message="Job colocado na fila de novo.")
