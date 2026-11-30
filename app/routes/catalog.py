"""Catálogo em HTML (admin): carros (galeria/tabela), ficha com linha do tempo, locais e pessoas.

As consultas ficam em `services/catalog_views.py`, compartilhadas com a API JSON do app público
(`routes/api.py`). Edição, mesclagem e escolha de fotos ficam em `catalog_admin.py`.
"""

from collections import defaultdict

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from sqlmodel import Session, select

from app.models import Car, CarAlias, CarStatus, Person, Warehouse
from app.services import catalog_views as views
from app.services.catalog_views import CarRow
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


def _get_car(session: Session, car_id: int) -> Car | None:
    return session.get(Car, car_id)


def _cars_context(session: Session, q: str, status: str, warehouse: str, make: str, view: str) -> dict:
    cars = views.search_cars(session, q, status, warehouse, make)
    return {"rows": views.car_rows(session, cars), "view": view if view in ("gallery", "table") else "gallery"}


# ---------- carros ----------


@router.get("/cars", response_class=HTMLResponse)
def cars_page(request: Request, session: SessionDep):
    makes = sorted({m for m in session.exec(select(Car.make)) if m})
    warehouses = session.exec(select(Warehouse).order_by(Warehouse.name)).all()
    counts = {CarStatus(k): n for k, n in views.status_counts(session).items()}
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
    timeline = views.timeline(session, views.car_events(session, car.id))
    context = {
        "active_nav": "cars",
        "car": car,
        "row": views.car_rows(session, [car])[0],
        "aliases": session.exec(select(CarAlias).where(CarAlias.car_id == car.id).order_by(CarAlias.alias)).all(),
        "timeline": timeline,
        "videos": views.car_videos(timeline),
        "FIELDS": EDITABLE_FIELDS,
    }
    return templates.TemplateResponse(request, "car.html", context)


# ---------- locais (galpões, museu, oficinas…) ----------


@router.get("/warehouses", response_class=HTMLResponse)
def warehouses_page(request: Request, session: SessionDep):
    warehouses = session.exec(select(Warehouse).order_by(Warehouse.name)).all()
    cars = session.exec(select(Car).order_by(Car.make, Car.model, Car.year)).all()
    rows = {r.car.id: r for r in views.car_rows(session, cars)}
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
    return templates.TemplateResponse(
        request,
        "warehouse.html",
        {
            "active_nav": "warehouses",
            "warehouse": warehouse,
            "rows": views.car_rows(session, cars),
            "timeline": views.timeline(session, views.warehouse_arrivals(session, warehouse.id), with_car=True),
            # opções de "Unir com outro local…" (só aparece no admin)
            "others": [w for w in views.warehouse_counts(session) if w.id != warehouse.id],
        },
    )


# ---------- pessoas ----------


@router.get("/people", response_class=HTMLResponse)
def people_page(request: Request, session: SessionDep):
    people = session.exec(select(Person).order_by(Person.name)).all()
    return templates.TemplateResponse(
        request, "people.html", {"active_nav": "people", "people": people, "counts": views.people_event_counts(session)}
    )


@router.get("/people/{person_id}", response_class=HTMLResponse)
def person_page(request: Request, session: SessionDep, person_id: int):
    person = session.get(Person, person_id)
    if person is None:
        return not_found(request)
    return templates.TemplateResponse(
        request,
        "person.html",
        {
            "active_nav": "people",
            "person": person,
            "timeline": views.timeline(session, views.person_events(session, person.id), with_car=True),
        },
    )
