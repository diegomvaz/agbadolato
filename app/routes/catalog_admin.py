"""Catálogo (admin): criar e editar fichas, aliases, eventos, mesclagem, fotos, locais e pessoas.

Não é registrado no app público (PUBLIC_MODE). Precisa ser incluído antes de `catalog.router`,
senão `/cars/new` cairia em `/cars/{car_id}`.
"""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlmodel import select

from app.models import Car, CarAlias, CarEvent, CarPhoto, Person, Warehouse, now
from app.routes.catalog import EDITABLE_FIELDS, _cars_context, _get_car
from app.services import catalog, frames
from app.web import SessionDep, flash, not_found, templates

router = APIRouter()


# ---------- carros ----------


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
    """Grava a foto escolhida no banco (CarPhoto), de onde o app público a serve."""
    car = _get_car(session, car_id)
    if car is None:
        return not_found(request)
    photo = session.get(CarPhoto, car_id)
    if frame:
        match = frames.FRAME_NAME.match(frame)
        path = frames.extract_frame(car_id, match["yid"], int(match["t"])) if match else None
        if path is None:
            return flash(request, "Não foi possível extrair este frame do vídeo.", "error")
        photo = photo or CarPhoto(car_id=car_id, content=b"")
        photo.content, photo.mime, photo.source, photo.updated_at = path.read_bytes(), "image/jpeg", f"frames/{frame}", now()
        session.add(photo)
        car.cover_photo = f"frames/{frame}"
    else:
        if photo is not None:
            session.delete(photo)
        car.cover_photo = None  # volta a usar a thumbnail do vídeo mais recente
    car.updated_at = now()
    session.add(car)
    session.commit()
    return Response(headers={"HX-Refresh": "true"})


# ---------- locais e pessoas ----------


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


@router.post("/warehouses/{warehouse_id}/merge", response_class=HTMLResponse)
def warehouse_merge(request: Request, session: SessionDep, warehouse_id: int, other_id: Annotated[int, Form()]):
    """Une o local `other_id` a este: carros e eventos vêm para cá e o outro é excluído."""
    keep, remove = session.get(Warehouse, warehouse_id), session.get(Warehouse, other_id)
    if keep is None or remove is None:
        return flash(request, "Local não encontrado.", "error")
    removed_name = remove.name
    try:
        n = catalog.merge_warehouses(session, keep, remove)
    except catalog.ReviewError as e:
        return flash(request, str(e), "error")
    message = f"“{removed_name}” foi unido a este local ({n} carro(s) afetado(s))."
    return Response(headers={"HX-Redirect": f"/warehouses/{keep.id}?{urlencode({'ok': message})}"})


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
