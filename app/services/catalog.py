"""Catálogo: aprovação das sugestões, vínculos, mesclagem e estado derivado pela data do vídeo.

Regra 1 do CLAUDE.md: as tabelas do catálogo só recebem dados por aqui (aprovação de um vídeo)
ou por edição manual. As funções desta camada não fazem commit; quem chama decide a transação,
exceto as operações de alto nível (approve_video, reject_analysis, relink_group, merge_cars).
"""

import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import delete, update
from sqlmodel import Session, select

from app.models import (
    Car,
    CarAlias,
    CarEvent,
    CarEventPerson,
    CarPhoto,
    CarStatus,
    CarSummary,
    EventType,
    Person,
    Suggestion,
    SuggestionKind,
    SuggestionState,
    Video,
    VideoStatus,
    Warehouse,
    now,
)

CAR_FIELDS = ("make", "model", "version", "year", "color", "nickname", "plate")


class ReviewError(ValueError):
    """Operação de revisão inválida (mensagem para o usuário)."""


def normalize(text: str) -> str:
    """Minúsculo, sem acento e com espaços compactados (comparações de nomes e citações)."""
    decomposed = unicodedata.normalize("NFD", text)
    no_accents = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(no_accents.lower().split())


def car_display_name(car: Car) -> str:
    parts = [car.make, car.model, car.version, str(car.year) if car.year else None, car.color]
    name = " ".join(p for p in parts if p)
    if car.nickname:
        name = f'{name} "{car.nickname}"' if name else car.nickname
    return name or f"Carro #{car.id}"


def identification_name(ident: dict[str, Any]) -> str:
    name = " ".join(str(ident[k]) for k in ("make", "model", "version", "year", "color") if ident.get(k))
    if ident.get("nickname"):
        name = f'{name} "{ident["nickname"]}"' if name else ident["nickname"]
    return name or "(sem identificação)"


# ---------- estado derivado pela data ----------


@dataclass
class CarState:
    status: CarStatus = CarStatus.unknown
    warehouse_id: int | None = None
    as_of: date | None = None


def states_before(session: Session, before: date | None, car_ids: set[int] | None = None) -> dict[int, CarState]:
    """Estado de cada carro considerando só os eventos aprovados anteriores a `before`.

    O evento de maior (event_date, timestamp_s) com novo status/galpão define o estado.
    Com `before=None`, considera todos os eventos (estado atual).
    """
    stmt = select(CarEvent).where(
        (CarEvent.new_status.is_not(None)) | (CarEvent.new_warehouse_id.is_not(None))
    )
    if before is not None:
        stmt = stmt.where(CarEvent.event_date < before)
    if car_ids is not None:
        stmt = stmt.where(CarEvent.car_id.in_(car_ids))
    states: dict[int, CarState] = {}
    for event in session.exec(stmt.order_by(CarEvent.event_date, CarEvent.timestamp_s, CarEvent.id)):
        state = states.setdefault(event.car_id, CarState())
        if event.new_status is not None:
            state.status = event.new_status
        if event.new_warehouse_id is not None:
            state.warehouse_id = event.new_warehouse_id
        state.as_of = event.event_date
    return states


def recompute_car_state(session: Session, car_ids: set[int]) -> None:
    """Grava em Car o estado derivado do evento aprovado mais recente pela data do vídeo."""
    if not car_ids:
        return
    states = states_before(session, None, car_ids)
    for car in session.exec(select(Car).where(Car.id.in_(car_ids))):
        state = states.get(car.id, CarState())
        car.status, car.warehouse_id, car.state_as_of = state.status, state.warehouse_id, state.as_of
        car.updated_at = now()
        session.add(car)


# ---------- galpões e pessoas ----------


def get_or_create_warehouse(session: Session, name: str, cache: dict[str, Warehouse] | None = None) -> Warehouse:
    """Local pelo nome (sem diferenciar acentos e maiúsculas), criado se não existir.

    `cache` (nome normalizado -> local) evita uma consulta por chamada; precisa trazer todos os locais.
    """
    key = normalize(name)
    if cache is None:
        cache = {normalize(w.name): w for w in session.exec(select(Warehouse))}
    if key in cache:
        return cache[key]
    w = Warehouse(name=name.strip())
    session.add(w)
    session.flush()
    cache[key] = w
    return w


def merge_warehouses(session: Session, keep: Warehouse, remove: Warehouse) -> int:
    """Junta dois locais duplicados: carros, eventos e sugestões de `remove` passam para `keep`.

    Devolve quantos carros mudaram de local. Faz commit.
    """
    if keep.id == remove.id:
        raise ReviewError("Escolha dois locais diferentes.")
    cars = set(session.exec(select(Car.id).where(Car.warehouse_id == remove.id)).all())
    cars |= set(session.exec(select(CarEvent.car_id).where(CarEvent.new_warehouse_id == remove.id)).all())
    session.execute(update(CarEvent).where(CarEvent.new_warehouse_id == remove.id).values(new_warehouse_id=keep.id))
    session.execute(
        update(Suggestion)
        .where(Suggestion.kind == SuggestionKind.new_warehouse, Suggestion.result_id == remove.id)
        .values(result_id=keep.id)
    )
    if not keep.notes and remove.notes:
        keep.notes = remove.notes
        session.add(keep)
    session.flush()
    recompute_car_state(session, cars)  # o local atual vem dos eventos, que agora apontam para `keep`
    session.flush()
    session.delete(remove)
    session.commit()
    return len(cars)


def get_or_create_person(
    session: Session, name: str, role: str | None = None, cache: dict[str, Person] | None = None
) -> Person:
    """Pessoa pelo nome, criada se não existir (o papel só preenche um vazio). `cache` como no local."""
    key = normalize(name)
    if cache is None:
        cache = {normalize(p.name): p for p in session.exec(select(Person))}
    if key in cache:
        p = cache[key]
        if role and not p.role:
            p.role = role
            session.add(p)
        return p
    p = Person(name=name.strip(), role=role)
    session.add(p)
    session.flush()
    cache[key] = p
    return p


# ---------- propagação dos carros novos pendentes ----------


def _redirect_references(session: Session, new_car: Suggestion, car_id: int | None, note: str | None = None) -> None:
    """Sugestões pendentes (de qualquer vídeo) que apontavam para `new_car` passam a apontar para `car_id`.

    Com `car_id=None` (carro rejeitado), cada grupo que dependia dele ganha o próprio `new_car`,
    montado a partir da identificação que o grupo trazia.
    """
    refs = session.exec(
        select(Suggestion).where(
            Suggestion.target_suggestion_id == new_car.id,
            Suggestion.state == SuggestionState.pending,
            Suggestion.id != new_car.id,
        )
    ).all()
    if car_id is not None:
        for s in refs:
            s.target_car_id, s.target_suggestion_id = car_id, None
            session.add(s)
        return
    groups: dict[tuple[int, str], list[Suggestion]] = defaultdict(list)
    for s in refs:
        groups[(s.video_id, s.group_key)].append(s)
    for (video_id, group_key), items in groups.items():
        ident: dict[str, Any] = {}
        for s in items:
            if s.kind == SuggestionKind.car_update:
                ident.update(s.payload.get("changes", {}))
        replacement = Suggestion(
            analysis_id=items[0].analysis_id,
            video_id=video_id,
            kind=SuggestionKind.new_car,
            group_key=group_key,
            payload={"identification": {k: ident.get(k) for k in CAR_FIELDS}},
            link_confidence=0.0,
            link_reason="O carro pendente a que este grupo estava vinculado foi rejeitado.",
            review_note=note or "vínculo removido: o carro proposto foi rejeitado",
        )
        session.add(replacement)
        session.flush()
        for s in items:
            if s.kind == SuggestionKind.car_update:
                s.state = SuggestionState.superseded
            else:
                s.target_suggestion_id = replacement.id
            session.add(s)


def _resolve_cars(
    session: Session, groups: dict[str, list[Suggestion]], reviewed_at: datetime
) -> tuple[dict[str, Car], int]:
    """Carro de cada grupo: o vinculado, o carro novo pendente (deste ou de outro vídeo, aprovado agora) ou um novo.

    Os carros vinculados são lidos de uma vez, os novos são inseridos juntos e as sugestões pendentes
    (de qualquer vídeo) que apontavam para eles passam a apontar para o carro criado, numa consulta só.
    Devolve {group_key: carro} e quantos carros foram criados.
    """
    car_ids: set[int] = set()
    suggestion_ids: set[int] = set()
    for items in groups.values():
        if any(s.kind == SuggestionKind.new_car for s in items):
            continue
        head = items[0]
        if head.target_car_id is not None:
            car_ids.add(head.target_car_id)
        elif head.target_suggestion_id is not None:
            suggestion_ids.add(head.target_suggestion_id)
    cars = {c.id: c for c in session.exec(select(Car).where(Car.id.in_(car_ids)))} if car_ids else {}
    targets = (
        {t.id: t for t in session.exec(select(Suggestion).where(Suggestion.id.in_(suggestion_ids)))}
        if suggestion_ids
        else {}
    )

    created: dict[int, tuple[Suggestion, Car]] = {}  # id da sugestão new_car -> (sugestão, carro novo)

    def car_for(new_car: Suggestion) -> Car:
        if new_car.id in created:  # dois grupos apontando para o mesmo carro pendente
            return created[new_car.id][1]
        if new_car.state == SuggestionState.approved and new_car.result_id:
            car = session.get(Car, new_car.result_id)
            if car is not None:
                return car
        ident = new_car.payload.get("identification", {})
        car = Car(**{k: ident.get(k) for k in CAR_FIELDS})
        session.add(car)
        created[new_car.id] = (new_car, car)
        return car

    result: dict[str, Car] = {}
    for key, items in groups.items():
        own_new = next((s for s in items if s.kind == SuggestionKind.new_car), None)
        head = items[0]
        if own_new is not None:
            result[key] = car_for(own_new)
        elif head.target_car_id is not None:
            car = cars.get(head.target_car_id)
            if car is None:
                raise ReviewError(f"O carro #{head.target_car_id} não existe mais. Refaça o vínculo.")
            result[key] = car
        elif head.target_suggestion_id is not None:
            target = targets.get(head.target_suggestion_id)
            if target is None or target.state in (SuggestionState.rejected, SuggestionState.superseded):
                raise ReviewError("O carro pendente vinculado foi rejeitado. Refaça o vínculo.")
            result[key] = car_for(target)
        else:
            raise ReviewError("Há um grupo sem vínculo. Escolha um carro ou marque como novo.")

    session.flush()  # insere os carros novos de uma vez (e devolve os ids)
    if created:
        for new_car, car in created.values():
            new_car.state, new_car.result_id, new_car.reviewed_at = SuggestionState.approved, car.id, reviewed_at
            session.add(new_car)
        ids = list(created)
        refs = session.exec(
            select(Suggestion).where(
                Suggestion.target_suggestion_id.in_(ids),
                Suggestion.state == SuggestionState.pending,
                Suggestion.id.not_in(ids),
            )
        )
        for ref in refs:
            ref.target_car_id, ref.target_suggestion_id = created[ref.target_suggestion_id][1].id, None
            session.add(ref)
    return result, len(created)


# ---------- aprovação ----------


@dataclass
class ApprovalResult:
    cars_created: int = 0
    cars_updated: set[int] = field(default_factory=set)
    events: int = 0
    aliases: int = 0
    warehouses: int = 0
    people: int = 0


def _video_date(video: Video) -> date:
    if video.published_at is None:
        raise ReviewError("O vídeo não tem data de publicação; baixe-o de novo para obter a data exata.")
    return video.published_at.date()


def approve_video(session: Session, video: Video) -> ApprovalResult:
    """Aplica ao catálogo todas as sugestões pendentes do vídeo, numa única transação.

    O banco fica longe (VPS, pelo Tailscale): locais, pessoas e aliases são lidos uma vez, carros e eventos
    novos são inseridos em lote e as sugestões aprovadas são marcadas numa única atualização no fim.
    """
    event_date = _video_date(video)
    pending = session.exec(
        select(Suggestion)
        .where(Suggestion.video_id == video.id, Suggestion.state == SuggestionState.pending)
        .order_by(Suggestion.id)
    ).all()
    result = ApprovalResult()
    reviewed_at = now()
    warehouses = {normalize(w.name): w for w in session.exec(select(Warehouse))}
    people = {normalize(p.name): p for p in session.exec(select(Person))}
    approved: dict[int, int | None] = {}  # id da sugestão -> result_id
    try:
        with session.no_autoflush:
            for s in pending:
                if s.kind == SuggestionKind.new_warehouse:
                    approved[s.id] = get_or_create_warehouse(session, s.payload["name"], warehouses).id
                    result.warehouses += 1
                elif s.kind == SuggestionKind.new_person:
                    approved[s.id] = get_or_create_person(session, s.payload["name"], s.payload.get("role"), people).id
                    result.people += 1

            groups: dict[str, list[Suggestion]] = defaultdict(list)
            for s in pending:
                if s.kind in (SuggestionKind.new_car, SuggestionKind.car_update, SuggestionKind.alias, SuggestionKind.event):
                    groups[s.group_key].append(s)

            group_cars, result.cars_created = _resolve_cars(session, groups, reviewed_at)
            car_aliases: dict[int, set[str]] = defaultdict(set)
            for a in session.exec(select(CarAlias).where(CarAlias.car_id.in_({c.id for c in group_cars.values()}))):
                car_aliases[a.car_id].add(normalize(a.alias))

            created: list[tuple[Suggestion, CarEvent]] = []
            for key, items in groups.items():
                car = group_cars[key]
                result.cars_updated.add(car.id)
                aliases = car_aliases[car.id]
                for s in items:
                    if s.state != SuggestionState.pending:  # o new_car do grupo já foi aprovado em _resolve_cars
                        continue
                    if s.kind == SuggestionKind.car_update:
                        for k, v in s.payload.get("changes", {}).items():
                            if k in CAR_FIELDS and v is not None:
                                setattr(car, k, v)
                        car.updated_at = reviewed_at
                        session.add(car)
                        approved[s.id] = car.id
                    elif s.kind == SuggestionKind.alias:
                        alias = s.payload["alias"].strip()
                        if normalize(alias) not in aliases:
                            session.add(CarAlias(car_id=car.id, alias=alias, source_video_id=video.id))
                            aliases.add(normalize(alias))
                            result.aliases += 1
                        approved[s.id] = car.id
                    elif s.kind == SuggestionKind.event:
                        created.append((s, _new_event(session, s, car, video, event_date, warehouses)))
                        result.events += 1
                    else:
                        approved[s.id] = None

            session.flush()  # insere os eventos de uma vez (e devolve os ids)
            for s, event in created:
                approved[s.id] = event.id
                for name in dict.fromkeys(n.strip() for n in s.payload.get("people", []) if n.strip()):
                    person = get_or_create_person(session, name, cache=people)
                    session.add(CarEventPerson(event_id=event.id, person_id=person.id))
            session.flush()

        # uma atualização em lote (por chave primária) no lugar de uma por sugestão
        if approved:
            session.execute(
                update(Suggestion),
                [
                    {"id": sid, "state": SuggestionState.approved, "result_id": rid, "reviewed_at": reviewed_at}
                    for sid, rid in approved.items()
                ],
            )

        recompute_car_state(session, result.cars_updated)
        video.status, video.updated_at = VideoStatus.reviewed, reviewed_at
        session.add(video)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return result


def _new_event(
    session: Session, s: Suggestion, car: Car, video: Video, event_date: date, warehouses: dict[str, Warehouse]
) -> CarEvent:
    """O CarEvent de uma sugestão aprovada (as pessoas são ligadas depois, quando o evento tem id)."""
    p = s.payload
    warehouse = get_or_create_warehouse(session, p["new_warehouse"], warehouses) if p.get("new_warehouse") else None
    event = CarEvent(
        car_id=car.id,
        video_id=video.id,
        event_date=event_date,
        timestamp_s=s.timestamp_s or 0,
        type=EventType(p["type"]),
        description=p["description"],
        quote=s.quote or "",
        confidence=s.confidence if s.confidence is not None else 1.0,
        new_status=CarStatus(p["new_status"]) if p.get("new_status") else None,
        new_warehouse_id=warehouse.id if warehouse else None,
        suggestion_id=s.id,
    )
    session.add(event)
    return event


# ---------- ações da revisão ----------


def set_suggestion_state(session: Session, s: Suggestion, state: SuggestionState) -> None:
    """Rejeita ou reativa um item. Rejeitar um new_car rejeita o grupo e propaga para outros vídeos."""
    if s.state not in (SuggestionState.pending, SuggestionState.rejected):
        raise ReviewError("Esta sugestão já foi aplicada ou substituída.")
    targets = [s]
    if s.kind == SuggestionKind.new_car:
        targets = session.exec(
            select(Suggestion).where(
                Suggestion.video_id == s.video_id,
                Suggestion.group_key == s.group_key,
                Suggestion.state.in_((SuggestionState.pending, SuggestionState.rejected)),
            )
        ).all()
    for t in targets:
        t.state = state
        t.reviewed_at = now() if state == SuggestionState.rejected else None
        session.add(t)
    if s.kind == SuggestionKind.new_car and state == SuggestionState.rejected:
        _redirect_references(session, s, None)
    session.commit()


def set_group_state(session: Session, video: Video, group_key: str, state: SuggestionState) -> None:
    """"Ignorar este carro" (rejected) ou desfazer (pending) para todo o grupo."""
    items = session.exec(
        select(Suggestion).where(
            Suggestion.video_id == video.id,
            Suggestion.group_key == group_key,
            Suggestion.state.in_((SuggestionState.pending, SuggestionState.rejected)),
        )
    ).all()
    own_new = next((s for s in items if s.kind == SuggestionKind.new_car), None)
    if own_new is not None:
        set_suggestion_state(session, own_new, state)
        return
    for s in items:
        s.state = state
        s.reviewed_at = now() if state == SuggestionState.rejected else None
        session.add(s)
    session.commit()


def update_payload(session: Session, s: Suggestion, changes: dict[str, Any], quote: str | None = None) -> None:
    """Edição do revisor antes da aprovação (tipo, descrição, campos do carro…)."""
    if s.state != SuggestionState.pending:
        raise ReviewError("Só é possível editar sugestões pendentes.")
    payload = dict(s.payload)
    if s.kind == SuggestionKind.new_car:
        payload["identification"] = {**payload.get("identification", {}), **changes}
    elif s.kind == SuggestionKind.car_update:
        payload["changes"] = {**payload.get("changes", {}), **changes}
    else:
        payload.update(changes)
    s.payload = payload  # atribuição nova para o SQLAlchemy detectar a mudança no JSON
    if quote is not None:
        s.quote = quote
    session.add(s)
    session.commit()


def relink_group(session: Session, video: Video, group_key: str, target: str) -> None:
    """Muda o vínculo de um grupo: "car:N", "pending:N" (carro novo de outro vídeo) ou "new"."""
    items = session.exec(
        select(Suggestion).where(
            Suggestion.video_id == video.id,
            Suggestion.group_key == group_key,
            Suggestion.state == SuggestionState.pending,
        )
    ).all()
    if not items:
        raise ReviewError("Grupo não encontrado ou já revisado.")
    own_new = next((s for s in items if s.kind == SuggestionKind.new_car), None)
    update_s = next((s for s in items if s.kind == SuggestionKind.car_update), None)
    ident = dict(own_new.payload.get("identification", {})) if own_new else {}
    if update_s is not None:
        ident.update({k: v for k, v in update_s.payload.get("changes", {}).items() if v is not None})

    kind, _, num = target.partition(":")
    target_car_id = target_suggestion_id = None
    if kind == "car":
        car = session.get(Car, int(num)) if num.isdigit() else None
        if car is None:
            raise ReviewError("Carro não encontrado.")
        target_car_id = car.id
        changes = {k: v for k, v in ident.items() if v is not None and getattr(car, k) != v}
    elif kind == "pending":
        pending = session.get(Suggestion, int(num)) if num.isdigit() else None
        if pending is None or pending.kind != SuggestionKind.new_car or pending.state != SuggestionState.pending:
            raise ReviewError("Carro pendente não encontrado.")
        if pending.video_id == video.id and pending.group_key == group_key:
            raise ReviewError("Um grupo não pode apontar para ele mesmo.")
        target_suggestion_id = pending.id
        changes = {k: v for k, v in ident.items() if v is not None}
    elif kind == "new":
        if own_new is not None:
            return  # já é um carro novo
        own_new = Suggestion(
            analysis_id=items[0].analysis_id,
            video_id=video.id,
            kind=SuggestionKind.new_car,
            group_key=group_key,
            payload={"identification": {k: ident.get(k) for k in CAR_FIELDS}},
            link_confidence=1.0,
            link_reason="Marcado como carro novo na revisão.",
        )
        session.add(own_new)
        session.flush()
        for s in items:
            if s.kind == SuggestionKind.car_update:
                s.state = SuggestionState.superseded
            else:
                s.target_car_id, s.target_suggestion_id = None, own_new.id
            session.add(s)
        session.commit()
        return
    else:
        raise ReviewError("Vínculo inválido.")

    # vincular a um carro existente/pendente: o new_car deste grupo (se houver) deixa de valer
    if own_new is not None:
        own_new.state = SuggestionState.superseded
        own_new.review_note = f"vinculado na revisão a {target}"
        session.add(own_new)
        session.flush()
        if target_car_id is not None:
            _redirect_references(session, own_new, target_car_id)
        else:
            for ref in session.exec(
                select(Suggestion).where(
                    Suggestion.target_suggestion_id == own_new.id, Suggestion.state == SuggestionState.pending
                )
            ):
                ref.target_suggestion_id = target_suggestion_id
                session.add(ref)
    link = {"link_confidence": 1.0, "link_reason": "Vínculo escolhido na revisão."}
    if update_s is not None:
        update_s.payload = {"changes": changes}
        update_s.link_confidence, update_s.link_reason = link["link_confidence"], link["link_reason"]
    else:
        update_s = Suggestion(
            analysis_id=items[0].analysis_id,
            video_id=video.id,
            kind=SuggestionKind.car_update,
            group_key=group_key,
            payload={"changes": changes},
            **link,
        )
        items.append(update_s)
    for s in items:
        if s is own_new:
            continue
        s.target_car_id, s.target_suggestion_id = target_car_id, target_suggestion_id
        session.add(s)
    session.commit()


def reject_analysis(session: Session, video: Video) -> None:
    """Descarta a análise do vídeo: tudo pendente vira rejected e o vídeo volta a 'transcrito'."""
    pending = session.exec(
        select(Suggestion).where(Suggestion.video_id == video.id, Suggestion.state == SuggestionState.pending)
    ).all()
    for s in pending:
        s.state, s.reviewed_at = SuggestionState.rejected, now()
        session.add(s)
    session.flush()
    for s in pending:
        if s.kind == SuggestionKind.new_car:
            _redirect_references(session, s, None)
    video.status, video.updated_at = VideoStatus.transcribed, now()
    session.add(video)
    session.commit()


# ---------- mesclagem ----------


def merge_cars(session: Session, keep: Car, remove: Car) -> None:
    """Junta duas fichas duplicadas: aliases, eventos e sugestões vão para `keep`."""
    if keep.id == remove.id:
        raise ReviewError("Escolha dois carros diferentes.")
    for k in (*CAR_FIELDS, "chassis", "notes"):
        if getattr(keep, k) in (None, "") and getattr(remove, k) not in (None, ""):
            setattr(keep, k, getattr(remove, k))
    removed_photo = session.get(CarPhoto, remove.id)
    if removed_photo is not None:
        if session.get(CarPhoto, keep.id) is None:
            session.add(
                CarPhoto(
                    car_id=keep.id,
                    content=removed_photo.content,
                    mime=removed_photo.mime,
                    source=removed_photo.source,
                )
            )
            keep.cover_photo = remove.cover_photo
        session.delete(removed_photo)
    # o resumo do carro removido sai; o do que fica fica desatualizado sozinho (ganhou eventos)
    removed_summary = session.get(CarSummary, remove.id)
    if removed_summary is not None:
        session.delete(removed_summary)
    keep_aliases = {normalize(a.alias) for a in session.exec(select(CarAlias).where(CarAlias.car_id == keep.id))}
    for a in session.exec(select(CarAlias).where(CarAlias.car_id == remove.id)).all():
        if normalize(a.alias) in keep_aliases:
            session.delete(a)
        else:
            a.car_id = keep.id
            keep_aliases.add(normalize(a.alias))
            session.add(a)
    session.execute(update(CarEvent).where(CarEvent.car_id == remove.id).values(car_id=keep.id))
    session.execute(update(Suggestion).where(Suggestion.target_car_id == remove.id).values(target_car_id=keep.id))
    session.flush()
    session.delete(remove)
    keep.updated_at = now()
    session.add(keep)
    session.flush()
    recompute_car_state(session, {keep.id})
    session.commit()


def delete_event(session: Session, event: CarEvent) -> None:
    session.execute(delete(CarEventPerson).where(CarEventPerson.event_id == event.id))
    car_id = event.car_id
    session.delete(event)
    session.flush()
    recompute_car_state(session, {car_id})
    session.commit()


# ---------- separar fichas (dois carros que viraram um) ----------


def move_event(session: Session, event: CarEvent, target: Car) -> None:
    """Passa um evento para outro carro; o status e o local dos dois são recalculados."""
    if event.car_id == target.id:
        raise ReviewError("O evento já é deste carro.")
    source_id = event.car_id
    event.car_id = target.id
    session.add(event)
    if event.suggestion_id is not None:  # a sugestão aprovada passa a apontar para o carro certo
        session.execute(
            update(Suggestion).where(Suggestion.id == event.suggestion_id).values(target_car_id=target.id)
        )
    session.flush()
    recompute_car_state(session, {source_id, target.id})
    session.commit()


def move_alias(session: Session, alias: CarAlias, target: Car) -> None:
    """Passa um alias para outro carro (se o outro já tem o mesmo alias, este só é removido)."""
    if alias.car_id == target.id:
        raise ReviewError("O alias já é deste carro.")
    existing = {normalize(a.alias) for a in session.exec(select(CarAlias).where(CarAlias.car_id == target.id))}
    if normalize(alias.alias) in existing:
        session.delete(alias)
    else:
        alias.car_id = target.id
        session.add(alias)
    session.commit()
