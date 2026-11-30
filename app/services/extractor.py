"""Análise de uma transcrição com o Claude: menções a carros, eventos, locais e pessoas.

Nada aqui grava no catálogo. O resultado vira `Suggestion`s que passam pela revisão humana.
"""

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlmodel import Session, select

from app.config import cost_usd, get_settings
from app.models import (
    Analysis,
    Car,
    CarAlias,
    CarStatus,
    EventType,
    Person,
    Suggestion,
    SuggestionKind,
    SuggestionState,
    Transcript,
    TranscriptSegment,
    Video,
    Warehouse,
    now,
)
from app.services import CancelFn, JobCanceled, ProgressFn, paths
from app.services.catalog import car_display_name, normalize, states_before
from app.services.claude import get_client

PROMPT_VERSION = "2026-10-30.2"  # .2: "local" é qualquer lugar onde o carro está (galpão, museu, oficina…)
MAX_TOKENS = 64000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
QUOTE_WINDOW = 2  # trechos de tolerância entre o timestamp informado e onde a citação aparece

CAR_FIELDS = ("make", "model", "version", "year", "color", "nickname", "plate")


class ClaudeRefusal(RuntimeError):
    pass


# ---------- formato da resposta (vira o JSON Schema da saída estruturada) ----------


class Identification(BaseModel):
    make: str | None = Field(description="Marca, ex.: Dodge, Chevrolet, Ford, Simca")
    model: str | None = Field(description="Modelo, ex.: Dart, Opala, Galaxie, Chambord")
    version: str | None = Field(description="Versão/carroceria, ex.: Coupé, Le Baron, SS, SR")
    year: int | None = Field(description="Ano do modelo com 4 dígitos (\"71\" vira 1971)")
    color: str | None
    nickname: str | None = Field(description="Apelido próprio do carro, se houver")
    plate: str | None = Field(description="Placa, se for dita")


class MentionEvent(BaseModel):
    type: EventType
    timestamp_s: int = Field(description="Valor t= da linha onde a citação começa")
    description: str = Field(description="Resumo curto em pt-BR do que aconteceu com o carro")
    quote: str = Field(description="Trecho copiado literalmente da transcrição, sem os marcadores [t=]")
    confidence: float = Field(description="0 a 1")
    new_status: CarStatus | None
    new_warehouse: str | None = Field(description="Nome do local para onde o carro foi ou onde está")
    people: list[str] = Field(description="Nomes das pessoas envolvidas neste evento")


class CarMention(BaseModel):
    ref: str = Field(description='"car:N", "pending:N" ou "new:K"')
    link_confidence: float = Field(description="0 a 1: certeza de que é este carro (ou de que é novo)")
    link_reason: str
    identification: Identification
    aliases: list[str] = Field(description="Como o carro foi chamado neste vídeo")
    events: list[MentionEvent]


class NamedMention(BaseModel):
    name: str
    role: str | None = Field(description="Só para pessoas: mecânico, funileiro, despachante, funcionário…")
    quote: str
    timestamp_s: int


class AnalysisOutput(BaseModel):
    summary: str = Field(description="Resumo do vídeo em pt-BR, 2 a 4 frases")
    cars: list[CarMention]
    warehouses: list[NamedMention]
    people: list[NamedMention]


# ---------- prompt ----------

SYSTEM_PROMPT = """\
Você analisa transcrições dos vlogs do canal do Alexandre Badolato (youtube.com/agbadolato), \
colecionador de carros antigos. Nos vídeos ele mostra o dia a dia da coleção: mecânica, restauração, \
manutenção, documentação, funcionários e os lugares onde os carros ficam (galpões, o sítio/museu, oficinas). Cada vídeo costuma \
atualizar a situação de 5 a 10 carros.

Seu trabalho é transformar a transcrição em dados para um catálogo da coleção. Uma pessoa vai revisar \
tudo o que você propuser antes de entrar no catálogo, então prefira ser preciso a ser completo.

## O que extrair
- **cars**: cada carro da coleção sobre o qual o vídeo traz alguma informação (estado, serviço, \
problema, documentação, mudança de lugar, compra, venda ou comentário relevante). Ignore carros \
citados só de passagem, sem nenhuma informação, e carros que não são da coleção (carros de \
terceiros, da rua, de comparação).
- **events**: um evento para cada atualização distinta sobre o carro. Use `note` para observações \
que não se encaixam nos outros tipos.
- **warehouses** (locais): qualquer lugar onde um carro da coleção está guardado ou está no momento: \
galpões, o sítio/museu da coleção, garagens, oficinas (próprias ou de terceiros, como funilaria e \
retífica), escritório etc. Use o nome que ele usa ("galpão 2", "museu", "funilaria do Davi"). Quando \
ele disser que é um galpão dentro do sítio/museu, deixe isso no nome ("Museu – galpão 2"). Não inclua \
lugares citados sem nenhum carro da coleção lá (eventos, lojas, casas visitadas).
- `new_warehouse` de um evento é o local para onde o carro foi ou onde ele está agora, pela mesma regra.
- **people**: pessoas que trabalham na coleção ou prestam serviço (mecânicos, funileiros, \
despachantes, funcionários), com o papel quando for dito.

## Como escolher `ref`
- `car:N` quando o carro já está no catálogo. Compare marca, modelo, versão, ano, cor, apelido, \
aliases e o contexto (local, estado anterior).
- `pending:N` quando é um carro novo já proposto em outro vídeo e ainda não revisado.
- `new:1`, `new:2`… para carros que não estão em nenhuma das listas (um número por carro).
- Na dúvida entre um carro existente e um carro novo, **vincule ao existente com link_confidence \
baixa** (abaixo de 0.5) e explique a dúvida em `link_reason`. Duplicatas são piores que vínculos \
duvidosos, porque a revisão corrige vínculos com um clique.
- Use um único `ref` por carro dentro do vídeo, mesmo que ele seja citado várias vezes.

## Regras
1. **Citação literal**: `quote` deve ser copiada exatamente da transcrição (5 a 40 palavras), sem \
os marcadores `[t=...]`. Pode juntar duas linhas seguidas. Sem citação, não há evento.
2. **Timestamp**: `timestamp_s` é o número `t=` da linha onde a citação começa.
3. **Não invente**: em `identification`, preencha só o que foi dito **neste vídeo**; o resto fica \
null. Não deduza ano, cor ou versão.
4. **Erros de transcrição**: a transcrição é automática e pode errar nomes ("Dato" por Dart, \
"Cinca" por Simca, "uso campeão" por usucapião). Use os nomes corretos em `identification`, \
`description` e `aliases`, mas mantenha a `quote` exatamente como está na transcrição.
5. `new_status` só quando o vídeo indica claramente a situação do carro (ex.: "ficou pronto" → \
restored; "entrou na funilaria" → in_restoration; "está à venda" → for_sale). `new_warehouse` só \
quando ele diz em que local o carro está ou para onde foi.
6. Escreva `summary`, `description` e `link_reason` em português do Brasil.

## Status do carro (`new_status`)
- original: original, sem restauração
- restored: restaurado
- in_restoration: em restauração (funilaria, mecânica, tapeçaria em andamento)
- restoration_queue: na fila para restaurar
- awaiting_documents: parado aguardando documentação
- stopped: parado
- for_sale: à venda
- sold: vendido
- unknown: desconhecido (não use em new_status; deixe null)

## Tipos de evento (`type`)
- maintenance: manutenção (revisão, troca de óleo, ajuste)
- restoration: etapa de restauração (funilaria, pintura, tapeçaria, motor refeito)
- problem: problema ou defeito encontrado
- part_replacement: troca ou compra de peça
- warehouse_move: mudança de local (galpão, museu, oficina…)
- documentation: documentação (despachante, transferência, usucapião, placa preta)
- acquisition: compra ou chegada à coleção
- sale: venda ou saída da coleção
- note: observação geral
"""


@dataclass
class CatalogContext:
    text: str
    car_ids: set[int]
    pending_ids: set[int]
    warehouses: dict[str, Warehouse]  # nome normalizado -> local
    people: dict[str, Person]


def build_catalog_context(session: Session, video: Video) -> CatalogContext:
    """Carros aprovados (estado na data do vídeo), carros novos pendentes, locais e pessoas."""
    video_date = video.published_at.date() if video.published_at else None
    states = states_before(session, video_date)
    warehouses = session.exec(select(Warehouse).order_by(Warehouse.id)).all()
    warehouse_names = {w.id: w.name for w in warehouses}
    people = session.exec(select(Person).order_by(Person.id)).all()
    aliases: dict[int, list[str]] = {}
    for a in session.exec(select(CarAlias).order_by(CarAlias.id)):
        aliases.setdefault(a.car_id, []).append(a.alias)

    lines = ["## Carros do catálogo" + (f" (estado em {video_date:%d/%m/%Y})" if video_date else "")]
    cars = session.exec(select(Car).order_by(Car.id)).all()
    for car in cars:
        state = states.get(car.id)
        parts = [f"car:{car.id}", car_display_name(car)]
        if car.nickname:
            parts.append(f'apelido "{car.nickname}"')
        if car.plate:
            parts.append(f"placa {car.plate}")
        if aliases.get(car.id):
            parts.append("aliases: " + "; ".join(f'"{a}"' for a in aliases[car.id]))
        if state:
            parts.append(f"status: {state.status}")
            if state.warehouse_id:
                parts.append(f"local: {warehouse_names.get(state.warehouse_id)}")
        lines.append(" | ".join(parts))
    if not cars:
        lines.append("(catálogo vazio)")

    lines.append("\n## Carros novos propostos em outros vídeos, ainda não revisados")
    pending = session.exec(
        select(Suggestion)
        .where(
            Suggestion.kind == SuggestionKind.new_car,
            Suggestion.state == SuggestionState.pending,
            Suggestion.video_id != video.id,
        )
        .order_by(Suggestion.id)
    ).all()
    pending_aliases: dict[int, list[str]] = {}
    for s in session.exec(
        select(Suggestion).where(
            Suggestion.kind == SuggestionKind.alias,
            Suggestion.state == SuggestionState.pending,
            Suggestion.target_suggestion_id.is_not(None),
        )
    ):
        pending_aliases.setdefault(s.target_suggestion_id, []).append(s.payload.get("alias", ""))
    source_videos = {
        v.id: v for v in session.exec(select(Video).where(Video.id.in_({s.video_id for s in pending})))
    }
    for s in pending:
        ident = s.payload.get("identification", {})
        name = " ".join(str(ident[k]) for k in ("make", "model", "version", "year", "color") if ident.get(k))
        src = source_videos.get(s.video_id)
        parts = [f"pending:{s.id}", name or "(sem identificação)"]
        if src:
            src_date = f"{src.published_at:%d/%m/%Y}" if src.published_at else "?"
            parts.append(f'proposto no vídeo de {src_date} "{src.title}"')
        if pending_aliases.get(s.id):
            parts.append("aliases: " + "; ".join(f'"{a}"' for a in pending_aliases[s.id]))
        lines.append(" | ".join(parts))
    if not pending:
        lines.append("(nenhum)")

    lines.append("\n## Locais conhecidos")
    lines.append(", ".join(w.name for w in warehouses) or "(nenhum)")
    lines.append("\n## Pessoas conhecidas")
    lines.append(", ".join(f"{p.name} ({p.role})" if p.role else p.name for p in people) or "(nenhuma)")

    return CatalogContext(
        text="\n".join(lines),
        car_ids={c.id for c in cars},
        pending_ids={s.id for s in pending},
        warehouses={normalize(w.name): w for w in warehouses},
        people={normalize(p.name): p for p in people},
    )


def build_video_message(video: Video, segments: list[TranscriptSegment]) -> str:
    published = f"{video.published_at:%d/%m/%Y}" if video.published_at else "desconhecida"
    lines = [f"Título: {video.title}", f"Publicado em: {published}", "", "Transcrição:"]
    lines += [f"[t={int(s.start)}] {s.text}" for s in segments]
    return "\n".join(lines)


# ---------- validação das citações ----------


class QuoteIndex:
    """Localiza citações na transcrição, sem diferenciar acentos, maiúsculas e pontuação."""

    def __init__(self, segments: list[TranscriptSegment]) -> None:
        self.segments = segments
        self.words: list[str] = []
        self.word_segment: list[int] = []
        for i, seg in enumerate(segments):
            for word in self._tokens(seg.text):
                self.words.append(word)
                self.word_segment.append(i)

    @staticmethod
    def _tokens(text: str) -> list[str]:
        cleaned = "".join(ch if ch.isalnum() else " " for ch in normalize(text))
        return cleaned.split()

    def segment_at(self, t: float) -> int:
        idx = 0
        for i, seg in enumerate(self.segments):
            if seg.start <= t:
                idx = i
            else:
                break
        return idx

    def locate(self, quote: str, timestamp_s: int) -> tuple[int, bool] | None:
        """Devolve (timestamp corrigido, se foi movido para longe) ou None se a citação não existe."""
        needle = self._tokens(quote)
        if not needle or not self.segments:
            return None
        n = len(needle)
        hits = [
            self.word_segment[i]
            for i in range(len(self.words) - n + 1)
            if self.words[i] == needle[0] and self.words[i : i + n] == needle
        ]
        if not hits:
            return None
        target = self.segment_at(timestamp_s)
        best = min(hits, key=lambda seg_idx: abs(seg_idx - target))
        return int(self.segments[best].start), abs(best - target) > QUOTE_WINDOW


# ---------- chamada ao Claude ----------


@dataclass
class ClaudeResult:
    output: AnalysisOutput
    model: str
    served_by_model: str
    stop_reason: str | None
    usage: dict[str, int]
    duration_s: float


def call_claude(
    context: CatalogContext,
    video_message: str,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> ClaudeResult:
    settings = get_settings()
    client = get_client()
    started = time.monotonic()
    last_report = 0.0
    chars = 0
    with client.beta.messages.stream(
        model=settings.claude_model,
        max_tokens=MAX_TOKENS,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": settings.claude_effort},
        output_format=AnalysisOutput,
        system=[
            {"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": context.text, "cache_control": {"type": "ephemeral"}},
        ],
        messages=[{"role": "user", "content": video_message}],
    ) as stream:
        for event in stream:
            if event.type == "content_block_delta" and getattr(event.delta, "type", "") == "text_delta":
                chars += len(event.delta.text)
            t = time.monotonic()
            if t - last_report >= 2:
                last_report = t
                if should_cancel and should_cancel():
                    raise JobCanceled()
                if on_progress:
                    elapsed = int(t - started)
                    detail = f"escrevendo a resposta ({chars} caracteres)" if chars else "lendo a transcrição"
                    on_progress(min(0.1 + elapsed / 300, 0.9), f"Claude {detail}… {elapsed} s")
        message = stream.get_final_message()

    if message.stop_reason == "refusal":
        category = getattr(message.stop_details, "category", None) if message.stop_details else None
        raise ClaudeRefusal(f"O Claude recusou a análise (categoria: {category or 'não informada'}).")
    if message.stop_reason == "max_tokens":
        raise RuntimeError("A resposta do Claude passou do limite de tokens; o vídeo é longo demais para uma análise.")
    output = message.parsed_output
    if output is None:
        raise RuntimeError("O Claude não devolveu uma resposta no formato esperado.")
    u = message.usage
    usage = {
        "input_tokens": u.input_tokens or 0,
        "output_tokens": u.output_tokens or 0,
        "cache_read_tokens": u.cache_read_input_tokens or 0,
        "cache_write_tokens": u.cache_creation_input_tokens or 0,
    }
    return ClaudeResult(
        output=output,
        model=settings.claude_model,
        served_by_model=message.model,
        stop_reason=message.stop_reason,
        usage=usage,
        duration_s=round(time.monotonic() - started, 1),
    )


# ---------- conversão em sugestões ----------


@dataclass
class Conversion:
    suggestions: list[Suggestion] = field(default_factory=list)
    discarded: list[dict[str, Any]] = field(default_factory=list)
    moved: int = 0


def _event_payload(ev: MentionEvent) -> dict[str, Any]:
    return {
        "type": ev.type.value,
        "description": ev.description,
        "new_status": ev.new_status.value if ev.new_status else None,
        "new_warehouse": ev.new_warehouse,
        "people": ev.people,
    }


def convert(
    session: Session,
    video: Video,
    analysis: Analysis,
    output: AnalysisOutput,
    context: CatalogContext,
    segments: list[TranscriptSegment],
) -> Conversion:
    """Transforma a resposta validada em Suggestions (já adicionadas à sessão, sem commit)."""
    quotes = QuoteIndex(segments)
    conv = Conversion()
    cars = {c.id: c for c in session.exec(select(Car).where(Car.id.in_(context.car_ids)))}
    known_aliases: dict[int, set[str]] = {}
    for a in session.exec(select(CarAlias).where(CarAlias.car_id.in_(context.car_ids))):
        known_aliases.setdefault(a.car_id, set()).add(normalize(a.alias))

    def add(kind: SuggestionKind, group_key: str, **kwargs: Any) -> Suggestion:
        s = Suggestion(analysis_id=analysis.id, video_id=video.id, kind=kind, group_key=group_key, **kwargs)
        session.add(s)
        conv.suggestions.append(s)
        return s

    def check_quote(quote: str, timestamp_s: int, label: str) -> int | None:
        found = quotes.locate(quote, timestamp_s)
        if found is None:
            conv.discarded.append({"item": label, "quote": quote, "timestamp_s": timestamp_s})
            return None
        ts, moved = found
        conv.moved += moved
        return ts

    new_counter = 0
    for mention in output.cars:
        ident = mention.identification.model_dump()
        kind_ref, _, num = mention.ref.partition(":")
        target_car_id = target_suggestion_id = None
        if kind_ref == "car" and num.isdigit() and int(num) in context.car_ids:
            link_kind = "car"
            target_car_id = int(num)
            group_key = f"car:{target_car_id}"
        elif kind_ref == "pending" and num.isdigit() and int(num) in context.pending_ids:
            link_kind = "pending"
            target_suggestion_id = int(num)
            group_key = f"pending:{target_suggestion_id}"
        else:  # "new:K" ou referência inexistente
            link_kind = "new"
            new_counter += 1
            group_key = f"new:{new_counter}"
            new_car = add(
                SuggestionKind.new_car,
                group_key,
                payload={"identification": ident},
                link_confidence=mention.link_confidence,
                link_reason=mention.link_reason,
            )
            session.flush()
            target_suggestion_id = new_car.id

        target = {"target_car_id": target_car_id, "target_suggestion_id": target_suggestion_id}
        link = {"link_confidence": mention.link_confidence, "link_reason": mention.link_reason}

        # vínculo com carro existente ou pendente: um car_update com os campos citados que diferem
        # (nulos nunca apagam dados). Vai mesmo sem mudanças, para a revisão mostrar o link_reason.
        if link_kind == "car":
            car = cars[target_car_id]
            changes = {k: v for k, v in ident.items() if v is not None and getattr(car, k) != v}
            add(SuggestionKind.car_update, group_key, payload={"changes": changes}, **target, **link)
        elif link_kind == "pending":
            changes = {k: v for k, v in ident.items() if v is not None}
            add(SuggestionKind.car_update, group_key, payload={"changes": changes}, **target, **link)

        seen = known_aliases.get(target_car_id, set()) if target_car_id else set()
        for alias in dict.fromkeys(a.strip() for a in mention.aliases if a.strip()):
            if normalize(alias) not in seen:
                add(SuggestionKind.alias, group_key, payload={"alias": alias}, **target)

        for ev in mention.events:
            ts = check_quote(ev.quote, ev.timestamp_s, f"evento de {mention.ref}: {ev.description}")
            if ts is None:
                continue
            add(
                SuggestionKind.event,
                group_key,
                payload=_event_payload(ev),
                timestamp_s=ts,
                quote=ev.quote,
                confidence=ev.confidence,
                **target,
            )

    for kind, items, known in (
        (SuggestionKind.new_warehouse, output.warehouses, context.warehouses),
        (SuggestionKind.new_person, output.people, context.people),
    ):
        seen_names: set[str] = set()
        for item in items:
            key = normalize(item.name)
            if not key or key in known or key in seen_names:
                continue
            seen_names.add(key)
            ts = quotes.locate(item.quote, item.timestamp_s)
            add(
                kind,
                kind.value,
                payload={"name": item.name, "role": item.role},
                timestamp_s=ts[0] if ts else item.timestamp_s,
                quote=item.quote if ts else None,
            )
    return conv


# ---------- orquestração ----------


def _segments(session: Session, video: Video) -> list[TranscriptSegment]:
    transcript = session.exec(select(Transcript).where(Transcript.video_id == video.id)).first()
    if transcript is None:
        raise FileNotFoundError("O vídeo ainda não foi transcrito.")
    return session.exec(
        select(TranscriptSegment)
        .where(TranscriptSegment.transcript_id == transcript.id)
        .order_by(TranscriptSegment.idx)
    ).all()


def analysis_path(youtube_id: str) -> Path:
    return paths.video_dir(youtube_id) / "analysis.json"


def _write_json(
    json_path: Path,
    video: Video,
    result: ClaudeResult,
    prompt_version: str,
    effort: str,
    cost: float,
    discarded: list[dict[str, Any]],
) -> None:
    data = {
        "youtube_id": video.youtube_id,
        "model": result.model,
        "served_by_model": result.served_by_model,
        "prompt_version": prompt_version,
        "effort": effort,
        "stop_reason": result.stop_reason,
        "usage": result.usage,
        "cost_usd": cost,
        "duration_s": result.duration_s,
        "created_at": now().isoformat(timespec="seconds"),
        "output": result.output.model_dump(mode="json"),
        "discarded": discarded,
    }
    paths.atomic_write_text(json_path, json.dumps(data, ensure_ascii=False, indent=2))


def analyze(
    session: Session,
    video: Video,
    force: bool = False,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> Analysis:
    """Analisa a transcrição e grava Analysis + Suggestions. Não toca no catálogo."""
    settings = get_settings()
    json_path = analysis_path(video.youtube_id)
    existing = session.exec(
        select(Analysis).where(Analysis.video_id == video.id).order_by(Analysis.id.desc())
    ).first()
    if json_path.exists() and not force:
        if existing is not None:
            if on_progress:
                on_progress(1.0, "Análise já existe; passo pulado")
            return existing
        saved = json.loads(json_path.read_text(encoding="utf-8"))
        result = ClaudeResult(
            output=AnalysisOutput.model_validate(saved["output"]),
            model=saved["model"],
            served_by_model=saved.get("served_by_model") or saved["model"],
            stop_reason=saved.get("stop_reason"),
            usage=saved["usage"],
            duration_s=saved.get("duration_s") or 0,
        )
        prompt_version, effort = saved["prompt_version"], saved["effort"]
    else:
        result = None
        prompt_version, effort = PROMPT_VERSION, settings.claude_effort

    segments = _segments(session, video)
    if not segments:
        raise ValueError("A transcrição está vazia.")
    context = build_catalog_context(session, video)

    fresh = result is None
    if fresh:
        if on_progress:
            on_progress(0.05, "Enviando a transcrição ao Claude…")
        result = call_claude(context, build_video_message(video, segments), on_progress, should_cancel)
    analysis_cost = cost_usd(
        result.served_by_model,
        result.usage["input_tokens"],
        result.usage["output_tokens"],
        result.usage["cache_read_tokens"],
        result.usage["cache_write_tokens"],
    )
    if fresh:
        # grava a resposta paga antes de qualquer outro passo: se algo falhar depois,
        # uma nova tentativa reaproveita o arquivo sem chamar a API de novo
        _write_json(json_path, video, result, prompt_version, effort, analysis_cost, [])

    # reanálise: as sugestões ainda pendentes deste vídeo deixam de valer
    session.execute(
        update(Suggestion)
        .where(Suggestion.video_id == video.id, Suggestion.state == SuggestionState.pending)
        .values(state=SuggestionState.superseded)
    )
    analysis = Analysis(
        video_id=video.id,
        model=result.model,
        served_by_model=result.served_by_model,
        prompt_version=prompt_version,
        effort=effort,
        input_tokens=result.usage["input_tokens"],
        output_tokens=result.usage["output_tokens"],
        cache_read_tokens=result.usage["cache_read_tokens"],
        cache_write_tokens=result.usage["cache_write_tokens"],
        cost_usd=analysis_cost,
        duration_s=result.duration_s,
        stop_reason=result.stop_reason,
        json_path=paths.relative_to_media(json_path),
    )
    session.add(analysis)
    session.flush()
    conv = convert(session, video, analysis, result.output, context, segments)
    _write_json(json_path, video, result, prompt_version, effort, analysis_cost, conv.discarded)
    session.commit()
    session.refresh(analysis)
    if on_progress:
        on_progress(
            1.0,
            f"{len(result.output.cars)} carro(s), {len(conv.suggestions)} sugestões, "
            f"US$ {analysis.cost_usd:.3f}",
        )
    return analysis


