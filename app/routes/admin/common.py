"""Peças comuns da API do admin: sessão, erros e conversões dos modelos para os schemas."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlmodel import Session

from app import admin_schemas as s
from app.config import get_settings
from app.db import get_session
from app.models import Job, Suggestion, Video
from app.services import admin_views, catalog

SessionDep = Annotated[Session, Depends(get_session)]


def not_found(what: str = "Não encontrado.") -> HTTPException:
    return HTTPException(404, what)


def conflict(message: str) -> HTTPException:
    """Ação impossível no estado atual (a mensagem vai para a tela)."""
    return HTTPException(409, message)


@contextmanager
def review_errors() -> Iterator[None]:
    """Converte `ReviewError` (mensagem para o usuário) em 409."""
    try:
        yield
    except catalog.ReviewError as e:
        raise conflict(str(e)) from e


def video_or_404(session: Session, youtube_id: str) -> Video:
    video = admin_views.get_video(session, youtube_id)
    if video is None:
        raise not_found("Vídeo não encontrado.")
    return video


def members_ok() -> bool:
    return bool(get_settings().ytdlp_cookies_browser)


def job_out(job: Job, videos: dict[int, Video] | None = None, session: Session | None = None) -> s.JobOut:
    video = None
    if job.video_id:
        video = (videos or {}).get(job.video_id) or (session.get(Video, job.video_id) if session else None)
    return s.JobOut(
        id=job.id,
        type=job.type,
        status=job.status,
        force=job.force,
        progress=job.progress,
        message=job.message,
        error=job.error,
        cancel_requested=job.cancel_requested,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        video=s.VideoBrief(youtube_id=video.youtube_id, title=video.title) if video else None,
    )


def video_row(video: Video, job: Job | None = None) -> s.VideoRow:
    return s.VideoRow(
        youtube_id=video.youtube_id,
        title=video.title,
        url=video.url,
        thumbnail_url=video.thumbnail_url,
        published_at=video.published_at,
        published_at_exact=video.published_at_exact,
        duration_s=video.duration_s,
        source_tab=video.source_tab,
        members_only=video.members_only,
        status=video.status,
        error=video.error,
        job=job_out(job, {video.id: video}) if job else None,
    )


def suggestion_out(sg: Suggestion) -> s.SuggestionOut:
    return s.SuggestionOut(
        id=sg.id,
        kind=sg.kind,
        state=sg.state,
        payload=sg.payload,
        timestamp_s=sg.timestamp_s,
        quote=sg.quote,
        confidence=sg.confidence,
        link_confidence=sg.link_confidence,
        link_reason=sg.link_reason,
        review_note=sg.review_note,
    )
