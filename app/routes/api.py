"""API JSON somente leitura do catálogo (`/api`), consumida pelo frontend React do app público.

É a única coisa registrada no app público (PUBLIC_MODE). O admin também a inclui: o painel React
do admin lê o catálogo por ela, e o `npm run dev` do site público usa o admin local como backend.
"""

from collections import defaultdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlmodel import Session, func, select

from app import labels, schemas
from app.config import get_settings
from app.db import get_session
from app.models import Car, CarAlias, CarEvent, CarPhoto, CarStatus, CarSummary, EventType, Person, Video, Warehouse
from app.services import catalog_views as views

router = APIRouter(prefix="/api", tags=["catálogo"])

# a sessão do banco vem direto de app.db (o app público não carrega as rotas do admin)
SessionDep = Annotated[Session, Depends(get_session)]


# ---------- conversões ----------


def _video(v: Video) -> schemas.VideoRef:
    return schemas.VideoRef(
        youtube_id=v.youtube_id,
        title=v.title,
        url=v.url,
        thumbnail=v.thumbnail_url,
        published_at=v.published_at.date() if v.published_at else None,
        duration_s=v.duration_s,
    )


def _cards(session: Session, cars: list[Car]) -> list[schemas.CarCard]:
    return [_card(r) for r in views.car_rows(session, cars)]


def _card(r: views.CarRow) -> schemas.CarCard:
    c = r.car
    return schemas.CarCard(
        id=c.id,
        name=r.name,
        make=c.make,
        model=c.model,
        version=c.version,
        year=c.year,
        color=c.color,
        nickname=c.nickname,
        status=c.status,
        warehouse=schemas.Ref(id=c.warehouse_id, name=r.warehouse) if c.warehouse_id and r.warehouse else None,
        events=r.events,
        last_date=r.last_date,
        image=r.photo,  # só a foto escolhida; sem ela, o frontend mostra uma ilustração
    )


def _summary(summary: CarSummary | None) -> schemas.CarSummaryOut | None:
    if summary is None or not summary.text.strip():
        return None
    return schemas.CarSummaryOut(
        text=summary.text, ai=not summary.edited, events=summary.events, last_date=summary.last_event_date
    )


def _timeline(session: Session, events: list[CarEvent], with_car: bool = False) -> list[schemas.TimelineEvent]:
    return _timeline_items(session, views.timeline(session, events, with_car=with_car), with_car)


def _timeline_items(session: Session, items: list[views.TimelineItem], with_car: bool) -> list[schemas.TimelineEvent]:
    images = {}
    if with_car:
        images = {r.car.id: r.photo for r in views.car_rows(session, [i.car for i in items if i.car])}
    return [
        schemas.TimelineEvent(
            id=i.event.id,
            date=i.event.event_date,
            type=i.event.type,
            description=i.event.description,
            quote=i.event.quote,
            timestamp_s=i.event.timestamp_s,
            link=f"{i.video.url}{'&' if '?' in i.video.url else '?'}t={i.event.timestamp_s}s",
            new_status=i.event.new_status,
            warehouse=(
                schemas.Ref(id=i.event.new_warehouse_id, name=i.warehouse)
                if i.event.new_warehouse_id and i.warehouse
                else None
            ),
            people=[schemas.Ref(id=p.id, name=p.name) for p in i.people],
            video=_video(i.video),
            car=schemas.Ref(id=i.car.id, name=i.car_name) if i.car else None,
            car_image=images.get(i.car.id) if i.car else None,
        )
        for i in items
    ]


# ---------- rotas ----------


@router.get("/health")
def health(session: SessionDep) -> dict:
    session.exec(select(func.count()).select_from(Car)).one()
    return {"ok": True}


@router.get("/meta", response_model=schemas.Meta)
def meta(session: SessionDep):
    counts = views.status_counts(session)
    return schemas.Meta(
        total_cars=sum(counts.values()),
        total_events=session.exec(select(func.count()).select_from(CarEvent)).one(),
        total_videos=session.exec(select(func.count(func.distinct(CarEvent.video_id)))).one(),
        statuses=[
            schemas.StatusCount(status=s, label=labels.CAR_STATUS_LABELS[s], count=counts.get(s.value, 0))
            for s in CarStatus
        ],
        event_types=[schemas.Label(value=t.value, label=labels.EVENT_TYPE_LABELS[t]) for t in EventType],
        makes=sorted({m for m in session.exec(select(Car.make)) if m}),
        years=sorted({y for y in session.exec(select(Car.year)) if y}),
        warehouses=[schemas.Ref(id=w.id, name=w.name) for w in session.exec(select(Warehouse).order_by(Warehouse.name))],
        channel_url=get_settings().channel_url,
    )


@router.get("/cars", response_model=list[schemas.CarCard])
def cars(session: SessionDep, q: str = "", status: str = "", warehouse: str = "", make: str = "", year: str = ""):
    return _cards(session, views.search_cars(session, q, status, warehouse, make, year))


@router.get("/cars/{car_id}", response_model=schemas.CarDetail)
def car(session: SessionDep, car_id: int):
    c = session.get(Car, car_id)
    if c is None:
        raise HTTPException(404, "Carro não encontrado.")
    items = views.timeline(session, views.car_events(session, c.id))
    timeline = _timeline_items(session, items, with_car=False)
    card = _card(views.car_rows(session, [c])[0])
    return schemas.CarDetail(
        **card.model_dump(),
        plate=c.plate,
        chassis=c.chassis,
        notes=c.notes,
        state_as_of=c.state_as_of,
        has_photo=session.get(CarPhoto, c.id) is not None,
        aliases=[a.alias for a in session.exec(select(CarAlias).where(CarAlias.car_id == c.id).order_by(CarAlias.alias))],
        summary=_summary(session.get(CarSummary, c.id)),
        timeline=timeline,
        videos=[schemas.CarVideo(video=_video(v), events=n) for v, n in views.car_videos(items)],
    )


@router.get("/cars/{car_id}/photo")
def car_photo(request: Request, session: SessionDep, car_id: int):
    photo = session.get(CarPhoto, car_id)
    if photo is None:
        raise HTTPException(404, "Este carro não tem foto escolhida.")
    etag = f'"{car_id}-{int(photo.updated_at.timestamp())}"'
    headers = {"ETag": etag, "Cache-Control": "public, max-age=31536000, immutable"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(photo.content, media_type=photo.mime, headers=headers)


@router.get("/updates", response_model=list[schemas.TimelineEvent])
def updates(session: SessionDep, limit: int = Query(20, ge=1, le=100)):
    """Os eventos mais recentes da coleção (pela data do vídeo), para a página inicial."""
    return _timeline(session, views.recent_events(session, limit), with_car=True)


@router.get("/warehouses", response_model=list[schemas.WarehouseSummary])
def warehouses(session: SessionDep):
    cars = session.exec(select(Car).order_by(Car.make, Car.model, Car.year)).all()
    by_warehouse: dict[int | None, list[schemas.CarCard]] = defaultdict(list)
    for card in _cards(session, list(cars)):
        by_warehouse[card.warehouse.id if card.warehouse else None].append(card)
    result = [
        schemas.WarehouseSummary(id=w.id, name=w.name, notes=w.notes, cars=by_warehouse.get(w.id, []))
        for w in session.exec(select(Warehouse).order_by(Warehouse.name))
    ]
    result.sort(key=lambda w: -len(w.cars))  # os locais com mais carros primeiro
    if by_warehouse.get(None):
        result.append(schemas.WarehouseSummary(id=None, name="Sem local conhecido", notes=None, cars=by_warehouse[None]))
    return result


@router.get("/warehouses/{warehouse_id}", response_model=schemas.WarehouseDetail)
def warehouse(session: SessionDep, warehouse_id: int):
    w = session.get(Warehouse, warehouse_id)
    if w is None:
        raise HTTPException(404, "Local não encontrado.")
    cars = session.exec(select(Car).where(Car.warehouse_id == w.id).order_by(Car.make, Car.model)).all()
    return schemas.WarehouseDetail(
        id=w.id,
        name=w.name,
        notes=w.notes,
        cars=_cards(session, list(cars)),
        arrivals=_timeline(session, views.warehouse_arrivals(session, w.id), with_car=True),
    )


@router.get("/people", response_model=list[schemas.PersonSummary])
def people(session: SessionDep):
    counts = views.people_event_counts(session)
    rows = [
        schemas.PersonSummary(id=p.id, name=p.name, role=p.role, events=counts.get(p.id, 0))
        for p in session.exec(select(Person).order_by(Person.name))
    ]
    return sorted(rows, key=lambda p: (-p.events, p.name))


@router.get("/people/{person_id}", response_model=schemas.PersonDetail)
def person(session: SessionDep, person_id: int):
    p = session.get(Person, person_id)
    if p is None:
        raise HTTPException(404, "Pessoa não encontrada.")
    events = views.person_events(session, p.id)
    return schemas.PersonDetail(
        id=p.id,
        name=p.name,
        role=p.role,
        notes=p.notes,
        events=len(events),
        timeline=_timeline(session, events, with_car=True),
    )

