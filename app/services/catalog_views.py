"""Consultas de exibição do catálogo, usadas pelas telas HTMX do admin e pela API JSON do app público.

Só leem o banco. Não dependem da camada web.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from sqlmodel import Session, func, select

from app.models import Car, CarAlias, CarEvent, CarEventPerson, CarPhoto, Person, Video, Warehouse
from app.services import catalog


@dataclass
class CarRow:
    car: Car
    name: str
    warehouse: str | None
    events: int
    last_date: date | None
    image: str | None  # foto escolhida ou, sem ela, a miniatura do vídeo mais recente (telas do admin)
    photo: str | None  # só a foto escolhida (API pública: sem ela, o site mostra uma ilustração neutra)


@dataclass
class TimelineItem:
    event: CarEvent
    video: Video
    car: Car | None
    car_name: str | None
    people: list[Person]
    warehouse: str | None


def photo_url(car_id: int, updated_at: datetime) -> str:
    """URL da foto principal; o parâmetro `v` muda quando a foto muda (cache longo no navegador)."""
    return f"/api/cars/{car_id}/photo?v={int(updated_at.timestamp())}"


def car_rows(session: Session, cars: list[Car]) -> list[CarRow]:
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
            photo=photos.get(c.id),
        )
        for c in cars
    ]


def timeline(session: Session, events: list[CarEvent], with_car: bool = False) -> list[TimelineItem]:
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


def search_cars(
    session: Session, q: str = "", status: str = "", warehouse: str = "", make: str = "", year: str = ""
) -> list[Car]:
    """Filtra por status, local ("none" = sem local), marca e ano ("none" = sem ano);
    `q` busca em nome, apelido, aliases e placa."""
    stmt = select(Car)
    if status:
        stmt = stmt.where(Car.status == status)
    if warehouse == "none":
        stmt = stmt.where(Car.warehouse_id.is_(None))
    elif warehouse.isdigit():
        stmt = stmt.where(Car.warehouse_id == int(warehouse))
    if make:
        stmt = stmt.where(Car.make == make)
    if year == "none":
        stmt = stmt.where(Car.year.is_(None))
    elif year.isdigit():
        stmt = stmt.where(Car.year == int(year))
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
    return list(cars)


def car_events(session: Session, car_id: int) -> list[CarEvent]:
    return list(
        session.exec(
            select(CarEvent)
            .where(CarEvent.car_id == car_id)
            .order_by(CarEvent.event_date.desc(), CarEvent.timestamp_s.desc(), CarEvent.id.desc())
        )
    )


def car_videos(items: list[TimelineItem]) -> list[tuple[Video, int]]:
    """Vídeos em que o carro aparece, do mais novo ao mais antigo, com o nº de eventos de cada um."""
    videos: dict[int, tuple[Video, int]] = {}
    for item in items:
        video, n = videos.get(item.video.id, (item.video, 0))
        videos[item.video.id] = (video, n + 1)
    return sorted(videos.values(), key=lambda vn: vn[0].published_at or vn[0].created_at, reverse=True)


def warehouse_arrivals(session: Session, warehouse_id: int) -> list[CarEvent]:
    return list(
        session.exec(
            select(CarEvent)
            .where(CarEvent.new_warehouse_id == warehouse_id)
            .order_by(CarEvent.event_date.desc(), CarEvent.timestamp_s.desc())
        )
    )


def person_events(session: Session, person_id: int) -> list[CarEvent]:
    return list(
        session.exec(
            select(CarEvent)
            .join(CarEventPerson, CarEventPerson.event_id == CarEvent.id)
            .where(CarEventPerson.person_id == person_id)
            .order_by(CarEvent.event_date.desc(), CarEvent.timestamp_s.desc())
        )
    )


def recent_events(session: Session, limit: int = 20) -> list[CarEvent]:
    return list(
        session.exec(
            select(CarEvent)
            .order_by(CarEvent.event_date.desc(), CarEvent.timestamp_s.desc(), CarEvent.id.desc())
            .limit(limit)
        )
    )


@dataclass
class WarehouseCount:
    id: int
    name: str
    cars: int  # carros que estão lá hoje
    events: int  # eventos que levaram algum carro para lá


def warehouse_counts(session: Session) -> list[WarehouseCount]:
    """Todos os locais, em ordem alfabética, com o nº de carros e de eventos de cada um."""
    cars = dict(session.exec(select(Car.warehouse_id, func.count()).group_by(Car.warehouse_id)).all())
    events = dict(
        session.exec(select(CarEvent.new_warehouse_id, func.count()).group_by(CarEvent.new_warehouse_id)).all()
    )
    return [
        WarehouseCount(w.id, w.name, cars.get(w.id, 0), events.get(w.id, 0))
        for w in session.exec(select(Warehouse).order_by(func.lower(Warehouse.name)))
    ]


def people_event_counts(session: Session) -> dict[int, int]:
    return dict(session.exec(select(CarEventPerson.person_id, func.count()).group_by(CarEventPerson.person_id)).all())


def status_counts(session: Session) -> dict[str, int]:
    return {str(s.value): n for s, n in session.exec(select(Car.status, func.count()).group_by(Car.status)).all()}
