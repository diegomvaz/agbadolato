"""Fila de jobs e execução dos passos (compartilhado por web, CLI e worker)."""

import errno
import re

import anthropic
from sqlmodel import Session, select

from app.config import get_settings
from app.models import ACTIVE_JOB_STATUSES, Analysis, Job, JobStatus, JobType, Transcript, Video, VideoStatus, now
from app.services import CancelFn, JobCanceled, ProgressFn, downloader, extractor, summarizer, transcriber, youtube
from app.services.claude import MissingApiKey

# ordem do pipeline: um passo pulado (arquivo já existia) nunca faz o vídeo voltar de status
PIPELINE_ORDER = [
    VideoStatus.discovered,
    VideoStatus.selected,
    VideoStatus.downloading,
    VideoStatus.downloaded,
    VideoStatus.transcribing,
    VideoStatus.transcribed,
    VideoStatus.analyzing,
    VideoStatus.analyzed,
    VideoStatus.reviewed,
]

# status do vídeo antes de cada passo; usado ao cancelar ou recuperar um job interrompido
STATUS_BEFORE = {
    JobType.download: VideoStatus.selected,
    JobType.transcribe: VideoStatus.downloaded,
    JobType.analyze: VideoStatus.transcribed,
}
STATUS_DURING = {
    JobType.download: VideoStatus.downloading,
    JobType.transcribe: VideoStatus.transcribing,
    JobType.analyze: VideoStatus.analyzing,
}
STATUS_AFTER = {
    JobType.download: VideoStatus.downloaded,
    JobType.transcribe: VideoStatus.transcribed,
    JobType.analyze: VideoStatus.analyzed,
}


def active_job(session: Session, job_type: JobType, video: Video | None) -> Job | None:
    return session.exec(
        select(Job).where(
            Job.type == job_type,
            Job.video_id == (video.id if video else None),
            Job.status.in_(ACTIVE_JOB_STATUSES),
        )
    ).first()


def enqueue(session: Session, job_type: JobType, video: Video | None = None, force: bool = False) -> Job:
    """Coloca um job na fila. Se já existir um igual ativo, devolve o existente."""
    if existing := active_job(session, job_type, video):
        return existing
    job = Job(type=job_type, video_id=video.id if video else None, force=force)
    if video is not None:
        if job_type == JobType.download and video.status in (VideoStatus.discovered, VideoStatus.error):
            video.status = VideoStatus.selected
        video.error = None
        video.updated_at = now()
        session.add(video)
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def can_download(video: Video) -> bool:
    """Vídeo só para membros só baixa com os cookies de uma conta de membro (YTDLP_COOKIES_BROWSER)."""
    return not video.members_only or bool(get_settings().ytdlp_cookies_browser)


MEMBERS_ONLY_MESSAGE = (
    "Vídeo exclusivo para membros do canal. Para baixar, configure YTDLP_COOKIES_BROWSER no .env "
    "com o navegador em que você está logado numa conta que é membro."
)


def process_videos(session: Session, youtube_ids: list[str], force: bool = False) -> tuple[int, int]:
    """'Processar': marca como selecionado e enfileira o download (transcrição e análise vêm em seguida).

    Devolve (enfileirados, pulados por serem só para membros).
    """
    videos = session.exec(select(Video).where(Video.youtube_id.in_(youtube_ids))).all()
    queued = skipped = 0
    for video in videos:
        if not can_download(video):
            skipped += 1
            continue
        enqueue(session, JobType.download, video, force)
        queued += 1
    return queued, skipped


def transcribed_videos(session: Session, youtube_ids: list[str]) -> list[Video]:
    """Os vídeos da lista que já têm transcrição (os únicos que podem ser analisados)."""
    return session.exec(
        select(Video)
        .join(Transcript, Transcript.video_id == Video.id)
        .where(Video.youtube_id.in_(youtube_ids))
        .order_by(Video.published_at.nulls_last())
    ).all()


def analyze_videos(session: Session, youtube_ids: list[str]) -> int:
    """'Analisar selecionados': enfileira a análise dos vídeos transcritos ainda não analisados."""
    count = 0
    for video in transcribed_videos(session, youtube_ids):
        if video.status in (VideoStatus.analyzed, VideoStatus.reviewed):
            continue  # reanalisar é uma ação explícita na página do vídeo
        enqueue(session, JobType.analyze, video)
        count += 1
    return count


def enqueue_next_step(session: Session, job: Job, video: Video) -> None:
    """Pipeline: download → transcrição → análise (se ANALYZE_AFTER_TRANSCRIBE)."""
    if job.type == JobType.download:
        enqueue(session, JobType.transcribe, video, job.force)
    elif job.type == JobType.transcribe and get_settings().analyze_after_transcribe:
        already = session.exec(select(Analysis.id).where(Analysis.video_id == video.id)).first()
        if already is None:
            enqueue(session, JobType.analyze, video)


DEFAULT_COST_PER_MINUTE = 0.29 / 33  # medido no marco 2 (vídeo de 33 min, effort medium)


def analysis_cost_per_minute(session: Session) -> tuple[float, int]:
    """Custo médio por minuto de vídeo nas análises já feitas (ou o padrão medido), e quantas foram usadas."""
    rows = session.exec(
        select(Analysis.cost_usd, Video.duration_s).join(Video, Video.id == Analysis.video_id)
        .where(Analysis.effort == get_settings().claude_effort)
    ).all()
    minutes = sum((d or 0) for _, d in rows) / 60
    if len(rows) < 3 or minutes <= 0:
        return DEFAULT_COST_PER_MINUTE, len(rows)
    return sum(c for c, _ in rows) / minutes, len(rows)


def cancel(session: Session, job: Job) -> None:
    if job.status == JobStatus.queued:
        job.status = JobStatus.canceled
        job.finished_at = now()
    elif job.status == JobStatus.running:
        job.cancel_requested = True
    session.add(job)
    session.commit()


def retry(session: Session, job: Job) -> Job:
    video = session.get(Video, job.video_id) if job.video_id else None
    return enqueue(session, job.type, video, job.force)


ANSI_CODES = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")  # cores do terminal que o yt-dlp põe nas mensagens


def friendly_error(exc: BaseException) -> str:
    """Traduz erros conhecidos em mensagens para a interface."""
    if isinstance(exc, MissingApiKey):
        return "ANTHROPIC_API_KEY não está preenchida no .env. Crie a chave em console.anthropic.com."
    if isinstance(exc, anthropic.AuthenticationError):
        return "Chave da API do Claude inválida. Confira ANTHROPIC_API_KEY no .env."
    if isinstance(exc, anthropic.RateLimitError):
        return "Limite de uso da API do Claude atingido. Tente de novo mais tarde."
    if isinstance(exc, anthropic.APIConnectionError):
        return "Sem conexão com a API do Claude. Confira a internet e tente de novo."
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code == 402 or "credit" in str(exc).lower():
            return "Sem créditos na conta da API do Claude. Adicione créditos em console.anthropic.com."
        return f"Erro da API do Claude ({exc.status_code}): {exc.message}"[:1000]
    if youtube.is_members_only_error(exc):
        return MEMBERS_ONLY_MESSAGE
    msg = ANSI_CODES.sub("", str(exc))
    low = msg.lower()
    if "sign in to confirm" in low or "http error 403" in low:
        return (
            "O YouTube bloqueou o download. Configure YTDLP_COOKIES_BROWSER no .env e atualize "
            "o yt-dlp (uv lock --upgrade-package yt-dlp && uv sync)."
        )
    if any(
        k in low
        for k in ("private video", "video unavailable", "members-only", "join this channel", "has been removed")
    ):
        return "Vídeo indisponível no YouTube (privado, removido ou só para membros)."
    if any(k in low for k in ("cudnn", "cublas", "cuda")):
        return f"Falha ao usar a GPU. Rode `uv run python -m app.cli doctor`. Detalhe: {msg[:300]}"
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return "Sem espaço em disco em MEDIA_DIR."
    return msg[:1000] or exc.__class__.__name__


def _set_status(session: Session, video: Video, status: VideoStatus, error: str | None = None) -> None:
    video.status = status
    video.error = error
    video.updated_at = now()
    session.add(video)
    session.commit()


def run_step(
    session: Session,
    job_type: JobType,
    video: Video | None,
    force: bool = False,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> str:
    """Executa um passo atualizando o status do vídeo. Devolve um resumo para o job."""
    if job_type == JobType.sync:
        return youtube.sync_channel(session, on_progress).summary()
    if job_type == JobType.summarize:
        return summarizer.generate_stale(session, None, on_progress, should_cancel).summary()
    if video is None:
        raise ValueError(f"O job '{job_type}' exige um vídeo.")
    if job_type not in STATUS_DURING:
        raise ValueError(f"Tipo de job não suportado: {job_type}")

    original = video.status
    if original in STATUS_DURING.values():  # retomado após interrupção
        original = STATUS_BEFORE[job_type]
    _set_status(session, video, STATUS_DURING[job_type])
    try:
        if job_type == JobType.download:
            info = downloader.download(video.youtube_id, force, on_progress, should_cancel)
            if info:
                youtube.apply_metadata(video, info)
            summary = "Download concluído"
        elif job_type == JobType.transcribe:
            transcript = transcriber.transcribe(session, video, force, on_progress, should_cancel)
            summary = f"Transcrição concluída ({transcript.processing_s or 0:.0f} s de processamento)"
        else:
            analysis = extractor.analyze(session, video, force, on_progress, should_cancel)
            summary = f"Análise concluída (US$ {analysis.cost_usd:.3f}, {analysis.duration_s or 0:.0f} s)"
    except JobCanceled:
        session.rollback()
        _set_status(session, video, original)
        raise
    except Exception as e:  # Ctrl+C não marca erro: o worker retoma o job depois
        session.rollback()
        if job_type == JobType.download and youtube.is_members_only_error(e):
            # não é falha do app: marca como só para membros e volta a "descoberto"
            video.members_only = True
            _set_status(session, video, VideoStatus.discovered)
        else:
            _set_status(session, video, VideoStatus.error, friendly_error(e))
        raise
    after = STATUS_AFTER[job_type]
    if not force and original in PIPELINE_ORDER and PIPELINE_ORDER.index(original) > PIPELINE_ORDER.index(after):
        after = original  # ex.: baixar de novo (pulado) um vídeo já revisado continua "revisado"
    _set_status(session, video, after)
    return summary
