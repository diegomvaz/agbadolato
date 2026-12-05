"""API do admin (/api/admin): leituras, revisão completa de um vídeo, catálogo, fila e backup.

Cada teste cria os próprios dados (ids aleatórios), então pode rodar várias vezes no mesmo banco de teste.
"""

import uuid
from datetime import datetime

from sqlmodel import select

from app.models import (
    Analysis,
    Car,
    CarAlias,
    CarEvent,
    CarStatus,
    Job,
    JobStatus,
    Person,
    Suggestion,
    SuggestionKind,
    SuggestionState,
    Video,
    VideoStatus,
    Warehouse,
)


def _yid() -> str:
    return "t" + uuid.uuid4().hex[:10]


def _video(session, status=VideoStatus.discovered, members_only=False, **kw) -> Video:
    yid = _yid()
    v = Video(
        youtube_id=yid,
        title=f"Vídeo de teste {yid}",
        url=f"https://www.youtube.com/watch?v={yid}",
        published_at=datetime(2026, 1, 15, 12, 0),
        published_at_exact=True,
        duration_s=600,
        status=status,
        members_only=members_only,
        **kw,
    )
    session.add(v)
    session.commit()
    session.refresh(v)
    return v


def _analyzed_video(session) -> Video:
    """Vídeo aguardando revisão com: um carro novo (2 eventos, 1 alias), um local e uma pessoa novos."""
    v = _video(session, VideoStatus.analyzed)
    a = Analysis(video_id=v.id, model="teste", prompt_version="t", effort="medium", json_path="nada.json")
    session.add(a)
    session.flush()
    new_car = Suggestion(
        analysis_id=a.id,
        video_id=v.id,
        kind=SuggestionKind.new_car,
        group_key="new:1",
        payload={"identification": {"make": "Dodge", "model": "Dart", "year": 1971, "color": "vermelho"}},
        link_confidence=0.9,
        link_reason="carro novo",
    )
    session.add(new_car)
    session.flush()
    target = {"target_suggestion_id": new_car.id}
    wname, pname = f"Galpão teste {v.youtube_id}", f"Fulano {v.youtube_id}"
    session.add_all(
        [
            Suggestion(analysis_id=a.id, video_id=v.id, kind=SuggestionKind.alias, group_key="new:1", payload={"alias": "o Dart de teste"}, **target),
            Suggestion(
                analysis_id=a.id, video_id=v.id, kind=SuggestionKind.event, group_key="new:1", timestamp_s=30, quote="o dart chegou",
                confidence=0.9,
                payload={"type": "acquisition", "description": "Chegou", "new_status": "restoration_queue", "new_warehouse": wname, "people": [pname]},
                **target,
            ),
            Suggestion(
                analysis_id=a.id, video_id=v.id, kind=SuggestionKind.event, group_key="new:1", timestamp_s=90, quote="tem ferrugem",
                confidence=0.8,
                payload={"type": "problem", "description": "Ferrugem", "new_status": None, "new_warehouse": None, "people": []},
                **target,
            ),
            Suggestion(analysis_id=a.id, video_id=v.id, kind=SuggestionKind.new_warehouse, group_key="new_warehouse", payload={"name": wname}),
            Suggestion(analysis_id=a.id, video_id=v.id, kind=SuggestionKind.new_person, group_key="new_person", payload={"name": pname, "role": "mecânico"}),
        ]
    )
    session.commit()
    return v


# ---------- leituras e montagem ----------


def test_public_app_has_no_admin_api(monkeypatch):
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setattr(get_settings(), "public_mode", True)
    public = TestClient(create_app())
    assert public.get("/api/admin/status").status_code == 404
    assert public.post("/api/admin/sync").status_code in (404, 405)


def test_status_and_backup(client):
    st = client.get("/api/admin/status").json()
    assert set(st) == {"review_count", "worker"}
    b = client.get("/api/admin/backup").json()
    assert b["is_postgres"] is True and "***" in b["database"]


def test_videos_filters_and_detail(client, session):
    normal, members = _video(session), _video(session, members_only=True)
    q = "Vídeo de teste"
    hide = client.get("/api/admin/videos", params={"q": q, "members": "hide"}).json()
    only = client.get("/api/admin/videos", params={"q": q, "members": "only"}).json()
    assert normal.youtube_id in {v["youtube_id"] for v in hide["videos"]}
    assert members.youtube_id not in {v["youtube_id"] for v in hide["videos"]}
    assert all(v["members_only"] for v in only["videos"])
    assert hide["total_videos"] + only["total_videos"] == client.get("/api/admin/videos").json()["total_videos"]
    d = client.get(f"/api/admin/videos/{normal.youtube_id}").json()
    assert d["video"]["title"] == normal.title and d["transcript"] is None and d["segments"] == []
    assert client.get("/api/admin/videos/naoexiste").status_code == 404


def test_members_only_cannot_download(client, session):
    v = _video(session, members_only=True)
    r = client.post(f"/api/admin/videos/{v.youtube_id}/download", json={"force": False})
    assert r.status_code == 409 and "membros" in r.json()["detail"]
    r = client.post("/api/admin/videos/process", json={"ids": [v.youtube_id]})
    assert "pulado" in r.json()["message"]


def test_transcribe_and_analyze_need_files(client, session):
    v = _video(session)
    assert client.post(f"/api/admin/videos/{v.youtube_id}/transcribe", json={}).status_code == 409
    assert client.post(f"/api/admin/videos/{v.youtube_id}/analyze", json={}).status_code == 409
    est = client.post("/api/admin/videos/analyze/estimate", json={"ids": [v.youtube_id]}).json()
    assert est["n_selected"] == 1 and est["n_videos"] == 0


def test_download_enqueues_and_cancel(client, session):
    v = _video(session)
    assert client.post(f"/api/admin/videos/{v.youtube_id}/download", json={}).status_code == 200
    detail = client.get(f"/api/admin/videos/{v.youtube_id}").json()
    job = detail["video"]["job"]
    assert job and job["type"] == "download" and job["status"] == "queued"
    assert job["id"] in {j["id"] for j in client.get("/api/admin/jobs").json()["queued"]}
    assert client.post(f"/api/admin/jobs/{job['id']}/cancel").status_code == 200
    session.expire_all()
    assert session.get(Job, job["id"]).status == JobStatus.canceled
    assert client.post(f"/api/admin/jobs/{job['id']}/retry").status_code == 200
    retried = session.exec(select(Job).where(Job.video_id == v.id, Job.status == JobStatus.queued)).first()
    client.post(f"/api/admin/jobs/{retried.id}/cancel")


# ---------- revisão ----------


def test_review_edit_and_approve(client, session):
    v = _analyzed_video(session)
    yid = v.youtube_id
    assert yid in {x["video"]["youtube_id"] for x in client.get("/api/admin/review").json()["videos"]}

    r = client.get(f"/api/admin/review/{yid}").json()
    assert r["can_approve"] and len(r["groups"]) == 1
    g = r["groups"][0]
    assert g["new_car"]["payload"]["identification"]["model"] == "Dart" and len(g["events"]) == 2
    assert len(r["warehouses"]) == 1 and len(r["people"]) == 1

    # edição inline: ano, tipo do evento, pessoas; texto vazio vira null
    assert client.post(f"/api/admin/suggestions/{g['new_car']['id']}/edit", json={"year": 1972, "color": "  "}).status_code == 200
    ev1, ev2 = g["events"]
    client.post(f"/api/admin/suggestions/{ev1['id']}/edit", json={"type": "maintenance", "people": [" Beltrano ", ""]})
    session.expire_all()
    ident = session.get(Suggestion, g["new_car"]["id"]).payload["identification"]
    assert ident["year"] == 1972 and ident["color"] is None
    assert session.get(Suggestion, ev1["id"]).payload["people"] == ["Beltrano"]
    assert client.post(f"/api/admin/suggestions/{ev1['id']}/edit", json={"type": "nao_existe"}).status_code == 422

    # rejeita o segundo evento e o alias; depois restaura o alias
    client.post(f"/api/admin/suggestions/{ev2['id']}/state", json={"state": "rejected"})
    alias = g["aliases"][0]
    client.post(f"/api/admin/suggestions/{alias['id']}/state", json={"state": "rejected"})
    client.post(f"/api/admin/suggestions/{alias['id']}/state", json={"state": "pending"})

    # ignorar o carro e desfazer
    client.post(f"/api/admin/review/{yid}/group-state", json={"group_key": "new:1", "state": "rejected"})
    assert client.get(f"/api/admin/review/{yid}").json()["groups"][0]["rejected"] is True
    client.post(f"/api/admin/review/{yid}/group-state", json={"group_key": "new:1", "state": "pending"})
    # desfazer restaura o grupo inteiro: rejeita o evento 2 de novo
    client.post(f"/api/admin/suggestions/{ev2['id']}/state", json={"state": "rejected"})

    opts = client.get(f"/api/admin/review/{yid}/link-options", params={"q": "dart"}).json()
    assert "cars" in opts and "pendings" in opts

    res = client.post(f"/api/admin/review/{yid}/approve")
    assert res.status_code == 200 and "1 carro(s) novo(s)" in res.json()["message"]
    session.expire_all()
    assert session.get(Video, v.id).status == VideoStatus.reviewed
    car_id = session.get(Suggestion, g["new_car"]["id"]).result_id
    car = session.get(Car, car_id)
    assert (car.model, car.year, car.status) == ("Dart", 1972, CarStatus.restoration_queue)
    events = session.exec(select(CarEvent).where(CarEvent.car_id == car_id)).all()
    assert [e.type.value for e in events] == ["maintenance"]
    assert session.exec(select(CarAlias).where(CarAlias.car_id == car_id)).first().alias == "o Dart de teste"
    assert session.exec(select(Warehouse).where(Warehouse.name == f"Galpão teste {yid}")).first() is not None
    # aprovar de novo não pode
    assert client.post(f"/api/admin/review/{yid}/approve").status_code == 409

    # a ficha aparece no admin com os aliases e o evento
    ac = client.get(f"/api/admin/cars/{car_id}").json()
    assert ac["car"]["model"] == "Dart" and ac["alias_items"][0]["alias"] == "o Dart de teste"
    assert len(ac["car"]["timeline"]) == 1


def test_review_relink_and_reject(client, session):
    v = _analyzed_video(session)
    yid = v.youtube_id
    existing = Car(make="Ford", model="Galaxie", year=1970)
    session.add(existing)
    session.commit()

    r = client.post(f"/api/admin/review/{yid}/link", json={"group_key": "new:1", "target": f"car:{existing.id}"})
    assert r.status_code == 200
    g = client.get(f"/api/admin/review/{yid}").json()["groups"][0]
    assert g["car"]["id"] == existing.id and g["new_car"] is None
    assert g["update"]["payload"]["changes"]["model"] == "Dart"  # campos citados que diferem do carro

    assert client.post(f"/api/admin/review/{yid}/link", json={"group_key": "new:1", "target": "car:999999999"}).status_code == 409
    assert client.post(f"/api/admin/review/{yid}/link", json={"group_key": "new:1", "target": "new"}).status_code == 200
    assert client.get(f"/api/admin/review/{yid}").json()["groups"][0]["new_car"] is not None

    assert client.post(f"/api/admin/review/{yid}/reject").status_code == 200
    session.expire_all()
    assert session.get(Video, v.id).status == VideoStatus.transcribed
    pending = session.exec(select(Suggestion).where(Suggestion.video_id == v.id, Suggestion.state == SuggestionState.pending)).all()
    assert pending == []


# ---------- catálogo ----------


def test_cars_crud_aliases_merge(client, session):
    assert client.post("/api/admin/cars", json={"notes": "só nota"}).status_code == 409
    a = client.post("/api/admin/cars", json={"make": "Simca", "model": "Chambord", "year": 1962}).json()["id"]
    b = client.post("/api/admin/cars", json={"make": "Simca", "model": "Chambord", "color": "azul"}).json()["id"]

    assert client.post(f"/api/admin/cars/{a}", json={"version": " Présidence ", "plate": ""}).status_code == 200
    session.expire_all()
    car = session.get(Car, a)
    assert (car.version, car.plate, car.year) == ("Présidence", None, 1962)

    assert client.post(f"/api/admin/cars/{a}/aliases", json={"alias": "o Simca"}).status_code == 200
    assert client.post(f"/api/admin/cars/{a}/aliases", json={"alias": "O SIMCA"}).status_code == 409
    client.post(f"/api/admin/cars/{b}/aliases", json={"alias": "o Chambord azul"})
    alias_b = client.get(f"/api/admin/cars/{b}").json()["alias_items"][0]

    listed = client.get("/api/admin/cars", params={"q": "chambord"}).json()
    assert {a, b} <= {c["id"] for c in listed}

    assert client.post(f"/api/admin/cars/{a}/merge", json={"other_id": a}).status_code == 409
    assert client.post(f"/api/admin/cars/{a}/merge", json={"other_id": b}).status_code == 200
    session.expire_all()
    assert session.get(Car, b) is None
    merged = session.get(Car, a)
    assert merged.color == "azul"  # campo vazio veio da ficha apagada
    assert {x.alias for x in session.exec(select(CarAlias).where(CarAlias.car_id == a))} == {"o Simca", "o Chambord azul"}

    assert client.delete(f"/api/admin/cars/{a}/aliases/{alias_b['id']}").status_code == 200
    assert client.delete(f"/api/admin/cars/{a}/aliases/{alias_b['id']}").status_code == 404
    assert client.get(f"/api/admin/cars/{a}/frames").json() == []
    assert client.post(f"/api/admin/cars/{a}/cover", json={"frame": "invalido.jpg"}).status_code == 409
    assert client.post(f"/api/admin/cars/{a}/cover", json={"frame": None}).status_code == 200
    assert client.get("/api/admin/cars/999999999").status_code == 404


def test_delete_event_recomputes_state(client, session):
    v = _analyzed_video(session)
    client.post(f"/api/admin/review/{v.youtube_id}/approve")
    session.expire_all()
    car_id = session.exec(
        select(Suggestion.result_id).where(Suggestion.video_id == v.id, Suggestion.kind == SuggestionKind.new_car)
    ).one()
    first_id = session.exec(select(CarEvent.id).where(CarEvent.car_id == car_id).order_by(CarEvent.timestamp_s)).first()
    assert session.get(Car, car_id).status == CarStatus.restoration_queue
    assert client.delete(f"/api/admin/events/{first_id}").status_code == 200
    session.expire_all()
    assert session.get(Car, car_id).status == CarStatus.unknown
    assert client.delete(f"/api/admin/events/{first_id}").status_code == 404


def test_warehouses_and_people(client, session):
    suffix = uuid.uuid4().hex[:6]
    w1, w2 = Warehouse(name=f"Local A {suffix}"), Warehouse(name=f"Local B {suffix}")
    p1, p2 = Person(name=f"Pessoa A {suffix}"), Person(name=f"Pessoa B {suffix}")
    session.add_all([w1, w2, p1, p2])
    session.commit()
    w1_id, w2_id, w2_name, p1_id, p1_name, p2_name = w1.id, w2.id, w2.name, p1.id, p1.name, p2.name

    assert client.post(f"/api/admin/warehouses/{w1_id}", json={"name": w2_name}).status_code == 409
    assert client.post(f"/api/admin/warehouses/{w1_id}", json={"name": f"Local A2 {suffix}", "notes": " perto "}).status_code == 200
    assert client.post(f"/api/admin/warehouses/{w1_id}/merge", json={"other_id": w2_id}).status_code == 200
    session.expire_all()
    assert session.get(Warehouse, w2_id) is None and session.get(Warehouse, w1_id).notes == "perto"

    assert client.post(f"/api/admin/people/{p1_id}", json={"name": p2_name}).status_code == 409
    assert client.post(f"/api/admin/people/{p1_id}", json={"name": p1_name, "role": "funileiro", "notes": ""}).status_code == 200
    session.expire_all()
    person = session.get(Person, p1_id)
    assert (person.role, person.notes) == ("funileiro", None)


def test_move_event_and_alias_between_cars(client, session):
    """Separar fichas: dois carros iguais que viraram uma ficha só."""
    v = _analyzed_video(session)
    client.post(f"/api/admin/review/{v.youtube_id}/approve")
    session.expire_all()
    source_id = session.exec(
        select(Suggestion.result_id).where(Suggestion.video_id == v.id, Suggestion.kind == SuggestionKind.new_car)
    ).one()
    target_id = client.post("/api/admin/cars", json={"make": "Dodge", "model": "Dart", "color": "verde"}).json()["id"]
    first = session.exec(select(CarEvent).where(CarEvent.car_id == source_id).order_by(CarEvent.timestamp_s)).first()
    first_id, suggestion_id = first.id, first.suggestion_id

    assert client.post(f"/api/admin/events/{first_id}/move", json={"car_id": source_id}).status_code == 409
    assert client.post(f"/api/admin/events/{first_id}/move", json={"car_id": 999999999}).status_code == 404
    assert client.post(f"/api/admin/events/{first_id}/move", json={"car_id": target_id}).status_code == 200
    session.expire_all()
    assert session.get(CarEvent, first_id).car_id == target_id
    assert session.get(Suggestion, suggestion_id).target_car_id == target_id
    # o estado vem do evento: o destino ganha o status, a origem perde
    assert session.get(Car, target_id).status == CarStatus.restoration_queue
    assert session.get(Car, source_id).status == CarStatus.unknown

    alias = session.exec(select(CarAlias).where(CarAlias.car_id == source_id)).first()
    alias_id, alias_text = alias.id, alias.alias
    assert client.post(f"/api/admin/cars/{target_id}/aliases/{alias_id}/move", json={"car_id": source_id}).status_code == 404
    assert client.post(f"/api/admin/cars/{source_id}/aliases/{alias_id}/move", json={"car_id": target_id}).status_code == 200
    session.expire_all()
    assert session.get(CarAlias, alias_id).car_id == target_id
    # mover para um carro que já tem o mesmo alias só remove o repetido
    client.post(f"/api/admin/cars/{source_id}/aliases", json={"alias": alias_text})
    dup_id = session.exec(select(CarAlias.id).where(CarAlias.car_id == source_id, CarAlias.alias == alias_text)).one()
    assert client.post(f"/api/admin/cars/{source_id}/aliases/{dup_id}/move", json={"car_id": target_id}).status_code == 200
    session.expire_all()
    assert session.get(CarAlias, dup_id) is None


def test_cars_year_filter(client, session):
    car = Car(make="Simca", model="Esplanada", year=1967)
    nameless = Car(make="Simca", model="Esplanada")
    session.add_all([car, nameless])
    session.commit()
    assert 1967 in client.get("/api/meta").json()["years"]
    by_year = client.get("/api/admin/cars", params={"year": "1967"}).json()
    assert car.id in {c["id"] for c in by_year} and all(c["year"] == 1967 for c in by_year)
    no_year = client.get("/api/admin/cars", params={"year": "none"}).json()
    assert nameless.id in {c["id"] for c in no_year} and all(c["year"] is None for c in no_year)
    # combina com os outros filtros
    both = client.get("/api/admin/cars", params={"year": "1967", "q": "esplanada"}).json()
    assert car.id in {c["id"] for c in both}


def test_review_mentions_resolve_car_codes(client, session):
    """Os códigos car:N / pending:N citados nos textos da análise chegam resolvidos (nome, status, local)."""
    v = _analyzed_video(session)
    other = Car(make="Simca", model="Alvorada", version="fase 2")
    session.add(other)
    session.commit()
    new_car = session.exec(select(Suggestion).where(Suggestion.video_id == v.id, Suggestion.kind == SuggestionKind.new_car)).one()
    new_car.link_reason = f"Parecido com o Alvorada (car:{other.id}) e com pending:{new_car.id}; car:999999999 não existe."
    session.add(new_car)
    session.commit()

    r = client.get(f"/api/admin/review/{v.youtube_id}").json()
    m = r["mentions"]
    assert m[f"car:{other.id}"]["name"] == "Simca Alvorada fase 2" and m[f"car:{other.id}"]["kind"] == "car"
    assert m[f"pending:{new_car.id}"]["kind"] == "pending" and "Dart" in m[f"pending:{new_car.id}"]["name"]
    assert "car:999999999" not in m


def test_car_summary_lifecycle(client, session, monkeypatch):
    """Resumo: gerado (Claude simulado), desatualizado quando os eventos mudam, editado à mão, removido, mesclado."""
    from app.services import summarizer

    calls = []

    def fake_claude(car_input, model=None):
        calls.append(car_input.car_id)
        return summarizer.SummaryResult(f"Crônica {len(calls)}.\n\nSegundo parágrafo.", "teste", 100, 50, 0.01, 0.1)

    monkeypatch.setattr(summarizer, "call_claude", fake_claude)
    v = _analyzed_video(session)
    client.post(f"/api/admin/review/{v.youtube_id}/approve")
    session.expire_all()
    car_id = session.exec(
        select(Suggestion.result_id).where(Suggestion.video_id == v.id, Suggestion.kind == SuggestionKind.new_car)
    ).one()

    # carro novo: sem resumo, aparece como pendente e o público não mostra nada
    s = client.get(f"/api/admin/cars/{car_id}").json()["summary"]
    assert (s["text"], s["stale"], s["current_events"]) == (None, True, 2)
    assert car_id in client.get("/api/admin/summaries").json()["stale_ids"]
    assert client.get(f"/api/cars/{car_id}").json()["summary"] is None

    # gerar só este carro (o lote do banco de teste pode ter outros carros)
    assert client.post(f"/api/admin/cars/{car_id}/summary/generate").status_code == 200
    s = client.get(f"/api/admin/cars/{car_id}").json()["summary"]
    assert (s["stale"], s["edited"], s["events"]) == (False, False, 2)
    pub = client.get(f"/api/cars/{car_id}").json()["summary"]
    assert pub["ai"] is True and pub["text"].startswith("Crônica") and pub["last_date"] == "2026-01-15"

    # remover um evento deixa o resumo desatualizado; o lote gera de novo
    first_id = session.exec(select(CarEvent.id).where(CarEvent.car_id == car_id).order_by(CarEvent.timestamp_s)).first()
    client.delete(f"/api/admin/events/{first_id}")
    assert client.get(f"/api/admin/cars/{car_id}").json()["summary"]["stale"] is True
    summarizer.generate_stale(session, {car_id})
    s = client.get(f"/api/admin/cars/{car_id}").json()["summary"]
    assert (s["stale"], s["events"]) == (False, 1)

    # editado à mão: o público mostra sem o selo de IA, e o lote não sobrescreve mesmo desatualizado
    assert client.post(f"/api/admin/cars/{car_id}/summary", json={"text": "  Texto meu.  "}).status_code == 200
    assert client.get(f"/api/cars/{car_id}").json()["summary"] == {"text": "Texto meu.", "ai": False, "events": 1, "last_date": "2026-01-15"}
    client.post(f"/api/admin/cars/{car_id}", json={"nickname": "Apelido novo"})  # muda a ficha
    s = client.get(f"/api/admin/cars/{car_id}").json()["summary"]
    assert (s["stale"], s["edited"]) == (True, True)
    n = len(calls)
    assert summarizer.generate_stale(session, {car_id}).generated == 0 and len(calls) == n
    assert car_id in client.get("/api/admin/summaries").json()["stale_ids"]

    # texto vazio remove; carro sem eventos não tem o que resumir
    assert client.post(f"/api/admin/cars/{car_id}/summary", json={"text": " "}).status_code == 200
    assert client.get(f"/api/admin/cars/{car_id}").json()["summary"]["text"] is None
    empty = client.post("/api/admin/cars", json={"make": "Willys", "model": "Rural"}).json()["id"]
    assert client.post(f"/api/admin/cars/{empty}/summary/generate").status_code == 409

    # mesclar um carro com resumo apaga o resumo dele junto com a ficha
    client.post(f"/api/admin/cars/{car_id}/summary/generate")
    assert client.post(f"/api/admin/cars/{empty}/merge", json={"other_id": car_id}).status_code == 200
    session.expire_all()
    from app.models import CarSummary

    assert session.get(CarSummary, car_id) is None
    assert client.get(f"/api/admin/cars/{empty}").json()["summary"]["stale"] is True  # ganhou os eventos

    # a geração em lote vira um job na pista de IA
    assert client.post("/api/admin/summaries/generate").status_code == 200
    job = session.exec(select(Job).where(Job.type == "summarize", Job.status == JobStatus.queued)).first()
    assert job is not None
    client.post(f"/api/admin/jobs/{job.id}/cancel")


def test_car_summary_edge_cases(client, session, monkeypatch):
    """Título do vídeo mudando não desatualiza; carro sem eventos perde o resumo; edição durante o lote vale."""
    from app.models import CarSummary
    from app.services import summarizer

    monkeypatch.setattr(
        summarizer, "call_claude", lambda car_input, model=None: summarizer.SummaryResult("Texto.", "teste", 1, 1, 0.0, 0.0)
    )
    v = _analyzed_video(session)
    client.post(f"/api/admin/review/{v.youtube_id}/approve")
    session.expire_all()
    car_id = session.exec(
        select(Suggestion.result_id).where(Suggestion.video_id == v.id, Suggestion.kind == SuggestionKind.new_car)
    ).one()
    client.post(f"/api/admin/cars/{car_id}/summary/generate")

    # o sync mudou o título do vídeo no YouTube: o resumo continua em dia
    video = session.get(Video, v.id)
    video.title = "Título novo"
    session.add(video)
    session.commit()
    assert client.get(f"/api/admin/cars/{car_id}").json()["summary"]["stale"] is False

    # editado à mão enquanto o lote rodava: a edição vale (o lote não grava por cima)
    other = client.post("/api/admin/cars", json={"make": "Ford", "model": "Galaxie"}).json()["id"]
    client.post(f"/api/admin/cars/{car_id}", json={"color": "azul"})  # desatualiza
    original = summarizer._save_batch

    def edit_then_save(s, car_input, result):
        client.post(f"/api/admin/cars/{car_input.car_id}/summary", json={"text": "Editado no meio."})
        return original(s, car_input, result)

    monkeypatch.setattr(summarizer, "_save_batch", edit_then_save)
    assert summarizer.generate_stale(session, {car_id}).generated == 0
    session.expire_all()
    assert session.get(CarSummary, car_id).text == "Editado no meio."
    monkeypatch.setattr(summarizer, "_save_batch", original)

    # todas as atualizações foram para outro carro: o resumo gerado sai no próximo lote
    client.post(f"/api/admin/cars/{car_id}/summary/generate")
    for event_id in session.exec(select(CarEvent.id).where(CarEvent.car_id == car_id)).all():
        client.post(f"/api/admin/events/{event_id}/move", json={"car_id": other})
    assert car_id in client.get("/api/admin/summaries").json()["stale_ids"]
    assert summarizer.generate_stale(session, {car_id, other}).removed == 1
    session.expire_all()
    assert session.get(CarSummary, car_id) is None
    assert session.get(CarSummary, other) is not None  # o outro ganhou os eventos e o resumo
