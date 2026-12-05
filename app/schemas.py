"""Formatos de resposta da API JSON (`/api`), usada pelo frontend React do app público.

Os tipos TypeScript em `frontend/src/api.ts` espelham estes modelos.
"""

from datetime import date

from pydantic import BaseModel

from app.models import CarStatus, EventType


class Ref(BaseModel):
    id: int
    name: str


class Label(BaseModel):
    value: str
    label: str


class StatusCount(BaseModel):
    status: CarStatus
    label: str
    count: int


class Meta(BaseModel):
    total_cars: int
    total_events: int
    total_videos: int
    statuses: list[StatusCount]  # todos os status, na ordem do glossário, com a contagem
    event_types: list[Label]
    makes: list[str]
    years: list[int]  # anos que aparecem no catálogo, em ordem
    warehouses: list[Ref]
    channel_url: str


class CarCard(BaseModel):
    id: int
    name: str
    make: str | None
    model: str | None
    version: str | None
    year: int | None
    color: str | None
    nickname: str | None
    status: CarStatus
    warehouse: Ref | None
    events: int
    last_date: date | None
    image: str | None  # foto escolhida (/api/cars/<id>/photo) ou null


class VideoRef(BaseModel):
    youtube_id: str
    title: str
    url: str
    thumbnail: str | None
    published_at: date | None
    duration_s: int | None  # para a régua de citações no vídeo


class TimelineEvent(BaseModel):
    id: int
    date: date
    type: EventType
    description: str
    quote: str
    timestamp_s: int
    link: str  # vídeo no YouTube, no segundo da citação
    new_status: CarStatus | None
    warehouse: Ref | None
    people: list[Ref]
    video: VideoRef
    car: Ref | None = None  # preenchido nas listas que misturam carros (local, pessoa, últimas atualizações)
    car_image: str | None = None


class CarVideo(BaseModel):
    video: VideoRef
    events: int


class CarSummaryOut(BaseModel):
    text: str  # parágrafos separados por uma linha em branco
    ai: bool  # gerado pelo Claude (False = escrito ou editado à mão)
    events: int  # nº de atualizações em que se baseia
    last_date: date | None  # data da atualização mais recente que ele cobre


class CarDetail(CarCard):
    plate: str | None
    chassis: str | None
    notes: str | None
    state_as_of: date | None
    has_photo: bool
    aliases: list[str]
    summary: CarSummaryOut | None
    timeline: list[TimelineEvent]
    videos: list[CarVideo]


class WarehouseSummary(BaseModel):
    id: int | None  # None = carros sem local conhecido
    name: str
    notes: str | None
    cars: list[CarCard]


class WarehouseDetail(WarehouseSummary):
    arrivals: list[TimelineEvent]


class PersonSummary(BaseModel):
    id: int
    name: str
    role: str | None
    events: int


class PersonDetail(PersonSummary):
    notes: str | None
    timeline: list[TimelineEvent]
