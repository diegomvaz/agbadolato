"""Catálogo (leitura): carros (galeria/tabela), ficha com linha do tempo, locais e pessoas.

Estas são as únicas rotas do app público (PUBLIC_MODE). Edição, mesclagem e escolha de fotos
ficam em `catalog_admin.py`. Este módulo não importa nada de download, transcrição ou IA.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response
from sqlmodel import Session, func, select

from app.models import Car, CarAlias, CarEvent, CarEventPerson, CarPhoto, CarStatus, Person, Video, Warehouse
from app.services import catalog
from app.web import SessionDep, not_found, templates

router = APIRouter()

EDITABLE_FIELDS = {
    "make": "Marca",
    "model": "Modelo",
    "version": "Versão",
    "year": "Ano",
    "color": "Cor",
    "nickname": "Apelido",
    "plate": "Placa",
    "chassis": "Chassi",
}


# ---------- montagem dos dados ----------


@dataclass
class CarRow:
    car: Car
    name: str
    warehouse: str | None
    events: int
    last_date: date | None
    image: str | None


def photo_url(car_id: int, updated_at) -> str:
    """URL da foto principal; o parâmetro `v` muda quando a foto muda (cache longo no navegador)."""
    return f"/cars/{car_id}/photo?v={int(updated_at.timestamp())}"


def _car_rows(session: Session, cars: list[Car]) -> list[CarRow]:
    """Dados de exibição: local, nº de eventos, data da última atualização e imagem."""
    if not cars:
        return []
    ids = [c.id for c in cars]
    warehouses = {w.id: w.name for w in session.exec(select(Warehouse))}
    stats = {
        car_id: (n, last)
        for car_id, n, last in session.exec(
            select(CarEvent.car_id, func.count(CarEvent.id), func.max(CarEvent.event_date))
            .where(CarEvent.car_id.in_(ids))
            .group_by(CarEvent.car_id)
        )
    }
    photos = {
        car_id: photo_url(car_id, updated_at)
        for car_id, updated_at in session.exec(
            select(CarPhoto.car_id, CarPhoto.updated_at).where(CarPhoto.car_id.in_(ids))
        )
    }
    # sem foto escolhida, usa a thumbnail do vídeo mais recente em que o carro aparece
    thumbs: dict[int, str] = {}
    for car_id, thumb in session.exec(
        select(CarEvent.car_id, Video.thumbnail_url)
        .join(Video, Video.id == CarEvent.video_id)
        .where(CarEvent.car_id.in_(ids))
        .order_by(CarEvent.event_date.desc(), CarEvent.timestamp_s.desc())
    ):
        thumbs.setdefault(car_id, thumb)
    return [
        CarRow(
            car=c,
            name=catalog.car_display_name(c),
            warehouse=warehouses.get(c.warehouse_id),
            events=stats.get(c.id, (0, None))[0],
            last_date=stats.get(c.id, (0, None))[1],
            image=photos.get(c.id) or thumbs.get(c.id),
        )
        for c in cars
    ]


@dataclass
class TimelineItem:
    event: CarEvent
    video: Video
    car: Car | None
    car_name: str | None
    people: list[Person]
    warehouse: str | None


def _timeline(session: Session, events: list[CarEvent], with_car: bool = False) -> list[TimelineItem]:
    if not events:
        return []
    videos = {v.id: v for v in session.exec(select(Video).where(Video.id.in_({e.video_id for e in events})))}
    warehouses = {w.id: w.name for w in session.exec(select(Warehouse))}
    people: dict[int, list[Person]] = defaultdict(list)
    for link, person in session.exec(
        select(CarEventPerson, Person)
        .join(Person, Person.id == CarEventPerson.person_id)
        .where(CarEventPerson.event_id.in_([e.id for e in events]))
    ):
        people[link.event_id].append(person)
    cars = {}
    if with_car:
        cars = {c.id: c for c in session.exec(select(Car).where(Car.id.in_({e.car_id for e in events})))}
    return [
        TimelineItem(
            event=e,
            video=videos[e.video_id],
            car=cars.get(e.car_id),
            car_name=catalog.car_display_name(cars[e.car_id]) if e.car_id in cars else None,
            people=people.get(e.id, []),
            warehouse=warehouses.get(e.new_warehouse_id),
        )
        for e in events
    ]


def _get_car(session: Session, car_id: int) -> Car | None:
    return session.get(Car, car_id)


def _cars_context(session: Session, q: str, status: str, warehouse: str, make: str, view: str) -> dict:
    stmt = select(Car)
    if status:
        stmt = stmt.where(Car.status == status)
    if warehouse == "none":
        stmt = stmt.where(Car.warehouse_id.is_(None))
    elif warehouse.isdigit():
        stmt = stmt.where(Car.warehouse_id == int(warehouse))
    if make:
        stmt = stmt.where(Car.make == make)
    cars = session.exec(stmt.order_by(Car.make, Car.model, Car.year, Car.id)).all()
    if q.strip():
        needle = catalog.normalize(q)
        aliases: dict[int, list[str]] = defaultdict(list)
        for a in session.exec(select(CarAlias)):
            aliases[a.car_id].append(a.alias)
        cars = [
            c for c in cars
            if needle in catalog.normalize(" ".join([catalog.car_display_name(c), c.plate or "", *aliases[c.id]]))
        ]
    return {"rows": _car_rows(session, cars), "view": view if view in ("gallery", "table") else "gallery"}


# ---------- carros ----------


@router.get("/cars", response_class=HTMLResponse)
def cars_page(request: Request, session: SessionDep):
    makes = sorted({m for m in session.exec(select(Car.make)) if m})
    warehouses = session.exec(select(Warehouse).order_by(Warehouse.name)).all()
    counts = dict(session.exec(select(Car.status, func.count()).group_by(Car.status)).all())
    context = {
        "active_nav": "cars",
        "makes": makes,
        "warehouses": warehouses,
        "statuses": list(CarStatus),
        "counts": counts,
        "total": sum(counts.values()),
        **_cars_context(session, "", "", "", "", "gallery"),
    }
    return templates.TemplateResponse(request, "cars.html", context)


@router.get("/partials/cars", response_class=HTMLResponse)
def cars_partial(
    request: Request,
    session: SessionDep,
    q: str = "",
    status: str = "",
    warehouse: str = "",
    make: str = "",
    view: str = "gallery",
):
    return templates.TemplateResponse(
        request, "partials/cars_list.html", _cars_context(session, q, status, warehouse, make, view)
    )


@router.get("/cars/{car_id}", response_class=HTMLResponse)
def car_page(request: Request, session: SessionDep, car_id: int):
    car = _get_car(session, car_id)
    if car is None:
        return not_found(request)
    events = session.exec(
        select(CarEvent)
        .where(CarEvent.car_id == car.id)
        .order_by(CarEvent.event_date.desc(), CarEvent.timestamp_s.desc(), CarEvent.id.desc())
    ).all()
    timeline = _timeline(session, events)
    videos: dict[int, tuple[Video, int]] = {}
    for item in timeline:
        video, n = videos.get(item.video.id, (item.video, 0))
        videos[item.video.id] = (video, n + 1)
    context = {
        "active_nav": "cars",
        "car": car,
        "row": _car_rows(session, [car])[0],
        "aliases": session.exec(select(CarAlias).where(CarAlias.car_id == car.id).order_by(CarAlias.alias)).all(),
        "timeline": timeline,
        "videos": sorted(videos.values(), key=lambda vn: vn[0].published_at or vn[0].created_at, reverse=True),
        "FIELDS": EDITABLE_FIELDS,
    }
    return templates.TemplateResponse(request, "car.html", context)


@router.get("/cars/{car_id}/photo")
def car_photo(request: Request, session: SessionDep, car_id: int):
    photo = session.get(CarPhoto, car_id)
    if photo is None:
        return not_found(request)
    etag = f'"{car_id}-{int(photo.updated_at.timestamp())}"'
    headers = {"ETag": etag, "Cache-Control": "public, max-age=31536000, immutable"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(photo.content, media_type=photo.mime, headers=headers)


# ---------- locais (galpões, museu, oficinas…) ----------


@router.get("/warehouses", response_class=HTMLResponse)
def warehouses_page(request: Request, session: SessionDep):
    warehouses = session.exec(select(Warehouse).order_by(Warehouse.name)).all()
    cars = session.exec(select(Car).order_by(Car.make, Car.model, Car.year)).all()
    rows = {r.car.id: r for r in _car_rows(session, cars)}
    by_warehouse: dict[int | None, list[CarRow]] = defaultdict(list)
    for car in cars:
        by_warehouse[car.warehouse_id].append(rows[car.id])
    return templates.TemplateResponse(
        request,
        "warehouses.html",
        {"active_nav": "warehouses", "warehouses": warehouses, "by_warehouse": by_warehouse},
    )


@router.get("/warehouses/{warehouse_id}", response_class=HTMLResponse)
def warehouse_page(request: Request, session: SessionDep, warehouse_id: int):
    warehouse = session.get(Warehouse, warehouse_id)
    if warehouse is None:
        return not_found(request)
    cars = session.exec(select(Car).where(Car.warehouse_id == warehouse.id).order_by(Car.make, Car.model)).all()
    arrivals = session.exec(
        select(CarEvent)
        .where(CarEvent.new_warehouse_id == warehouse.id)
        .order_by(CarEvent.event_date.desc(), CarEvent.timestamp_s.desc())
    ).all()
    return templates.TemplateResponse(
        request,
        "warehouse.html",
        {
            "active_nav": "warehouses",
            "warehouse": warehouse,
            "rows": _car_rows(session, cars),
            "timeline": _timeline(session, arrivals, with_car=True),
        },
    )


# ---------- pessoas ----------


@router.get("/people", response_class=HTMLResponse)
def people_page(request: Request, session: SessionDep):
    counts = dict(
        session.exec(select(CarEventPerson.person_id, func.count()).group_by(CarEventPerson.person_id)).all()
    )
    people = session.exec(select(Person).order_by(Person.name)).all()
    return templates.TemplateResponse(
        request, "people.html", {"active_nav": "people", "people": people, "counts": counts}
    )


@router.get("/people/{person_id}", response_class=HTMLResponse)
def person_page(request: Request, session: SessionDep, person_id: int):
    person = session.get(Person, person_id)
    if person is None:
        return not_found(request)
    events = session.exec(
        select(CarEvent)
        .join(CarEventPerson, CarEventPerson.event_id == CarEvent.id)
        .where(CarEventPerson.person_id == person.id)
        .order_by(CarEvent.event_date.desc(), CarEvent.timestamp_s.desc())
    ).all()
    return templates.TemplateResponse(
        request,
        "person.html",
        {"active_nav": "people", "person": person, "timeline": _timeline(session, events, with_car=True)},
    )
