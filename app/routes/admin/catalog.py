"""Catálogo (admin): lista com miniaturas, ficha editável, aliases, eventos, mescla, fotos, locais e pessoas.

As leituras reaproveitam a API pública (`routes/api.py`); aqui ficam os dados extras do admin e as escritas.
"""

from fastapi import APIRouter
from fastapi.responses import FileResponse
from sqlmodel import select

from app import admin_schemas as s
from app import jobs, schemas
from app.models import Car, CarAlias, CarEvent, CarPhoto, CarSummary, JobType, Person, Warehouse, now
from app.routes import api as public_api
from app.routes.admin.common import SessionDep, conflict, job_out, not_found, review_errors
from app.services import catalog, frames, summarizer
from app.services import catalog_views as views

router = APIRouter(tags=["admin: catálogo"])

CAR_FIELDS = ("make", "model", "version", "year", "color", "nickname", "plate", "chassis")


def _car_or_404(session, car_id: int) -> Car:
    car = session.get(Car, car_id)
    if car is None:
        raise not_found("Carro não encontrado.")
    return car


# ---------- carros ----------


@router.get("/cars", response_model=list[schemas.CarCard])
def list_cars(
    session: SessionDep, q: str = "", status: str = "", warehouse: str = "", make: str = "", year: str = ""
):
    """Como /api/cars, mas sem foto escolhida a imagem cai para a miniatura do vídeo mais recente."""
    rows = views.car_rows(session, views.search_cars(session, q, status, warehouse, make, year))
    return [public_api._card(r).model_copy(update={"image": r.image}) for r in rows]


@router.get("/cars/{car_id}", response_model=s.AdminCar)
def car_detail(session: SessionDep, car_id: int):
    car = _car_or_404(session, car_id)
    row = views.car_rows(session, [car])[0]
    aliases = session.exec(select(CarAlias).where(CarAlias.car_id == car.id).order_by(CarAlias.alias)).all()
    return s.AdminCar(
        car=public_api.car(session, car_id),
        image=row.image,
        cover_photo=car.cover_photo,
        alias_items=[s.AliasOut(id=a.id, alias=a.alias) for a in aliases],
        summary=_admin_summary(session, car.id, row.events),
    )


# ---------- resumo do carro ----------


def _admin_summary(session, car_id: int, current_events: int) -> s.AdminSummary:
    state = summarizer.summary_states(session, {car_id}).get(car_id)
    summary = state.summary if state else None
    return s.AdminSummary(
        text=summary.text if summary else None,
        edited=bool(summary and summary.edited),
        stale=bool(state and state.stale),
        events=summary.events if summary else 0,
        current_events=current_events,
        model=summary.model if summary else None,
        cost_usd=summary.cost_usd if summary else 0.0,
        generated_at=summary.generated_at if summary else None,
        updated_at=summary.updated_at if summary else None,
    )


DEFAULT_SUMMARY_COST = 0.023  # média medida nos testes (Opus, effort low, dez/2026)


@router.get("/summaries", response_model=s.SummariesStatus)
def summaries_status(session: SessionDep):
    states = summarizer.summary_states(session).values()
    pending = [st for st in states if st.needs_generation]
    costs = [c for c in session.exec(select(CarSummary.cost_usd).where(CarSummary.cost_usd > 0))]
    avg = sum(costs) / len(costs) if len(costs) >= 5 else DEFAULT_SUMMARY_COST
    job = jobs.active_job(session, JobType.summarize, None)
    return s.SummariesStatus(
        pending=len(pending),
        missing=sum(1 for st in pending if st.summary is None),
        edited_stale=sum(1 for st in states if st.stale and not st.needs_generation),
        stale_ids=[st.car_id for st in states if st.stale],
        estimated_cost_usd=round(avg * len(pending), 2),
        job=job_out(job) if job else None,
    )


@router.post("/summaries/generate", response_model=s.Message)
def generate_summaries(session: SessionDep):
    """Põe na fila (pista de IA) a geração dos resumos que faltam ou estão desatualizados."""
    jobs.enqueue(session, JobType.summarize)
    return s.Message(message="Geração dos resumos na fila. Acompanhe na tela Fila.")


@router.post("/cars/{car_id}/summary/generate", response_model=s.Message)
def generate_car_summary(session: SessionDep, car_id: int):
    """Gera o resumo deste carro agora (uns 10 s), substituindo o atual, mesmo se editado à mão."""
    _car_or_404(session, car_id)
    try:
        summary = summarizer.generate_car(session, car_id)
    except ValueError as e:
        raise conflict(str(e)) from e
    except Exception as e:
        raise conflict(jobs.friendly_error(e)) from e
    return s.Message(message=f"Resumo gerado (US$ {summary.cost_usd:.3f}).")


@router.post("/cars/{car_id}/summary", response_model=s.Message)
def edit_car_summary(session: SessionDep, car_id: int, body: s.SummaryIn):
    """Texto escrito à mão; vazio remove o resumo (ele volta a ser gerado no próximo lote)."""
    _car_or_404(session, car_id)
    if not body.text.strip():
        summarizer.delete_summary(session, car_id)
        return s.Message(message="Resumo removido.")
    summarizer.save_edited(session, car_id, body.text)
    return s.Message(message="Resumo salvo. Ele não será substituído pela geração em lote.")


def _apply(car: Car, body: s.CarFields) -> None:
    for key, value in body.model_dump(exclude_unset=True).items():
        if isinstance(value, str):
            value = value.strip() or None
        setattr(car, key, value)
    car.updated_at = now()


@router.post("/cars", response_model=s.Created)
def create_car(session: SessionDep, body: s.CarFields):
    car = Car()
    _apply(car, body)
    if not any(getattr(car, k) for k in CAR_FIELDS):
        raise conflict("Preencha pelo menos um campo.")
    session.add(car)
    session.commit()
    return s.Created(id=car.id, message="Carro criado.")


@router.post("/cars/{car_id}", response_model=s.Message)
def edit_car(session: SessionDep, car_id: int, body: s.CarFields):
    car = _car_or_404(session, car_id)
    _apply(car, body)
    session.add(car)
    session.commit()
    return s.Message(message="Ficha salva.")


@router.post("/cars/{car_id}/aliases", response_model=s.Message)
def add_alias(session: SessionDep, car_id: int, body: s.AliasIn):
    car = _car_or_404(session, car_id)
    alias = body.alias.strip()
    existing = {catalog.normalize(a.alias) for a in session.exec(select(CarAlias).where(CarAlias.car_id == car.id))}
    if not alias:
        raise conflict("O alias está vazio.")
    if catalog.normalize(alias) in existing:
        raise conflict("Este carro já tem esse alias.")
    session.add(CarAlias(car_id=car.id, alias=alias))
    session.commit()
    return s.Message(message="Alias adicionado.")


@router.delete("/cars/{car_id}/aliases/{alias_id}", response_model=s.Message)
def delete_alias(session: SessionDep, car_id: int, alias_id: int):
    alias = session.get(CarAlias, alias_id)
    if alias is None or alias.car_id != car_id:
        raise not_found("Alias não encontrado.")
    session.delete(alias)
    session.commit()
    return s.Message(message="Alias removido.")


@router.delete("/events/{event_id}", response_model=s.Message)
def delete_event(session: SessionDep, event_id: int):
    event = session.get(CarEvent, event_id)
    if event is None:
        raise not_found("Evento não encontrado.")
    catalog.delete_event(session, event)
    return s.Message(message="Evento removido; status e local do carro recalculados.")


@router.post("/events/{event_id}/move", response_model=s.Message)
def move_event(session: SessionDep, event_id: int, body: s.MoveIn):
    """Separa fichas: passa o evento para outro carro (os dois têm o estado recalculado)."""
    event = session.get(CarEvent, event_id)
    if event is None:
        raise not_found("Evento não encontrado.")
    target = _car_or_404(session, body.car_id)
    with review_errors():
        catalog.move_event(session, event, target)
    return s.Message(message=f"Evento movido para “{catalog.car_display_name(target)}”.")


@router.post("/cars/{car_id}/aliases/{alias_id}/move", response_model=s.Message)
def move_alias(session: SessionDep, car_id: int, alias_id: int, body: s.MoveIn):
    alias = session.get(CarAlias, alias_id)
    if alias is None or alias.car_id != car_id:
        raise not_found("Alias não encontrado.")
    target = _car_or_404(session, body.car_id)
    with review_errors():
        catalog.move_alias(session, alias, target)
    return s.Message(message=f"Alias movido para “{catalog.car_display_name(target)}”.")


@router.post("/cars/{car_id}/merge", response_model=s.Message)
def merge_cars(session: SessionDep, car_id: int, body: s.MergeIn):
    keep, remove = _car_or_404(session, car_id), _car_or_404(session, body.other_id)
    removed = catalog.car_display_name(remove)
    with review_errors():
        catalog.merge_cars(session, keep, remove)
    return s.Message(message=f"“{removed}” foi mesclado nesta ficha.")


# ---------- fotos (frames dos vídeos locais) ----------


@router.get("/cars/{car_id}/frames", response_model=list[s.FrameGroupOut])
def car_frames(session: SessionDep, car_id: int):
    car = _car_or_404(session, car_id)
    return [
        s.FrameGroupOut(
            event_id=g.event.id,
            date=g.event.event_date,
            type=g.event.type,
            description=g.event.description,
            video=s.VideoBrief(youtube_id=g.video.youtube_id, title=g.video.title),
            available=g.available,
            frames=[frames.frame_name(g.video.youtube_id, t) for t in g.times],
            times=g.times,
        )
        for g in frames.candidates(session, car)
    ]


@router.get("/cars/{car_id}/frames/{name}")
def car_frame(session: SessionDep, car_id: int, name: str):
    """A imagem do frame, extraída do vídeo sob demanda (ou do cache)."""
    match = frames.FRAME_NAME.match(name)
    if match is None:
        raise not_found()
    _car_or_404(session, car_id)
    path = frames.extract_frame(car_id, match["yid"], int(match["t"]))
    if path is None:
        raise not_found("Não foi possível extrair este frame.")
    return FileResponse(path, media_type="image/jpeg")


@router.post("/cars/{car_id}/cover", response_model=s.Message)
def set_cover(session: SessionDep, car_id: int, body: s.CoverIn):
    """Grava a foto escolhida no banco (CarPhoto), de onde o app público a serve. Sem frame, remove a foto."""
    car = _car_or_404(session, car_id)
    photo = session.get(CarPhoto, car_id)
    if body.frame:
        match = frames.FRAME_NAME.match(body.frame)
        path = frames.extract_frame(car_id, match["yid"], int(match["t"])) if match else None
        if path is None:
            raise conflict("Não foi possível extrair este frame do vídeo.")
        photo = photo or CarPhoto(car_id=car_id, content=b"")
        photo.content, photo.mime, photo.source, photo.updated_at = (
            path.read_bytes(), "image/jpeg", f"frames/{body.frame}", now(),
        )
        session.add(photo)
        car.cover_photo = f"frames/{body.frame}"
        message = "Foto principal escolhida."
    else:
        if photo is not None:
            session.delete(photo)
        car.cover_photo = None  # volta a usar a miniatura do vídeo mais recente
        message = "Foto principal removida."
    car.updated_at = now()
    session.add(car)
    session.commit()
    return s.Message(message=message)


# ---------- locais e pessoas ----------


@router.post("/warehouses/{warehouse_id}", response_model=s.Message)
def edit_warehouse(session: SessionDep, warehouse_id: int, body: s.WarehouseIn):
    warehouse = session.get(Warehouse, warehouse_id)
    if warehouse is None:
        raise not_found("Local não encontrado.")
    name = body.name.strip()
    clash = session.exec(select(Warehouse).where(Warehouse.name == name, Warehouse.id != warehouse.id)).first()
    if not name or clash:
        raise conflict("Nome vazio ou já usado por outro local.")
    warehouse.name, warehouse.notes = name, (body.notes or "").strip() or None
    session.add(warehouse)
    session.commit()
    return s.Message(message="Local salvo.")


@router.post("/warehouses/{warehouse_id}/merge", response_model=s.Message)
def merge_warehouses(session: SessionDep, warehouse_id: int, body: s.MergeIn):
    """Une o local `other_id` a este: carros e eventos vêm para cá e o outro é excluído."""
    keep, remove = session.get(Warehouse, warehouse_id), session.get(Warehouse, body.other_id)
    if keep is None or remove is None:
        raise not_found("Local não encontrado.")
    removed_name = remove.name
    with review_errors():
        n = catalog.merge_warehouses(session, keep, remove)
    return s.Message(message=f"“{removed_name}” foi unido a este local ({n} carro(s) afetado(s)).")


@router.post("/people/{person_id}", response_model=s.Message)
def edit_person(session: SessionDep, person_id: int, body: s.PersonIn):
    person = session.get(Person, person_id)
    if person is None:
        raise not_found("Pessoa não encontrada.")
    name = body.name.strip()
    clash = session.exec(select(Person).where(Person.name == name, Person.id != person.id)).first()
    if not name or clash:
        raise conflict("Nome vazio ou já usado por outra pessoa.")
    person.name = name
    person.role = (body.role or "").strip() or None
    person.notes = (body.notes or "").strip() or None
    session.add(person)
    session.commit()
    return s.Message(message="Pessoa salva.")
