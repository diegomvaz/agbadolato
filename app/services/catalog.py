"""Catálogo: estado derivado pela data do vídeo, nomes de exibição e (marco 3) aprovação."""

import unicodedata
from dataclasses import dataclass
from datetime import date

from sqlmodel import Session, select

from app.models import Car, CarEvent, CarStatus


def normalize(text: str) -> str:
    """Minúsculo, sem acento e com espaços compactados (comparações de nomes e citações)."""
    decomposed = unicodedata.normalize("NFD", text)
    no_accents = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(no_accents.lower().split())


def car_display_name(car: Car) -> str:
    parts = [car.make, car.model, car.version, str(car.year) if car.year else None, car.color]
    name = " ".join(p for p in parts if p)
    return name or car.nickname or f"Carro #{car.id}"


@dataclass
class CarState:
    status: CarStatus = CarStatus.unknown
    warehouse_id: int | None = None
    as_of: date | None = None


def states_before(session: Session, before: date | None) -> dict[int, CarState]:
    """Estado de cada carro considerando só os eventos aprovados anteriores a `before`.

    O evento de maior (event_date, timestamp_s) com novo status/galpão define o estado.
    Com `before=None`, considera todos os eventos (estado atual).
    """
    stmt = select(CarEvent).where(
        (CarEvent.new_status.is_not(None)) | (CarEvent.new_warehouse_id.is_not(None))
    )
    if before is not None:
        stmt = stmt.where(CarEvent.event_date < before)
    states: dict[int, CarState] = {}
    for event in session.exec(stmt.order_by(CarEvent.event_date, CarEvent.timestamp_s, CarEvent.id)):
        state = states.setdefault(event.car_id, CarState())
        if event.new_status is not None:
            state.status = event.new_status
        if event.new_warehouse_id is not None:
            state.warehouse_id = event.new_warehouse_id
        state.as_of = event.event_date
    return states
