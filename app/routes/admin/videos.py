"""Vídeos do canal: lista, processamento, estimativa de custo e página do vídeo com a transcrição."""

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from sqlmodel import select

from app import admin_schemas as s
from app import jobs
from app.config import get_settings
from app.models import JobType, Transcript, TranscriptSegment, VideoStatus
from app.routes.admin.common import SessionDep, conflict, job_out, members_ok, not_found, video_or_404, video_row
from app.services import admin_views, paths

router = APIRouter(tags=["admin: vídeos"])


@router.get("/videos", response_model=s.VideoList)
def list_videos(
    session: SessionDep,
    status: Annotated[list[str], Query()] = [],  # noqa: B006
    q: str = "",
    date_from: str = "",
    date_to: str = "",
    tab: str = "",
    members: str = "",
    page: int = 1,
):
    filters = admin_views.VideoFilters(status, q.strip(), date_from, date_to, tab, members)
    result = admin_views.search_videos(session, filters, page)
    active = admin_views.active_jobs_by_video(session)
    counts = admin_views.video_status_counts(session, members)
    return s.VideoList(
        videos=[video_row(v, active.get(v.id)) for v in result.videos],
        total=result.total,
        page=result.page,
        pages=result.pages,
        has_active=admin_views.has_active_jobs(session),
        members_ok=members_ok(),
        counts=counts,
        total_videos=sum(counts.values()),
        tabs=admin_views.video_tabs(session),
        last_sync=admin_views.last_sync(session),
    )


@router.post("/sync", response_model=s.Message)
def sync(session: SessionDep):
    jobs.enqueue(session, JobType.sync)
    return s.Message(message="Sincronização do canal colocada na fila.")


@router.post("/videos/process", response_model=s.Message)
def process_videos(session: SessionDep, body: s.Ids):
    if not body.ids:
        raise conflict("Nenhum vídeo selecionado.")
    count, skipped = jobs.process_videos(session, body.ids)
    steps = "baixar, transcrever e analisar" if get_settings().analyze_after_transcribe else "baixar e transcrever"
    message = f"{count} vídeo(s) na fila para {steps}."
    if skipped:
        message += f" {skipped} pulado(s) por ser(em) exclusivo(s) para membros."
    return s.Message(message=message)


@router.post("/videos/analyze/estimate", response_model=s.Estimate)
def analyze_estimate(session: SessionDep, body: s.Ids):
    """Estimativa de custo de "Analisar selecionados" (só os transcritos ainda não analisados contam)."""
    videos = [
        v
        for v in jobs.transcribed_videos(session, body.ids)
        if v.status not in (VideoStatus.analyzed, VideoStatus.reviewed)
    ]
    per_minute, based_on = jobs.analysis_cost_per_minute(session)
    minutes = sum((v.duration_s or 0) for v in videos) / 60
    settings = get_settings()
    return s.Estimate(
        n_selected=len(body.ids),
        n_videos=len(videos),
        minutes=minutes,
        estimate=minutes * per_minute,
        based_on=based_on,
        model=settings.claude_model,
        effort=settings.claude_effort,
    )


@router.post("/videos/analyze", response_model=s.Message)
def analyze_selected(session: SessionDep, body: s.Ids):
    count = jobs.analyze_videos(session, body.ids)
    if not count:
        raise conflict("Nenhum dos vídeos selecionados está transcrito e pendente de análise.")
    return s.Message(message=f"{count} vídeo(s) na fila de análise.")


@router.get("/videos/{youtube_id}", response_model=s.VideoDetail)
def video_detail(session: SessionDep, youtube_id: str):
    video = video_or_404(session, youtube_id)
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
    video_jobs = admin_views.video_jobs(session, video)
    videos = {video.id: video}
    return s.VideoDetail(
        video=video_row(video, admin_views.current_job(video_jobs)),
        transcript=(
            s.TranscriptInfo(
                model=transcript.model,
                language=transcript.language,
                audio_duration_s=transcript.audio_duration_s,
                processing_s=transcript.processing_s,
                created_at=transcript.created_at,
            )
            if transcript
            else None
        ),
        segments=[s.Segment(start=x.start, end=x.end, text=x.text) for x in segments],
        jobs=[job_out(j, videos) for j in video_jobs],
        has_audio=paths.audio_path(youtube_id).exists(),
        members_ok=members_ok(),
    )


@router.post("/videos/{youtube_id}/download", response_model=s.Message)
def download(session: SessionDep, youtube_id: str, body: s.Force | None = None):
    video = video_or_404(session, youtube_id)
    if not jobs.can_download(video):
        raise conflict(jobs.MEMBERS_ONLY_MESSAGE)
    jobs.enqueue(session, JobType.download, video, bool(body and body.force))
    return s.Message(message=f"“{video.title}” na fila.")


@router.post("/videos/{youtube_id}/transcribe", response_model=s.Message)
def transcribe(session: SessionDep, youtube_id: str, body: s.Force | None = None):
    video = video_or_404(session, youtube_id)
    if not paths.audio_path(youtube_id).exists():
        raise conflict("O áudio ainda não foi baixado. Baixe o vídeo antes de transcrever.")
    jobs.enqueue(session, JobType.transcribe, video, bool(body and body.force))
    return s.Message(message="Transcrição na fila.")


@router.post("/videos/{youtube_id}/analyze", response_model=s.Message)
def analyze(session: SessionDep, youtube_id: str, body: s.Force | None = None):
    video = video_or_404(session, youtube_id)
    if session.exec(select(Transcript.id).where(Transcript.video_id == video.id)).first() is None:
        raise conflict("O vídeo ainda não foi transcrito.")
    if video.status == VideoStatus.reviewed:
        raise conflict("Este vídeo já foi revisado; a reanálise duplicaria eventos no catálogo.")
    jobs.enqueue(session, JobType.analyze, video, bool(body and body.force))
    return s.Message(message="Análise na fila.")


@router.get("/videos/{youtube_id}/transcript.{fmt}")
def transcript_file(youtube_id: str, fmt: str):
    if fmt not in ("txt", "srt", "json"):
        raise not_found()
    path = paths.video_dir(youtube_id) / f"transcript.{fmt}"
    if not path.exists():
        raise not_found("Arquivo da transcrição não encontrado.")
    return FileResponse(path, filename=f"{youtube_id}.{fmt}")
