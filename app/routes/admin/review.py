"""Revisão das sugestões do Claude, um vídeo por vez. Nada entra no catálogo sem passar por aqui."""

from fastapi import APIRouter, BackgroundTasks

from app import admin_schemas as s
from app.db import new_session
from app.models import CarStatus, EventType, Suggestion, SuggestionKind, Video, VideoStatus
from app.routes.admin.common import SessionDep, conflict, not_found, review_errors, suggestion_out, video_or_404, video_row
from app.services import catalog, frames, review_views

router = APIRouter(tags=["admin: revisão"])

CAR_FIELDS = tuple(review_views.FIELD_LABELS)


@router.get("/review", response_model=s.ReviewQueue)
def review_queue(session: SessionDep):
    q = review_views.review_queue(session)
    items = []
    for v in q.videos:
        st = q.stats.get(v.id, review_views.QueueStats())
        a = q.analyses.get(v.id)
        items.append(
            s.ReviewQueueItem(
                video=video_row(v), cars=st.cars, new=st.new, low=st.low, events=st.events,
                cost_usd=a.cost_usd if a else None,
            )
        )
    return s.ReviewQueue(videos=items, total_cost=q.total_cost, n_analyses=q.n_analyses)


@router.get("/review/next", response_model=s.NextOut)
def review_next(session: SessionDep):
    video = review_views.next_video(session)
    return s.NextOut(youtube_id=video.youtube_id if video else None)


def _group_out(g: review_views.ReviewGroup) -> s.ReviewGroupOut:
    car = None
    if g.car is not None:
        car = s.GroupCar(
            id=g.car.id,
            name=catalog.car_display_name(g.car),
            status=g.car.status,
            fields={k: getattr(g.car, k) for k in CAR_FIELDS},
            aliases=g.car_aliases,
        )
    pending = None
    if g.pending is not None:
        pv = g.pending_video
        pending = s.GroupPending(
            id=g.pending.id,
            name=catalog.identification_name(g.pending.payload.get("identification", {})),
            video=s.VideoBrief(youtube_id=pv.youtube_id, title=pv.title) if pv else None,
            video_date=pv.published_at if pv else None,
        )
    return s.ReviewGroupOut(
        key=g.key,
        title=g.title,
        rejected=g.rejected,
        low_confidence=g.low_confidence,
        review_note=g.review_note,
        car=car,
        pending=pending,
        new_car=suggestion_out(g.new_car) if g.new_car else None,
        update=suggestion_out(g.update) if g.update else None,
        aliases=[suggestion_out(a) for a in g.aliases],
        events=[suggestion_out(e) for e in g.events],
    )


@router.get("/review/{youtube_id}", response_model=s.ReviewVideo)
def review_video(session: SessionDep, youtube_id: str):
    video = video_or_404(session, youtube_id)
    analysis = review_views.latest_analysis(session, video)
    groups = review_views.groups(session, video)
    texts = [x.link_reason or "" for g in groups for x in (g.new_car, g.update) if x is not None]
    texts += [g.review_note or "" for g in groups]
    return s.ReviewVideo(
        video=video_row(video),
        analysis=(
            s.AnalysisOut(
                model=analysis.model,
                served_by_model=analysis.served_by_model,
                prompt_version=analysis.prompt_version,
                effort=analysis.effort,
                cost_usd=analysis.cost_usd,
                created_at=analysis.created_at,
            )
            if analysis
            else None
        ),
        summary=review_views.summary(analysis),
        can_approve=video.status == VideoStatus.analyzed,
        groups=[_group_out(g) for g in groups],
        warehouses=[suggestion_out(x) for x in review_views.named(session, video, SuggestionKind.new_warehouse)],
        people=[suggestion_out(x) for x in review_views.named(session, video, SuggestionKind.new_person)],
        options=s.ReviewOptions(
            field_labels=review_views.FIELD_LABELS,
            event_types=list(EventType),
            car_statuses=[c for c in CarStatus if c != CarStatus.unknown],
            warehouses=review_views.warehouse_names(session),
            low_confidence=review_views.LOW_CONFIDENCE,
        ),
        mentions={k: s.MentionOut(**vars(m)) for k, m in review_views.mentions(session, texts).items()},
    )


def _suggestion(session, suggestion_id: int) -> Suggestion:
    sg = session.get(Suggestion, suggestion_id)
    if sg is None:
        raise not_found("Sugestão não encontrada.")
    return sg


@router.post("/suggestions/{suggestion_id}/state", response_model=s.Message)
def suggestion_state(session: SessionDep, suggestion_id: int, body: s.SuggestionStateIn):
    sg = _suggestion(session, suggestion_id)
    with review_errors():
        catalog.set_suggestion_state(session, sg, body.state)
    return s.Message(message="ok")


@router.post("/suggestions/{suggestion_id}/edit", response_model=s.Message)
def suggestion_edit(session: SessionDep, suggestion_id: int, body: s.SuggestionEdit):
    """Edição inline: só os campos enviados mudam; texto vazio vira null."""
    sg = _suggestion(session, suggestion_id)
    changes = body.model_dump(mode="json", exclude_unset=True)
    for key, value in list(changes.items()):
        if isinstance(value, str):
            changes[key] = value.strip() or None
    if "people" in changes:
        changes["people"] = [p.strip() for p in changes["people"] or [] if p.strip()]
    if sg.kind == SuggestionKind.event and "type" in changes and not changes["type"]:
        changes.pop("type")  # um evento sempre tem tipo
    with review_errors():
        catalog.update_payload(session, sg, changes)
    return s.Message(message="ok")


@router.post("/review/{youtube_id}/group-state", response_model=s.Message)
def group_state(session: SessionDep, youtube_id: str, body: s.GroupStateIn):
    video = video_or_404(session, youtube_id)
    with review_errors():
        catalog.set_group_state(session, video, body.group_key, body.state)
    return s.Message(message="ok")


@router.get("/review/{youtube_id}/link-options", response_model=s.LinkOptions)
def link_options(session: SessionDep, youtube_id: str, q: str = ""):
    video = video_or_404(session, youtube_id)
    opts = review_views.link_options(session, video, q)
    return s.LinkOptions(
        cars=[s.LinkCar(id=c.id, name=name) for c, name in opts.cars],
        pendings=[
            s.LinkPending(
                id=sg.id,
                name=name,
                video_title=v.title if v else None,
                video_date=v.published_at if v else None,
            )
            for sg, name, v in opts.pendings
        ],
    )


@router.post("/review/{youtube_id}/link", response_model=s.Message)
def link_group(session: SessionDep, youtube_id: str, body: s.LinkIn):
    video = video_or_404(session, youtube_id)
    with review_errors():
        catalog.relink_group(session, video, body.group_key, body.target)
    return s.Message(message="Vínculo trocado.")


def _release_media(video_id: int) -> None:
    """Guarda os frames dos eventos aprovados e apaga o vídeo e o áudio (roda depois da resposta)."""
    with new_session() as session:
        video = session.get(Video, video_id)
        if video is not None:
            frames.release_video_media(session, video)


@router.post("/review/{youtube_id}/approve", response_model=s.ApproveOut)
def approve(session: SessionDep, background: BackgroundTasks, youtube_id: str):
    video = video_or_404(session, youtube_id)
    if video.status != VideoStatus.analyzed:
        raise conflict("Este vídeo não está aguardando revisão.")
    with review_errors():
        result = catalog.approve_video(session, video)
    background.add_task(_release_media, video.id)
    nxt = review_views.next_video(session, video)
    return s.ApproveOut(
        message=(
            f"Aprovado: {result.cars_created} carro(s) novo(s), {len(result.cars_updated)} atualizado(s), "
            f"{result.events} evento(s)."
        ),
        next=nxt.youtube_id if nxt else None,
    )


@router.post("/review/{youtube_id}/reject", response_model=s.Message)
def reject(session: SessionDep, youtube_id: str):
    video = video_or_404(session, youtube_id)
    catalog.reject_analysis(session, video)
    return s.Message(message="Análise descartada; o vídeo voltou para “Transcrito”.")
