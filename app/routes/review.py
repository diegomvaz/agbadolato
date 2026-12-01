"""Revisão das sugestões do Claude, um vídeo por vez (marco 4)."""

import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Form, Request
from fastapi.responses import HTMLResponse, Response
from sqlmodel import Session, func, select

from app.models import (
    Analysis,
    Car,
    CarAlias,
    CarStatus,
    EventType,
    Suggestion,
    SuggestionKind,
    SuggestionState,
    Video,
    VideoStatus,
    Warehouse,
)
from app.db import new_session
from app.services import catalog, frames, paths
from app.web import SessionDep, flash, get_video, not_found, templates

router = APIRouter()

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


# ---------- montagem dos dados ----------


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


def _groups(session: Session, video: Video, only_key: str | None = None) -> list[ReviewGroup]:
    stmt = select(Suggestion).where(
        Suggestion.video_id == video.id,
        Suggestion.state.in_(VISIBLE_STATES),
        Suggestion.kind.in_(
            (SuggestionKind.new_car, SuggestionKind.car_update, SuggestionKind.alias, SuggestionKind.event)
        ),
    )
    if only_key is not None:
        stmt = stmt.where(Suggestion.group_key == only_key)
    groups: dict[str, ReviewGroup] = {}
    for s in session.exec(stmt.order_by(Suggestion.id)):
        g = groups.setdefault(s.group_key, ReviewGroup(key=s.group_key))
        if s.kind == SuggestionKind.new_car:
            g.new_car = s
        elif s.kind == SuggestionKind.car_update:
            g.update = s
        elif s.kind == SuggestionKind.alias:
            g.aliases.append(s)
        else:
            g.events.append(s)
    for g in groups.values():
        g.events.sort(key=lambda e: (e.timestamp_s or 0, e.id))
        ref = g.update or next(iter(g.events + g.aliases), None)
        if g.new_car is None and ref is not None:
            if ref.target_car_id is not None:
                g.car = session.get(Car, ref.target_car_id)
                g.car_aliases = [a.alias for a in session.exec(select(CarAlias).where(CarAlias.car_id == ref.target_car_id))]
            elif ref.target_suggestion_id is not None:
                g.pending = session.get(Suggestion, ref.target_suggestion_id)
                if g.pending is not None:
                    g.pending_video = session.get(Video, g.pending.video_id)
    return sorted(groups.values(), key=lambda g: (g.first_ts, g.key))


def _named(session: Session, video: Video, kind: SuggestionKind) -> list[Suggestion]:
    return session.exec(
        select(Suggestion)
        .where(Suggestion.video_id == video.id, Suggestion.kind == kind, Suggestion.state.in_(VISIBLE_STATES))
        .order_by(Suggestion.id)
    ).all()


def _latest_analysis(session: Session, video: Video) -> Analysis | None:
    return session.exec(select(Analysis).where(Analysis.video_id == video.id).order_by(Analysis.id.desc())).first()


def _summary(analysis: Analysis | None) -> str:
    if analysis is None:
        return ""
    try:
        with open(paths.from_media(analysis.json_path), encoding="utf-8") as f:
            return json.load(f)["output"]["summary"]
    except (OSError, KeyError, ValueError):
        return ""


def _form_options(session: Session) -> dict:
    return {
        "FIELD_LABELS": FIELD_LABELS,
        "event_types": list(EventType),
        "car_statuses": [s for s in CarStatus if s != CarStatus.unknown],
        "warehouses": [w.name for w in session.exec(select(Warehouse).order_by(Warehouse.name))],
        "LOW_CONFIDENCE": LOW_CONFIDENCE,
    }


def _group_context(session: Session, video: Video, group: ReviewGroup) -> dict:
    return {"video": video, "g": group, **_form_options(session)}


def _render_group(request: Request, session: Session, video: Video, group_key: str) -> HTMLResponse:
    groups = _groups(session, video, group_key)
    if not groups:
        return HTMLResponse("")
    return templates.TemplateResponse(request, "partials/review_group.html", _group_context(session, video, groups[0]))


def _next_video(session: Session, after: Video | None = None) -> Video | None:
    stmt = select(Video).where(Video.status == VideoStatus.analyzed)
    if after is not None:
        stmt = stmt.where(Video.id != after.id)
    return session.exec(stmt.order_by(Video.published_at.nulls_last(), Video.id)).first()


# ---------- fila ----------


@router.get("/review", response_class=HTMLResponse)
def review_list(request: Request, session: SessionDep):
    videos = session.exec(
        select(Video).where(Video.status == VideoStatus.analyzed).order_by(Video.published_at.nulls_last(), Video.id)
    ).all()
    stats: dict[int, dict] = defaultdict(lambda: {"cars": 0, "new": 0, "low": 0, "events": 0})
    if videos:
        rows = session.exec(
            select(Suggestion).where(
                Suggestion.video_id.in_([v.id for v in videos]), Suggestion.state == SuggestionState.pending
            )
        )
        for s in rows:
            st = stats[s.video_id]
            if s.kind in (SuggestionKind.new_car, SuggestionKind.car_update):
                st["cars"] += 1
                st["new"] += s.kind == SuggestionKind.new_car or s.target_suggestion_id is not None
                st["low"] += s.link_confidence is not None and s.link_confidence < LOW_CONFIDENCE
            elif s.kind == SuggestionKind.event:
                st["events"] += 1
    analyses = {a.video_id: a for a in session.exec(select(Analysis).order_by(Analysis.id))}
    total_cost, n_analyses = session.exec(select(func.sum(Analysis.cost_usd), func.count(Analysis.id))).one()
    return templates.TemplateResponse(
        request,
        "review_list.html",
        {
            "active_nav": "review",
            "videos": videos,
            "stats": stats,
            "analyses": analyses,
            "total_cost": total_cost or 0,
            "n_analyses": n_analyses or 0,
        },
    )


@router.get("/review/next")
def review_next(session: SessionDep):
    video = _next_video(session)
    return Response(status_code=303, headers={"Location": f"/review/{video.youtube_id}" if video else "/review"})


# ---------- revisão de um vídeo ----------


@router.get("/review/{youtube_id}", response_class=HTMLResponse)
def review_video(request: Request, session: SessionDep, youtube_id: str):
    video = get_video(session, youtube_id)
    if video is None:
        return not_found(request)
    analysis = _latest_analysis(session, video)
    groups = _groups(session, video)
    context = {
        "active_nav": "review",
        "video": video,
        "analysis": analysis,
        "summary": _summary(analysis),
        "groups": groups,
        "warehouse_items": _named(session, video, SuggestionKind.new_warehouse),
        "person_items": _named(session, video, SuggestionKind.new_person),
        "can_approve": video.status == VideoStatus.analyzed,
        **_form_options(session),
    }
    return templates.TemplateResponse(request, "review_video.html", context)


@router.post("/suggestions/{suggestion_id}/state", response_class=HTMLResponse)
def suggestion_state(
    request: Request, session: SessionDep, suggestion_id: int, state: Annotated[SuggestionState, Form()]
):
    s = session.get(Suggestion, suggestion_id)
    if s is None:
        return not_found(request)
    try:
        catalog.set_suggestion_state(session, s, state)
    except catalog.ReviewError as e:
        return flash(request, str(e), "error", **{"HX-Retarget": "#flash", "HX-Reswap": "innerHTML"})
    video = session.get(Video, s.video_id)
    if s.kind in (SuggestionKind.new_warehouse, SuggestionKind.new_person):
        return templates.TemplateResponse(request, "partials/review_named_item.html", {"item": s, "video": video})
    return _render_group(request, session, video, s.group_key)


@router.post("/suggestions/{suggestion_id}/edit")
async def suggestion_edit(request: Request, session: SessionDep, suggestion_id: int):
    """Edição inline (HTMX, hx-trigger=change). Só os campos enviados mudam."""
    s = session.get(Suggestion, suggestion_id)
    if s is None:
        return not_found(request)
    form = await request.form()
    changes: dict = {}
    for key, raw in form.items():
        value = str(raw).strip() or None
        if key in FIELD_LABELS:
            if key == "year" and value is not None:
                value = int(value) if value.isdigit() else None
            changes[key] = value
        elif key in ("type", "description", "new_status", "new_warehouse", "name", "role"):
            changes[key] = value
        elif key == "people":
            changes[key] = [p.strip() for p in (value or "").split(",") if p.strip()]
    if s.kind == SuggestionKind.event and not changes.get("type", s.payload.get("type")):
        changes.pop("type", None)
    try:
        catalog.update_payload(session, s, changes)
    except catalog.ReviewError as e:
        return flash(request, str(e), "error", **{"HX-Retarget": "#flash", "HX-Reswap": "innerHTML"})
    return Response(status_code=204)


@router.post("/review/{youtube_id}/group-state", response_class=HTMLResponse)
def group_state(
    request: Request,
    session: SessionDep,
    youtube_id: str,
    group_key: Annotated[str, Form()],
    state: Annotated[SuggestionState, Form()],
):
    video = get_video(session, youtube_id)
    if video is None:
        return not_found(request)
    catalog.set_group_state(session, video, group_key, state)
    return _render_group(request, session, video, group_key)


@router.get("/review/{youtube_id}/link-options", response_class=HTMLResponse)
def link_options(request: Request, session: SessionDep, youtube_id: str, group_key: str, q: str = ""):
    """Busca de carros (aprovados e pendentes de outros vídeos) para trocar o vínculo de um grupo."""
    video = get_video(session, youtube_id)
    if video is None:
        return not_found(request)
    needle = catalog.normalize(q)
    aliases: dict[int, list[str]] = defaultdict(list)
    for a in session.exec(select(CarAlias)):
        aliases[a.car_id].append(a.alias)
    cars = []
    for car in session.exec(select(Car).order_by(Car.id)):
        name = catalog.car_display_name(car)
        haystack = catalog.normalize(" ".join([name, *aliases[car.id]]))
        if needle in haystack:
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
    return templates.TemplateResponse(
        request,
        "partials/review_link_options.html",
        {"video": video, "group_key": group_key, "cars": cars[:15], "pendings": pendings[:15], "q": q},
    )


@router.post("/review/{youtube_id}/link", response_class=HTMLResponse)
def link_group(
    request: Request,
    session: SessionDep,
    youtube_id: str,
    group_key: Annotated[str, Form()],
    target: Annotated[str, Form()],
):
    video = get_video(session, youtube_id)
    if video is None:
        return not_found(request)
    try:
        catalog.relink_group(session, video, group_key, target)
    except catalog.ReviewError as e:
        return flash(request, str(e), "error", **{"HX-Retarget": "#flash", "HX-Reswap": "innerHTML"})
    return _render_group(request, session, video, group_key)


def _release_media(video_id: int) -> None:
    """Guarda os frames dos eventos aprovados e apaga o vídeo e o áudio (roda depois da resposta)."""
    with new_session() as session:
        video = session.get(Video, video_id)
        if video is not None:
            frames.release_video_media(session, video)


@router.post("/review/{youtube_id}/approve", response_class=HTMLResponse)
def approve(request: Request, session: SessionDep, background: BackgroundTasks, youtube_id: str):
    video = get_video(session, youtube_id)
    if video is None:
        return not_found(request)
    if video.status != VideoStatus.analyzed:
        return flash(request, "Este vídeo não está aguardando revisão.", "error")
    try:
        result = catalog.approve_video(session, video)
    except catalog.ReviewError as e:
        return flash(request, str(e), "error")
    background.add_task(_release_media, video.id)
    nxt = _next_video(session, video)
    location = f"/review/{nxt.youtube_id}" if nxt else "/review"
    message = (
        f"Aprovado: {result.cars_created} carro(s) novo(s), {len(result.cars_updated)} atualizado(s), "
        f"{result.events} evento(s)."
    )
    return flash(request, message, **{"HX-Redirect": f"{location}?{urlencode({'ok': message})}"})


@router.post("/review/{youtube_id}/reject", response_class=HTMLResponse)
def reject(request: Request, session: SessionDep, youtube_id: str):
    video = get_video(session, youtube_id)
    if video is None:
        return not_found(request)
    catalog.reject_analysis(session, video)
    return Response(headers={"HX-Redirect": "/review"})
