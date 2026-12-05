"""Modelos de entrada e saída da API do admin (`/api/admin`). Os tipos em frontend/src/admin/api.ts espelham estes.

Datas e horas são locais (sem fuso), como no banco.
"""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app import schemas
from app.models import CarStatus, EventType, JobStatus, JobType, SuggestionKind, SuggestionState, VideoStatus


class Message(BaseModel):
    message: str


# ---------- vídeos e jobs ----------


class VideoBrief(BaseModel):
    youtube_id: str
    title: str


class JobOut(BaseModel):
    id: int
    type: JobType
    status: JobStatus
    force: bool
    progress: float
    message: str | None
    error: str | None
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    video: VideoBrief | None


class VideoRow(BaseModel):
    youtube_id: str
    title: str
    url: str
    thumbnail_url: str | None
    published_at: datetime | None
    published_at_exact: bool
    duration_s: int | None
    source_tab: str
    members_only: bool
    status: VideoStatus
    error: str | None
    job: JobOut | None  # job ativo (rodando tem prioridade sobre na fila)


class VideoList(BaseModel):
    videos: list[VideoRow]
    total: int
    page: int
    pages: int
    has_active: bool
    members_ok: bool
    counts: dict[str, int]  # vídeos por status (só com o filtro de membros)
    total_videos: int
    tabs: list[str]
    last_sync: datetime | None


class TranscriptInfo(BaseModel):
    model: str
    language: str
    audio_duration_s: float | None
    processing_s: float | None
    created_at: datetime


class Segment(BaseModel):
    start: float
    end: float
    text: str


class VideoDetail(BaseModel):
    video: VideoRow
    transcript: TranscriptInfo | None
    segments: list[Segment]
    jobs: list[JobOut]
    has_audio: bool
    members_ok: bool


class Ids(BaseModel):
    ids: list[str]


class Force(BaseModel):
    force: bool = False


class Estimate(BaseModel):
    n_selected: int
    n_videos: int
    minutes: float
    estimate: float
    based_on: int
    model: str
    effort: str


class JobsList(BaseModel):
    running: list[JobOut]
    queued: list[JobOut]
    recent: list[JobOut]


class WorkerOut(BaseModel):
    alive: bool
    running: list[JobOut]
    queued: int


class Status(BaseModel):
    """Polling do menu: vídeos aguardando revisão e o worker."""

    review_count: int
    worker: WorkerOut


# ---------- revisão ----------


class AnalysisOut(BaseModel):
    model: str
    served_by_model: str | None
    prompt_version: str
    effort: str
    cost_usd: float
    created_at: datetime


class ReviewQueueItem(BaseModel):
    video: VideoRow
    cars: int
    new: int
    low: int
    events: int
    cost_usd: float | None


class ReviewQueue(BaseModel):
    videos: list[ReviewQueueItem]
    total_cost: float
    n_analyses: int


class SuggestionOut(BaseModel):
    id: int
    kind: SuggestionKind
    state: SuggestionState
    payload: dict[str, Any]
    timestamp_s: int | None
    quote: str | None
    confidence: float | None
    link_confidence: float | None
    link_reason: str | None
    review_note: str | None


class GroupCar(BaseModel):
    id: int
    name: str
    status: CarStatus
    fields: dict[str, Any]  # make, model, version, year, color, nickname, plate
    aliases: list[str]


class GroupPending(BaseModel):
    id: int
    name: str
    video: VideoBrief | None
    video_date: datetime | None


class ReviewGroupOut(BaseModel):
    key: str
    title: str
    rejected: bool
    low_confidence: bool
    review_note: str | None
    car: GroupCar | None
    pending: GroupPending | None
    new_car: SuggestionOut | None
    update: SuggestionOut | None
    aliases: list[SuggestionOut]
    events: list[SuggestionOut]


class ReviewOptions(BaseModel):
    field_labels: dict[str, str]
    event_types: list[EventType]
    car_statuses: list[CarStatus]
    warehouses: list[str]
    low_confidence: float


class MentionOut(BaseModel):
    """Carro citado num texto da análise ("car:62" ou "pending:15"), para mostrar pelo nome."""

    kind: str  # "car" ou "pending"
    id: int
    name: str
    status: CarStatus | None
    warehouse: str | None
    image: str | None
    video_title: str | None
    video_date: datetime | None


class ReviewVideo(BaseModel):
    video: VideoRow
    analysis: AnalysisOut | None
    summary: str
    can_approve: bool
    groups: list[ReviewGroupOut]
    warehouses: list[SuggestionOut]
    people: list[SuggestionOut]
    options: ReviewOptions
    mentions: dict[str, MentionOut]  # códigos citados em link_reason e review_note


class LinkCar(BaseModel):
    id: int
    name: str


class LinkPending(BaseModel):
    id: int
    name: str
    video_title: str | None
    video_date: datetime | None


class LinkOptions(BaseModel):
    cars: list[LinkCar]
    pendings: list[LinkPending]


class SuggestionStateIn(BaseModel):
    state: SuggestionState


class GroupStateIn(BaseModel):
    group_key: str
    state: SuggestionState


class LinkIn(BaseModel):
    group_key: str
    target: str  # "car:N", "pending:N" ou "new"


class SuggestionEdit(BaseModel):
    """Edição de um campo da sugestão. Só os campos enviados mudam; string vazia vira null."""

    make: str | None = None
    model: str | None = None
    version: str | None = None
    year: int | None = None
    color: str | None = None
    nickname: str | None = None
    plate: str | None = None
    type: EventType | None = None
    description: str | None = None
    new_status: CarStatus | None = None
    new_warehouse: str | None = None
    name: str | None = None
    role: str | None = None
    people: list[str] | None = None


class ApproveOut(BaseModel):
    message: str
    next: str | None  # youtube_id do próximo vídeo da fila


class NextOut(BaseModel):
    youtube_id: str | None


# ---------- catálogo ----------


class AliasOut(BaseModel):
    id: int
    alias: str


class AdminSummary(BaseModel):
    """O resumo do carro como o admin vê: texto e se está em dia com a ficha e as atualizações."""

    text: str | None  # None = ainda não gerado
    edited: bool  # escrito ou editado à mão (não entra na geração em lote)
    stale: bool  # falta ou está desatualizado
    events: int  # atualizações cobertas pelo texto
    current_events: int  # atualizações que o carro tem hoje
    model: str | None
    cost_usd: float
    generated_at: datetime | None
    updated_at: datetime | None


class AdminCar(BaseModel):
    car: schemas.CarDetail
    image: str | None  # foto escolhida ou, sem ela, a miniatura do vídeo mais recente
    cover_photo: str | None
    alias_items: list[AliasOut]
    summary: AdminSummary


class SummariesStatus(BaseModel):
    """Resumos pendentes, para o aviso na lista de carros."""

    pending: int  # faltam ou estão desatualizados, e entram na geração em lote
    missing: int  # dos pendentes, os que ainda não têm resumo
    edited_stale: int  # editados à mão que ficaram desatualizados (não entram no lote)
    stale_ids: list[int]  # todos os desatualizados, inclusive os editados
    estimated_cost_usd: float
    job: JobOut | None  # geração em lote na fila ou rodando


class SummaryIn(BaseModel):
    text: str


class CarFields(BaseModel):
    make: str | None = None
    model: str | None = None
    version: str | None = None
    year: int | None = None
    color: str | None = None
    nickname: str | None = None
    plate: str | None = None
    chassis: str | None = None
    notes: str | None = None


class Created(BaseModel):
    id: int
    message: str


class AliasIn(BaseModel):
    alias: str = Field(min_length=1)


class MergeIn(BaseModel):
    other_id: int


class FrameGroupOut(BaseModel):
    event_id: int
    date: date
    type: EventType
    description: str
    video: VideoBrief
    available: bool  # o vídeo ou algum frame está no disco
    frames: list[str]  # nomes "<youtube_id>_<t>.jpg"
    times: list[int]


class MoveIn(BaseModel):
    car_id: int  # carro de destino


class CoverIn(BaseModel):
    frame: str | None = None  # None remove a foto


class WarehouseIn(BaseModel):
    name: str
    notes: str | None = None


class PersonIn(BaseModel):
    name: str
    role: str | None = None
    notes: str | None = None


# ---------- backup ----------


class BackupFile(BaseModel):
    name: str
    size_mb: float
    modified: datetime


class BackupList(BaseModel):
    database: str
    is_postgres: bool
    folder: str
    backups: list[BackupFile]


class BackupCreated(BaseModel):
    created: str
    message: str
