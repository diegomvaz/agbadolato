"""Rótulos em pt-BR, cores e filtros de formatação dos templates."""

from datetime import datetime

from jinja2 import Environment

from app.models import CarStatus, EventType, JobStatus, JobType, VideoStatus

VIDEO_STATUS_LABELS = {
    VideoStatus.discovered: "Descoberto",
    VideoStatus.selected: "Selecionado",
    VideoStatus.downloading: "Baixando",
    VideoStatus.downloaded: "Baixado",
    VideoStatus.transcribing: "Transcrevendo",
    VideoStatus.transcribed: "Transcrito",
    VideoStatus.analyzing: "Analisando",
    VideoStatus.analyzed: "Aguardando revisão",
    VideoStatus.reviewed: "Revisado",
    VideoStatus.error: "Erro",
}

VIDEO_STATUS_COLORS = {
    VideoStatus.discovered: "bg-stone-200 text-stone-700",
    VideoStatus.selected: "bg-sky-100 text-sky-800",
    VideoStatus.downloading: "bg-amber-100 text-amber-800",
    VideoStatus.downloaded: "bg-indigo-100 text-indigo-800",
    VideoStatus.transcribing: "bg-amber-100 text-amber-800",
    VideoStatus.transcribed: "bg-emerald-100 text-emerald-800",
    VideoStatus.analyzing: "bg-amber-100 text-amber-800",
    VideoStatus.analyzed: "bg-violet-100 text-violet-800",
    VideoStatus.reviewed: "bg-teal-100 text-teal-800",
    VideoStatus.error: "bg-red-100 text-red-800",
}

CAR_STATUS_LABELS = {
    CarStatus.original: "Original",
    CarStatus.restored: "Restaurado",
    CarStatus.in_restoration: "Em restauração",
    CarStatus.restoration_queue: "Fila de restauração",
    CarStatus.awaiting_documents: "Aguardando documentação",
    CarStatus.stopped: "Parado",
    CarStatus.for_sale: "À venda",
    CarStatus.sold: "Vendido",
    CarStatus.unknown: "Desconhecido",
}

CAR_STATUS_COLORS = {
    CarStatus.original: "bg-sky-100 text-sky-800",
    CarStatus.restored: "bg-emerald-100 text-emerald-800",
    CarStatus.in_restoration: "bg-amber-100 text-amber-800",
    CarStatus.restoration_queue: "bg-orange-100 text-orange-800",
    CarStatus.awaiting_documents: "bg-violet-100 text-violet-800",
    CarStatus.stopped: "bg-stone-200 text-stone-700",
    CarStatus.for_sale: "bg-lime-100 text-lime-800",
    CarStatus.sold: "bg-stone-300 text-stone-600",
    CarStatus.unknown: "bg-stone-100 text-stone-500",
}

EVENT_TYPE_LABELS = {
    EventType.maintenance: "Manutenção",
    EventType.restoration: "Restauração",
    EventType.problem: "Problema",
    EventType.part_replacement: "Troca de peça",
    EventType.warehouse_move: "Mudança de galpão",
    EventType.documentation: "Documentação",
    EventType.acquisition: "Compra/chegada",
    EventType.sale: "Venda/saída",
    EventType.note: "Observação",
}

JOB_TYPE_LABELS = {
    JobType.sync: "Sincronização",
    JobType.download: "Download",
    JobType.transcribe: "Transcrição",
    JobType.analyze: "Análise",
}

JOB_STATUS_LABELS = {
    JobStatus.queued: "Na fila",
    JobStatus.running: "Executando",
    JobStatus.done: "Concluído",
    JobStatus.failed: "Falhou",
    JobStatus.canceled: "Cancelado",
}

JOB_STATUS_COLORS = {
    JobStatus.queued: "bg-sky-100 text-sky-800",
    JobStatus.running: "bg-amber-100 text-amber-800",
    JobStatus.done: "bg-emerald-100 text-emerald-800",
    JobStatus.failed: "bg-red-100 text-red-800",
    JobStatus.canceled: "bg-stone-200 text-stone-700",
}

TAB_LABELS = {"videos": "Vídeos", "streams": "Lives", "shorts": "Shorts"}


def fmt_duration(seconds: float | None) -> str:
    """mm:ss, ou h:mm:ss a partir de 1 hora."""
    if seconds is None:
        return "—"
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_date(value: datetime | None) -> str:
    return value.strftime("%d/%m/%Y") if value else "—"


def fmt_datetime(value: datetime | None) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else "—"


def fmt_elapsed(start: datetime | None, end: datetime | None = None) -> str:
    if start is None:
        return "—"
    return fmt_duration(((end or datetime.now()) - start).total_seconds())


def register(env: Environment) -> None:
    env.filters.update(duration=fmt_duration, date=fmt_date, datetime=fmt_datetime)
    env.globals.update(
        VIDEO_STATUS_LABELS=VIDEO_STATUS_LABELS,
        VIDEO_STATUS_COLORS=VIDEO_STATUS_COLORS,
        JOB_TYPE_LABELS=JOB_TYPE_LABELS,
        JOB_STATUS_LABELS=JOB_STATUS_LABELS,
        JOB_STATUS_COLORS=JOB_STATUS_COLORS,
        TAB_LABELS=TAB_LABELS,
        CAR_STATUS_LABELS=CAR_STATUS_LABELS,
        CAR_STATUS_COLORS=CAR_STATUS_COLORS,
        EVENT_TYPE_LABELS=EVENT_TYPE_LABELS,
        elapsed=fmt_elapsed,
    )
