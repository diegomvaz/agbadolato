"""Catálogo: carros (galeria/tabela), ficha com linha do tempo, locais e pessoas (marco 6)."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlmodel import Session, func, select

from app.models import Car, CarAlias, CarEvent, CarEventPerson, CarStatus, Person, Video, Warehouse, now
from app.services import catalog, frames
from app.web import SessionDep, flash, not_found, templates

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
            image=f"/media/cars/{c.id}/{c.cover_photo}" if c.cover_photo else thumbs.get(c.id),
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


@router.get("/cars/new", response_class=HTMLResponse)
def car_new_page(request: Request):
    return templates.TemplateResponse(
        request, "car_new.html", {"active_nav": "cars", "FIELDS": EDITABLE_FIELDS}
    )


def _apply_form(car: Car, form) -> None:
    for key in EDITABLE_FIELDS:
        if key in form:
            value = str(form[key]).strip() or None
            if key == "year":
                value = int(value) if value and value.isdigit() else None
            setattr(car, key, value)
    if "notes" in form:
        car.notes = str(form["notes"]).strip() or None
    car.updated_at = now()


@router.post("/cars/new")
async def car_create(request: Request, session: SessionDep):
    car = Car()
    _apply_form(car, await request.form())
    if not any(getattr(car, k) for k in EDITABLE_FIELDS):
        return flash(request, "Preencha pelo menos um campo.", "error")
    session.add(car)
    session.commit()
    return Response(headers={"HX-Redirect": f"/cars/{car.id}"})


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


@router.post("/cars/{car_id}/edit", response_class=HTMLResponse)
async def car_edit(request: Request, session: SessionDep, car_id: int):
    car = _get_car(session, car_id)
    if car is None:
        return not_found(request)
    _apply_form(car, await request.form())
    session.add(car)
    session.commit()
    return flash(request, "Ficha salva.")


@router.post("/cars/{car_id}/aliases", response_class=HTMLResponse)
def alias_add(request: Request, session: SessionDep, car_id: int, alias: Annotated[str, Form()]):
    car = _get_car(session, car_id)
    if car is None:
        return not_found(request)
    alias = alias.strip()
    existing = {catalog.normalize(a.alias) for a in session.exec(select(CarAlias).where(CarAlias.car_id == car.id))}
    if alias and catalog.normalize(alias) not in existing:
        session.add(CarAlias(car_id=car.id, alias=alias))
        session.commit()
    return Response(headers={"HX-Refresh": "true"})


@router.post("/cars/{car_id}/aliases/{alias_id}/delete", response_class=HTMLResponse)
def alias_delete(request: Request, session: SessionDep, car_id: int, alias_id: int):
    alias = session.get(CarAlias, alias_id)
    if alias is not None and alias.car_id == car_id:
        session.delete(alias)
        session.commit()
    return HTMLResponse("")


@router.post("/events/{event_id}/delete", response_class=HTMLResponse)
def event_delete(request: Request, session: SessionDep, event_id: int):
    event = session.get(CarEvent, event_id)
    if event is None:
        return not_found(request)
    catalog.delete_event(session, event)
    return Response(headers={"HX-Refresh": "true"})


@router.get("/cars/{car_id}/merge-options", response_class=HTMLResponse)
def merge_options(request: Request, session: SessionDep, car_id: int, q: str = ""):
    car = _get_car(session, car_id)
    if car is None:
        return not_found(request)
    ctx = _cars_context(session, q, "", "", "", "table")
    rows = [r for r in ctx["rows"] if r.car.id != car.id][:15]
    return templates.TemplateResponse(request, "partials/merge_options.html", {"car": car, "rows": rows, "q": q})


@router.post("/cars/{car_id}/merge", response_class=HTMLResponse)
def merge(request: Request, session: SessionDep, car_id: int, other_id: Annotated[int, Form()]):
    keep, remove = _get_car(session, car_id), _get_car(session, other_id)
    if keep is None or remove is None:
        return not_found(request)
    try:
        catalog.merge_cars(session, keep, remove)
    except catalog.ReviewError as e:
        return flash(request, str(e), "error")
    return Response(headers={"HX-Refresh": "true"})


# ---------- fotos (frames do vídeo local) ----------


@router.get("/cars/{car_id}/frames", response_class=HTMLResponse)
def car_frames(request: Request, session: SessionDep, car_id: int):
    """Grade de frames candidatos; as imagens são extraídas sob demanda por car_frame."""
    car = _get_car(session, car_id)
    if car is None:
        return not_found(request)
    return templates.TemplateResponse(
        request, "partials/car_frames.html", {"car": car, "groups": frames.candidates(session, car)}
    )


@router.get("/cars/{car_id}/frame/{name}")
def car_frame(request: Request, session: SessionDep, car_id: int, name: str):
    match = frames.FRAME_NAME.match(name)
    if match is None or _get_car(session, car_id) is None:
        return not_found(request)
    path = frames.extract_frame(car_id, match["yid"], int(match["t"]))
    if path is None:
        return not_found(request)
    return FileResponse(path, media_type="image/jpeg")


@router.post("/cars/{car_id}/cover", response_class=HTMLResponse)
def car_cover(request: Request, session: SessionDep, car_id: int, frame: Annotated[str, Form()] = ""):
    car = _get_car(session, car_id)
    if car is None:
        return not_found(request)
    if frame:
        match = frames.FRAME_NAME.match(frame)
        if match is None or frames.extract_frame(car_id, match["yid"], int(match["t"])) is None:
            return flash(request, "Não foi possível extrair este frame do vídeo.", "error")
        car.cover_photo = f"frames/{frame}"
    else:
        car.cover_photo = None  # volta a usar a thumbnail do vídeo mais recente
    car.updated_at = now()
    session.add(car)
    session.commit()
    return Response(headers={"HX-Refresh": "true"})


@router.get("/media/cars/{car_id}/{relative:path}")
def car_media(request: Request, car_id: int, relative: str):
    path = frames.media_file(car_id, relative)
    if path is None:
        return not_found(request)
    return FileResponse(path)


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


@router.post("/warehouses/{warehouse_id}/edit", response_class=HTMLResponse)
def warehouse_edit(
    request: Request,
    session: SessionDep,
    warehouse_id: int,
    name: Annotated[str, Form()],
    notes: Annotated[str, Form()] = "",
):
    warehouse = session.get(Warehouse, warehouse_id)
    if warehouse is None:
        return not_found(request)
    name = name.strip()
    clash = session.exec(select(Warehouse).where(Warehouse.name == name, Warehouse.id != warehouse.id)).first()
    if not name or clash:
        return flash(request, "Nome vazio ou já usado por outro local.", "error")
    warehouse.name, warehouse.notes = name, notes.strip() or None
    session.add(warehouse)
    session.commit()
    return flash(request, "Local salvo.")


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


@router.post("/people/{person_id}/edit", response_class=HTMLResponse)
def person_edit(
    request: Request,
    session: SessionDep,
    person_id: int,
    name: Annotated[str, Form()],
    role: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
):
    person = session.get(Person, person_id)
    if person is None:
        return not_found(request)
    name = name.strip()
    clash = session.exec(select(Person).where(Person.name == name, Person.id != person.id)).first()
    if not name or clash:
        return flash(request, "Nome vazio ou já usado por outra pessoa.", "error")
    person.name, person.role, person.notes = name, role.strip() or None, notes.strip() or None
    session.add(person)
    session.commit()
    return flash(request, "Pessoa salva.")
