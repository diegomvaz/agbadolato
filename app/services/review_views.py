"""Consultas da revisão: sugestões de um vídeo agrupadas por carro, fila de revisão e busca de vínculos.

Só leem o banco (e o analysis.json, para o resumo). As ações ficam em `services/catalog.py`.
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from sqlmodel import Session, func, select

from app.models import Analysis, Car, CarAlias, Suggestion, SuggestionKind, SuggestionState, Video, VideoStatus, Warehouse
from app.services import catalog, catalog_views, paths

LOW_CONFIDENCE = 0.7
VISIBLE_STATES = (SuggestionState.pending, SuggestionState.rejected)
FIELD_LABELS = {
    "make": "Marca",
    "model": "Modelo",
    "version": "Versão",
    "year": "Ano",
    "color": "Cor",
    "nickname": "Apelido",
    "plate": "Placa",
}


@dataclass
class ReviewGroup:
    key: str
    new_car: Suggestion | None = None  # carro novo proposto neste vídeo
    update: Suggestion | None = None  # vínculo com carro existente/pendente + campos citados
    aliases: list[Suggestion] = field(default_factory=list)
    events: list[Suggestion] = field(default_factory=list)
    car: Car | None = None
    car_aliases: list[str] = field(default_factory=list)
    pending: Suggestion | None = None  # carro novo proposto em outro vídeo
    pending_video: Video | None = None

    @property
    def head(self) -> Suggestion | None:
        return self.new_car or self.update

    @property
    def rejected(self) -> bool:
        items = [s for s in (self.new_car, self.update, *self.aliases, *self.events) if s is not None]
        return bool(items) and all(s.state == SuggestionState.rejected for s in items)

    @property
    def low_confidence(self) -> bool:
        head = self.head
        return head is not None and head.link_confidence is not None and head.link_confidence < LOW_CONFIDENCE

    @property
    def first_ts(self) -> int:
        return min((e.timestamp_s or 0 for e in self.events), default=10**9)

    @property
    def title(self) -> str:
        if self.car is not None:
            return catalog.car_display_name(self.car)
        if self.new_car is not None:
            return catalog.identification_name(self.new_car.payload.get("identification", {}))
        if self.pending is not None:
            return catalog.identification_name(self.pending.payload.get("identification", {}))
        return "(carro sem vínculo)"

    @property
    def review_note(self) -> str | None:
        return next((s.review_note for s in (self.new_car, self.update) if s is not None and s.review_note), None)


def groups(session: Session, video: Video) -> list[ReviewGroup]:
    stmt = select(Suggestion).where(
        Suggestion.video_id == video.id,
        Suggestion.state.in_(VISIBLE_STATES),
        Suggestion.kind.in_(
            (SuggestionKind.new_car, SuggestionKind.car_update, SuggestionKind.alias, SuggestionKind.event)
        ),
    )
    result: dict[str, ReviewGroup] = {}
    for s in session.exec(stmt.order_by(Suggestion.id)):
        g = result.setdefault(s.group_key, ReviewGroup(key=s.group_key))
        if s.kind == SuggestionKind.new_car:
            g.new_car = s
        elif s.kind == SuggestionKind.car_update:
            g.update = s
        elif s.kind == SuggestionKind.alias:
            g.aliases.append(s)
        else:
            g.events.append(s)
    # o vínculo de cada grupo vem da primeira sugestão com alvo; carros, aliases e pendentes são lidos
    # de uma vez (o banco fica longe: uma consulta por grupo deixava a tela lenta)
    refs: dict[str, Suggestion] = {}
    for g in result.values():
        g.events.sort(key=lambda e: (e.timestamp_s or 0, e.id))
        ref = g.update or next(iter(g.events + g.aliases), None)
        if g.new_car is None and ref is not None:
            refs[g.key] = ref
    car_ids = {r.target_car_id for r in refs.values() if r.target_car_id is not None}
    pending_ids = {r.target_suggestion_id for r in refs.values() if r.target_car_id is None and r.target_suggestion_id}
    cars = {c.id: c for c in session.exec(select(Car).where(Car.id.in_(car_ids)))} if car_ids else {}
    aliases: dict[int, list[str]] = defaultdict(list)
    if car_ids:
        for a in session.exec(select(CarAlias).where(CarAlias.car_id.in_(car_ids)).order_by(CarAlias.id)):
            aliases[a.car_id].append(a.alias)
    pendings = (
        {p.id: p for p in session.exec(select(Suggestion).where(Suggestion.id.in_(pending_ids)))} if pending_ids else {}
    )
    video_ids = {p.video_id for p in pendings.values()}
    videos = {v.id: v for v in session.exec(select(Video).where(Video.id.in_(video_ids)))} if video_ids else {}
    for key, ref in refs.items():
        g = result[key]
        if ref.target_car_id is not None:
            g.car = cars.get(ref.target_car_id)
            g.car_aliases = aliases.get(ref.target_car_id, [])
        elif ref.target_suggestion_id is not None:
            g.pending = pendings.get(ref.target_suggestion_id)
            if g.pending is not None:
                g.pending_video = videos.get(g.pending.video_id)
    return sorted(result.values(), key=lambda g: (g.first_ts, g.key))


def named(session: Session, video: Video, kind: SuggestionKind) -> list[Suggestion]:
    return list(
        session.exec(
            select(Suggestion)
            .where(Suggestion.video_id == video.id, Suggestion.kind == kind, Suggestion.state.in_(VISIBLE_STATES))
            .order_by(Suggestion.id)
        ).all()
    )


def latest_analysis(session: Session, video: Video) -> Analysis | None:
    return session.exec(select(Analysis).where(Analysis.video_id == video.id).order_by(Analysis.id.desc())).first()


def summary(analysis: Analysis | None) -> str:
    if analysis is None:
        return ""
    try:
        with open(paths.from_media(analysis.json_path), encoding="utf-8") as f:
            return json.load(f)["output"]["summary"]
    except (OSError, KeyError, ValueError):
        return ""


def warehouse_names(session: Session) -> list[str]:
    return list(session.exec(select(Warehouse.name).order_by(Warehouse.name)).all())


def next_video(session: Session, after: Video | None = None) -> Video | None:
    stmt = select(Video).where(Video.status == VideoStatus.analyzed)
    if after is not None:
        stmt = stmt.where(Video.id != after.id)
    return session.exec(stmt.order_by(Video.published_at.nulls_last(), Video.id)).first()


# ---------- fila de revisão ----------


@dataclass
class QueueStats:
    cars: int = 0
    new: int = 0
    low: int = 0
    events: int = 0


@dataclass
class ReviewQueue:
    videos: list[Video]
    stats: dict[int, QueueStats]
    analyses: dict[int, Analysis]
    total_cost: float
    n_analyses: int


def review_queue(session: Session) -> ReviewQueue:
    videos = list(
        session.exec(
            select(Video)
            .where(Video.status == VideoStatus.analyzed)
            .order_by(Video.published_at.nulls_last(), Video.id)
        ).all()
    )
    stats: dict[int, QueueStats] = defaultdict(QueueStats)
    if videos:
        rows = session.exec(
            select(Suggestion).where(
                Suggestion.video_id.in_([v.id for v in videos]), Suggestion.state == SuggestionState.pending
            )
        )
        for s in rows:
            st = stats[s.video_id]
            if s.kind in (SuggestionKind.new_car, SuggestionKind.car_update):
                st.cars += 1
                st.new += s.kind == SuggestionKind.new_car or s.target_suggestion_id is not None
                st.low += s.link_confidence is not None and s.link_confidence < LOW_CONFIDENCE
            elif s.kind == SuggestionKind.event:
                st.events += 1
    analyses = {a.video_id: a for a in session.exec(select(Analysis).order_by(Analysis.id))}
    total_cost, n_analyses = session.exec(select(func.sum(Analysis.cost_usd), func.count(Analysis.id))).one()
    return ReviewQueue(videos, dict(stats), analyses, total_cost or 0.0, n_analyses or 0)


# ---------- busca de vínculo ----------


@dataclass
class LinkOptions:
    cars: list[tuple[Car, str]]
    pendings: list[tuple[Suggestion, str, Video | None]]


def link_options(session: Session, video: Video, q: str, limit: int = 15) -> LinkOptions:
    """Carros aprovados (por nome ou alias) e carros novos pendentes de outros vídeos."""
    needle = catalog.normalize(q)
    aliases: dict[int, list[str]] = defaultdict(list)
    for a in session.exec(select(CarAlias)):
        aliases[a.car_id].append(a.alias)
    cars = []
    for car in session.exec(select(Car).order_by(Car.id)):
        name = catalog.car_display_name(car)
        if needle in catalog.normalize(" ".join([name, *aliases[car.id]])):
            cars.append((car, name))
    pendings = []
    for s in session.exec(
        select(Suggestion).where(
            Suggestion.kind == SuggestionKind.new_car,
            Suggestion.state == SuggestionState.pending,
            Suggestion.video_id != video.id,
        )
    ):
        name = catalog.identification_name(s.payload.get("identification", {}))
        if needle in catalog.normalize(name):
            pendings.append((s, name, session.get(Video, s.video_id)))
    return LinkOptions(cars[:limit], pendings[:limit])


# ---------- carros citados nos textos da análise ----------

# o Claude cita os carros pelo código que recebe no catálogo ("car:62", "pending:15")
MENTION = re.compile(r"\b(car|pending):(\d+)\b")


@dataclass
class Mention:
    kind: str  # "car" ou "pending"
    id: int
    name: str
    status: str | None = None
    warehouse: str | None = None
    image: str | None = None
    video_title: str | None = None  # carro novo pendente: vídeo em que foi proposto
    video_date: datetime | None = None


def mentions(session: Session, texts: list[str]) -> dict[str, Mention]:
    """Resolve os códigos citados nos textos ({"car:62": Mention, ...}); códigos inexistentes ficam de fora."""
    car_ids: set[int] = set()
    pending_ids: set[int] = set()
    for text in texts:
        for kind, num in MENTION.findall(text or ""):
            (car_ids if kind == "car" else pending_ids).add(int(num))
    result: dict[str, Mention] = {}
    if car_ids:
        cars = session.exec(select(Car).where(Car.id.in_(car_ids))).all()
        for row in catalog_views.car_rows(session, list(cars)):
            c = row.car
            result[f"car:{c.id}"] = Mention(
                "car", c.id, row.name, status=c.status.value, warehouse=row.warehouse, image=row.image
            )
    if pending_ids:
        sugs = session.exec(
            select(Suggestion).where(Suggestion.id.in_(pending_ids), Suggestion.kind == SuggestionKind.new_car)
        ).all()
        videos = {v.id: v for v in session.exec(select(Video).where(Video.id.in_({x.video_id for x in sugs})))}
        for x in sugs:
            v = videos.get(x.video_id)
            result[f"pending:{x.id}"] = Mention(
                "pending", x.id, catalog.identification_name(x.payload.get("identification", {})),
                video_title=v.title if v else None, video_date=v.published_at if v else None,
            )
    return result
