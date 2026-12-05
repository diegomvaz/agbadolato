"""Tabelas das Fases 1 e 2."""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import NaiveDatetime
from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def now() -> datetime:
    return datetime.now()


class VideoStatus(StrEnum):
    discovered = "discovered"
    selected = "selected"
    downloading = "downloading"
    downloaded = "downloaded"
    transcribing = "transcribing"
    transcribed = "transcribed"
    analyzing = "analyzing"
    analyzed = "analyzed"
    reviewed = "reviewed"
    error = "error"


class JobType(StrEnum):
    sync = "sync"
    download = "download"
    transcribe = "transcribe"
    analyze = "analyze"  # fase 2
    summarize = "summarize"  # resumos dos carros desatualizados (sem vídeo)


class JobStatus(StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"
    canceled = "canceled"


ACTIVE_JOB_STATUSES = (JobStatus.queued, JobStatus.running)


class Video(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    youtube_id: str = Field(index=True, unique=True)
    title: str
    published_at: NaiveDatetime | None = Field(default=None, index=True)
    published_at_exact: bool = False
    duration_s: int | None = None
    thumbnail_url: str | None = None
    url: str
    source_tab: str = "videos"
    members_only: bool = False  # exclusivo para membros do canal (pago); só baixa com cookies de um membro
    status: VideoStatus = Field(default=VideoStatus.discovered, index=True)
    error: str | None = None
    created_at: NaiveDatetime = Field(default_factory=now)
    updated_at: NaiveDatetime = Field(default_factory=now)


class Transcript(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    video_id: int = Field(foreign_key="video.id", unique=True)
    model: str
    language: str
    language_probability: float | None = None
    compute_type: str | None = None
    audio_duration_s: float | None = None
    processing_s: float | None = None
    json_path: str
    txt_path: str
    srt_path: str
    text: str = ""
    created_at: NaiveDatetime = Field(default_factory=now)


class TranscriptSegment(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    transcript_id: int = Field(foreign_key="transcript.id", index=True)
    idx: int
    start: float
    end: float
    text: str


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    type: JobType
    video_id: int | None = Field(default=None, foreign_key="video.id", index=True)
    status: JobStatus = Field(default=JobStatus.queued, index=True)
    force: bool = False
    progress: float = 0.0
    message: str | None = None
    error: str | None = None
    cancel_requested: bool = False
    created_at: NaiveDatetime = Field(default_factory=now)
    started_at: NaiveDatetime | None = None
    finished_at: NaiveDatetime | None = None


class WorkerHeartbeat(SQLModel, table=True):
    id: int = Field(default=1, primary_key=True)
    last_seen: NaiveDatetime = Field(default_factory=now)
    current_job_id: int | None = None
    pid: int | None = None


# ---------- Fase 2: catálogo (só dados aprovados) ----------


class CarStatus(StrEnum):
    original = "original"
    restored = "restored"
    in_restoration = "in_restoration"
    restoration_queue = "restoration_queue"
    awaiting_documents = "awaiting_documents"
    stopped = "stopped"
    for_sale = "for_sale"
    sold = "sold"
    unknown = "unknown"


class EventType(StrEnum):
    maintenance = "maintenance"
    restoration = "restoration"
    problem = "problem"
    part_replacement = "part_replacement"
    warehouse_move = "warehouse_move"
    documentation = "documentation"
    acquisition = "acquisition"
    sale = "sale"
    note = "note"


class Warehouse(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    notes: str | None = None
    created_at: NaiveDatetime = Field(default_factory=now)


class Person(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    role: str | None = None
    notes: str | None = None
    created_at: NaiveDatetime = Field(default_factory=now)


class Car(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    make: str | None = None
    model: str | None = None
    version: str | None = None
    year: int | None = None
    color: str | None = None
    nickname: str | None = None
    plate: str | None = None
    chassis: str | None = None
    notes: str | None = None
    cover_photo: str | None = None
    # derivados dos eventos aprovados (catalog.recompute_car_state)
    status: CarStatus = Field(default=CarStatus.unknown, index=True)
    warehouse_id: int | None = Field(default=None, foreign_key="warehouse.id", index=True)
    state_as_of: date | None = None
    created_at: NaiveDatetime = Field(default_factory=now)
    updated_at: NaiveDatetime = Field(default_factory=now)


class CarPhoto(SQLModel, table=True):
    """Foto principal do carro (JPEG), guardada no banco para o app público, que não tem os vídeos."""

    car_id: int = Field(foreign_key="car.id", primary_key=True)
    content: bytes
    mime: str = "image/jpeg"
    source: str | None = None  # de onde veio, ex.: "frames/<youtube_id>_<t>.jpg"
    updated_at: NaiveDatetime = Field(default_factory=now)


class CarSummary(SQLModel, table=True):
    """Resumo do carro (crônica curta), gerado pelo Claude a partir das atualizações aprovadas (summarizer)."""

    car_id: int = Field(foreign_key="car.id", primary_key=True)
    text: str
    source_hash: str | None = None  # hash da ficha + atualizações usadas; diferente do atual = desatualizado
    events: int = 0  # nº de atualizações quando foi gerado (ou editado)
    last_event_date: date | None = None  # data da atualização mais recente que ele cobre
    edited: bool = False  # escrito ou editado à mão: a geração em lote não sobrescreve
    model: str | None = None
    prompt_version: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    generated_at: NaiveDatetime = Field(default_factory=now)
    updated_at: NaiveDatetime = Field(default_factory=now)


class CarAlias(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("car_id", "alias"),)

    id: int | None = Field(default=None, primary_key=True)
    car_id: int = Field(foreign_key="car.id", index=True)
    alias: str
    source_video_id: int | None = Field(default=None, foreign_key="video.id")


class CarEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    car_id: int = Field(foreign_key="car.id", index=True)
    video_id: int = Field(foreign_key="video.id", index=True)
    event_date: date = Field(index=True)  # data de publicação do vídeo
    timestamp_s: int
    type: EventType
    description: str
    quote: str
    confidence: float = 1.0
    new_status: CarStatus | None = None
    new_warehouse_id: int | None = Field(default=None, foreign_key="warehouse.id")
    suggestion_id: int | None = Field(default=None, foreign_key="suggestion.id")
    created_at: NaiveDatetime = Field(default_factory=now)


class CarEventPerson(SQLModel, table=True):
    event_id: int = Field(foreign_key="carevent.id", primary_key=True)
    person_id: int = Field(foreign_key="person.id", primary_key=True)


# ---------- Fase 2: IA (aguardando revisão) ----------


class SuggestionKind(StrEnum):
    new_car = "new_car"
    car_update = "car_update"
    alias = "alias"
    event = "event"
    new_warehouse = "new_warehouse"
    new_person = "new_person"


class SuggestionState(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    superseded = "superseded"


class Analysis(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    video_id: int = Field(foreign_key="video.id", index=True)
    model: str
    served_by_model: str | None = None  # difere de `model` quando o fallback atuou
    prompt_version: str
    effort: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    duration_s: float | None = None
    stop_reason: str | None = None
    json_path: str
    created_at: NaiveDatetime = Field(default_factory=now)


class Suggestion(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    analysis_id: int = Field(foreign_key="analysis.id", index=True)
    video_id: int = Field(foreign_key="video.id", index=True)
    kind: SuggestionKind
    group_key: str  # agrupa as sugestões do mesmo carro no vídeo ("new:1", "car:12")
    target_car_id: int | None = Field(default=None, foreign_key="car.id", index=True)
    target_suggestion_id: int | None = Field(default=None, foreign_key="suggestion.id", index=True)
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    timestamp_s: int | None = None
    quote: str | None = None
    confidence: float | None = None
    link_confidence: float | None = None
    link_reason: str | None = None
    state: SuggestionState = Field(default=SuggestionState.pending, index=True)
    result_id: int | None = None
    review_note: str | None = None
    reviewed_at: NaiveDatetime | None = None
    created_at: NaiveDatetime = Field(default_factory=now)
