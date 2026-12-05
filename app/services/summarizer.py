"""Resumo de cada carro, escrito pelo Claude a partir das atualizações aprovadas.

O resumo é sempre refeito do zero com todos os eventos aprovados, em ordem de data: os vídeos podem ser
revisados fora de ordem, e um resumo remendado contaria a história errada. Só usa o que já está no
catálogo (aprovado), por isso é publicado direto, com o selo "gerado por IA".

Desatualizado = o texto de entrada (ficha + atualizações) mudou desde a geração: guardamos o hash dele
em `CarSummary.source_hash`. Nada precisa marcar o resumo quando um vídeo é aprovado, um evento é movido
ou a ficha é editada. Um resumo editado à mão (`edited`) nunca é sobrescrito pela geração em lote.
"""

import hashlib
import time
from datetime import date
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.config import cost_usd, get_settings
from app.labels import CAR_STATUS_LABELS, EVENT_TYPE_LABELS
from app.models import Car, CarAlias, CarEvent, CarEventPerson, CarStatus, CarSummary, Person, Video, Warehouse, now
from app.services import CancelFn, JobCanceled, ProgressFn
from app.services.catalog import car_display_name
from app.services.claude import get_client

PROMPT_VERSION = "2026-12-05.2"
EFFORT = "low"
MAX_TOKENS = 8000
PARALLEL = 4  # chamadas simultâneas à API na geração em lote


class SummaryOutput(BaseModel):
    text: str = Field(description="O resumo, em parágrafos separados por uma linha em branco")


SYSTEM_PROMPT = """\
Você escreve o resumo de um carro da coleção de carros antigos do Alexandre Badolato, \
que mostra o dia a dia da coleção nos vlogs do canal youtube.com/agbadolato.

O resumo abre a página do carro, num site público sobre a coleção, logo acima da linha do tempo \
com todas as atualizações. Ele deve dar vontade de ler e mostrar, em poucos segundos, o que esse \
carro tem de interessante.

Você recebe a ficha do carro e as atualizações registradas, em ordem de data. Cada atualização foi \
extraída de um vídeo e revisada por uma pessoa: tem a data do vídeo, o tipo, uma descrição e a \
citação literal do que o Alexandre disse.

## Tom
Uma crônica curta, como alguém que acompanha o canal há tempos contando a história desse carro para \
um amigo: próximo, leve, com um toque de humor quando a história permitir, mas sem exagero nem gíria. \
Se o carro tiver algo realmente curioso, comece por isso. Frases do Alexandre, entre aspas, dão vida \
ao texto, mas use poucas: só trechos curtos que já soem naturais por escrito, copiados exatamente. \
A transcrição é automática e tem trechos truncados, repetidos ou com palavras erradas; esses nunca \
vão entre aspas (conte com suas palavras).

## O que contar
- Priorize a história do carro: de onde veio, curiosidades, dificuldades, coisas inusitadas, a \
relação do Alexandre e das pessoas com ele.
- Peças e reparos: no máximo um ou dois exemplos no texto todo, e só se forem curiosos (uma peça \
garimpada por acaso, um defeito que mudou os planos). Fale da restauração em marcos ("a funilaria foi \
refeita do zero", "ganhou pintura na cor original"), sem enumerar peças, fornecedores ou serviços. \
Quanto mais atualizações o carro tiver, mais você deve resumir: o detalhe fica na linha do tempo, \
logo abaixo.
- Dê uma noção de tempo (mês e ano) e deixe claro como o carro está hoje, mas sem uma estrutura fixa \
de passado, presente e futuro. Dê mais espaço ao que for mais interessante nesse carro: às vezes é o \
passado, às vezes a restauração em andamento, às vezes um plano.
- Planos e próximos passos só se forem interessantes, e nunca como lista de pendências.
- Tamanho proporcional à história: uma ou duas frases para um carro com uma atualização; no máximo \
três parágrafos curtos para os mais citados.

## Regras
1. Use só o que está nas atualizações e na ficha. Não invente ano, cor, motivos, valores ou detalhes \
técnicos, e não use conhecimento geral sobre o modelo.
2. Não reformule um fato a ponto de mudar o sentido: se a atualização diz que algo "nunca foi \
montado", não escreva que "nunca rodou". Na dúvida, fique perto das palavras da atualização.
3. A primeira atualização não é necessariamente a chegada à coleção: só fale em compra ou chegada se \
houver uma atualização disso.
4. Não comente a fonte: nada de "nas atualizações", "nos vídeos analisados", "não há informação \
sobre". Se algo não foi dito, simplesmente não fale disso.
5. Datas como mês e ano ("em março de 2025"), nunca dia.
6. Use os nomes das pessoas e dos locais como aparecem nas atualizações.
7. Não comece repetindo a ficha (marca, modelo, ano, cor): o título da página já mostra.
8. Português do Brasil, terceira pessoa ("o Alexandre"). Texto corrido, sem títulos nem listas.
"""

MONTHS = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)  # fmt: skip


# ---------- entrada (ficha + atualizações) ----------


@dataclass
class CarInput:
    car_id: int
    text: str
    # muda quando a ficha ou as atualizações mudam: indica resumo desatualizado. Usa o id do vídeo no lugar
    # do título, que o sync atualiza quando o título muda no YouTube (isso não deve refazer resumos).
    source_hash: str
    events: int
    last_date: date | None


def build_inputs(session: Session, car_ids: set[int] | None = None) -> dict[int, CarInput]:
    """Entrada de cada carro (só os que têm atualizações), em poucas consultas: o banco fica longe."""
    stmt = select(CarEvent).order_by(CarEvent.event_date, CarEvent.timestamp_s, CarEvent.id)
    if car_ids is not None:
        stmt = stmt.where(CarEvent.car_id.in_(car_ids))
    by_car: dict[int, list[CarEvent]] = defaultdict(list)
    for e in session.exec(stmt):
        by_car[e.car_id].append(e)
    if not by_car:
        return {}
    cars = {c.id: c for c in session.exec(select(Car).where(Car.id.in_(by_car)))}
    video_ids = {e.video_id for events in by_car.values() for e in events}
    videos = {v.id: (v.title, v.youtube_id) for v in session.exec(select(Video).where(Video.id.in_(video_ids)))}
    warehouses = {w.id: w.name for w in session.exec(select(Warehouse))}
    event_ids = [e.id for events in by_car.values() for e in events]
    people: dict[int, list[str]] = defaultdict(list)
    for event_id, name in session.exec(
        select(CarEventPerson.event_id, Person.name)
        .join(Person, Person.id == CarEventPerson.person_id)
        .where(CarEventPerson.event_id.in_(event_ids))
        .order_by(Person.name)
    ):
        people[event_id].append(name)
    aliases: dict[int, list[str]] = defaultdict(list)
    for car_id, alias in session.exec(
        select(CarAlias.car_id, CarAlias.alias).where(CarAlias.car_id.in_(by_car)).order_by(CarAlias.id)
    ):
        aliases[car_id].append(alias)
    return {
        car_id: _car_input(cars[car_id], events, videos, warehouses, people, aliases[car_id])
        for car_id, events in by_car.items()
    }


def _car_input(
    car: Car,
    events: list[CarEvent],
    videos: dict[int, tuple[str, str]],
    warehouses: dict[int, str],
    people: dict[int, list[str]],
    aliases: list[str],
) -> CarInput:
    lines = ["## Ficha", f"Carro: {car_display_name(car)}"]
    if car.plate:
        lines.append(f"Placa: {car.plate}")
    if aliases:
        lines.append("Também chamado de: " + "; ".join(f'"{a}"' for a in aliases))
    if car.notes:
        lines.append(f"Observações: {car.notes}")
    status = CAR_STATUS_LABELS[car.status] if car.status != CarStatus.unknown else "não informada"
    lines.append(f"Situação atual (derivada das atualizações): {status}")
    if car.warehouse_id:
        lines.append(f"Local atual: {warehouses.get(car.warehouse_id)}")

    lines.append(f"\n## Atualizações ({len(events)}, da mais antiga para a mais recente)")
    hash_lines = list(lines)
    last_video = None
    for e in events:
        if e.video_id != last_video:
            title, youtube_id = videos[e.video_id]
            month = f"{MONTHS[e.event_date.month - 1]} de {e.event_date.year}"
            lines.append(f'\n### {month} — vídeo "{title}"')
            hash_lines.append(f"\n### {month} — vídeo {youtube_id}")
            last_video = e.video_id
        start = len(lines)
        parts =[f"- [{EVENT_TYPE_LABELS[e.type]}] {e.description}"]
        if e.new_status:
            parts.append(f"(nova situação: {CAR_STATUS_LABELS[e.new_status]})")
        if e.new_warehouse_id:
            parts.append(f"(local: {warehouses.get(e.new_warehouse_id)})")
        if people.get(e.id):
            parts.append(f"(pessoas: {', '.join(people[e.id])})")
        lines.append(" ".join(parts))
        lines.append(f'  Citação: "{e.quote}"')
        hash_lines.extend(lines[start:])

    text = "\n".join(lines)
    source_hash = hashlib.sha256("\n".join(hash_lines).encode()).hexdigest()[:16]
    return CarInput(car.id, text, source_hash, len(events), events[-1].event_date)


# ---------- situação dos resumos ----------


@dataclass
class SummaryState:
    car_id: int
    summary: CarSummary | None
    source_hash: str | None  # hash da entrada atual (None = carro sem atualizações)

    @property
    def stale(self) -> bool:
        """Falta o resumo, a ficha/as atualizações mudaram desde que ele foi gerado, ou o carro ficou sem
        atualizações (todas movidas para outro carro) e o resumo não vale mais."""
        if self.source_hash is None:
            return self.summary is not None and self.summary.source_hash is not None
        return self.summary is None or self.summary.source_hash != self.source_hash

    @property
    def needs_generation(self) -> bool:
        """Entra na geração em lote: desatualizado e não editado à mão."""
        return self.stale and not (self.summary and self.summary.edited)


def summary_states(session: Session, car_ids: set[int] | None = None) -> dict[int, SummaryState]:
    inputs = build_inputs(session, car_ids)
    stmt = select(CarSummary)
    if car_ids is not None:
        stmt = stmt.where(CarSummary.car_id.in_(car_ids))
    summaries = {s.car_id: s for s in session.exec(stmt)}
    ids = set(inputs) | set(summaries)
    return {
        i: SummaryState(i, summaries.get(i), inputs[i].source_hash if i in inputs else None) for i in sorted(ids)
    }


# ---------- geração ----------


@dataclass
class SummaryResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    duration_s: float


def call_claude(car_input: CarInput, model: str | None = None) -> SummaryResult:
    model = model or get_settings().claude_model
    started = time.monotonic()
    message = get_client().messages.parse(
        model=model,
        max_tokens=MAX_TOKENS,
        thinking={"type": "adaptive"},
        output_config={"effort": EFFORT},
        output_format=SummaryOutput,
        system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": car_input.text}],
    )
    if message.stop_reason == "refusal":
        raise RuntimeError("O Claude recusou gerar o resumo.")
    if message.stop_reason == "max_tokens" or message.parsed_output is None:
        raise RuntimeError("O Claude não devolveu o resumo no formato esperado.")
    u = message.usage
    usage = (u.input_tokens or 0, u.output_tokens or 0, u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0)
    return SummaryResult(
        text=message.parsed_output.text.strip(),
        model=message.model,
        input_tokens=usage[0] + usage[2] + usage[3],
        output_tokens=usage[1],
        cost_usd=cost_usd(model, *usage),
        duration_s=round(time.monotonic() - started, 1),
    )


def save_generated(session: Session, car_input: CarInput, result: SummaryResult) -> CarSummary:
    """Grava o resumo gerado (substitui o anterior, inclusive um editado à mão). Faz commit."""
    summary = session.get(CarSummary, car_input.car_id) or CarSummary(car_id=car_input.car_id, text="")
    summary.text = result.text
    summary.source_hash = car_input.source_hash
    summary.events = car_input.events
    summary.last_event_date = car_input.last_date
    summary.edited = False
    summary.model = result.model
    summary.prompt_version = PROMPT_VERSION
    summary.input_tokens = result.input_tokens
    summary.output_tokens = result.output_tokens
    summary.cost_usd = result.cost_usd
    summary.generated_at = summary.updated_at = now()
    session.add(summary)
    session.commit()
    return summary


def generate_car(session: Session, car_id: int) -> CarSummary:
    """Gera (de novo) o resumo de um carro, mesmo que esteja em dia ou tenha sido editado."""
    car_input = build_inputs(session, {car_id}).get(car_id)
    if car_input is None:
        raise ValueError("O carro não tem atualizações para resumir.")
    return save_generated(session, car_input, call_claude(car_input))


def save_edited(session: Session, car_id: int, text: str) -> CarSummary:
    """Texto escrito à mão: fica travado (a geração em lote não o sobrescreve). Faz commit."""
    car_input = build_inputs(session, {car_id}).get(car_id)
    summary = session.get(CarSummary, car_id) or CarSummary(car_id=car_id, text="", generated_at=now())
    summary.text = text.strip()
    summary.edited = True
    # o texto passa a valer para as atualizações de agora; as que chegarem depois o marcam como desatualizado
    summary.source_hash = car_input.source_hash if car_input else None
    summary.events = car_input.events if car_input else 0
    summary.last_event_date = car_input.last_date if car_input else None
    summary.updated_at = now()
    session.add(summary)
    session.commit()
    return summary


def delete_summary(session: Session, car_id: int) -> None:
    summary = session.get(CarSummary, car_id)
    if summary is not None:
        session.delete(summary)
        session.commit()


def _save_batch(session: Session, car_input: CarInput, result: SummaryResult) -> bool:
    """Grava um resumo do lote, menos se ele foi editado à mão enquanto o lote rodava (a edição vale)."""
    current = session.get(CarSummary, car_input.car_id)
    if current is not None:
        session.refresh(current)  # lê do banco: o admin pode ter editado depois que o lote começou
        if current.edited:
            return False
    save_generated(session, car_input, result)
    return True


@dataclass
class BatchResult:
    generated: int = 0
    removed: int = 0
    failed: list[str] = field(default_factory=list)
    cost_usd: float = 0.0

    def summary(self) -> str:
        text = f"{self.generated} resumo(s) gerado(s), US$ {self.cost_usd:.3f}"
        if self.removed:
            text += f"; {self.removed} removido(s) (carro sem atualizações)"
        if self.failed:
            text += f"; {len(self.failed)} falha(s): " + "; ".join(self.failed[:3])
        return text


def generate_stale(
    session: Session,
    car_ids: set[int] | None = None,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> BatchResult:
    """Gera os resumos que faltam ou estão desatualizados (menos os editados à mão), em paralelo.

    Cada resumo é gravado assim que fica pronto: cancelar ou falhar no meio não perde os já pagos.
    """
    states = summary_states(session, car_ids)
    targets = [s.car_id for s in states.values() if s.needs_generation]
    inputs = build_inputs(session, set(targets)) if targets else {}
    result = BatchResult()
    for car_id in set(targets) - set(inputs):  # ficou sem atualizações: o resumo antigo sai
        delete_summary(session, car_id)
        result.removed += 1
    if not inputs:
        if on_progress:
            on_progress(1.0, result.summary() if result.removed else "Todos os resumos estão em dia")
        return result
    total = len(inputs)
    if on_progress:
        on_progress(0.0, f"Gerando {total} resumo(s)…")
    pool = ThreadPoolExecutor(PARALLEL)
    try:
        futures = {pool.submit(call_claude, inp): inp for inp in inputs.values()}
        for done, future in enumerate(as_completed(futures), 1):
            inp = futures[future]
            try:
                res = future.result()
            except Exception as e:  # um carro com erro não para o lote
                result.failed.append(f"carro #{inp.car_id}: {e}"[:200])
            else:
                result.cost_usd += res.cost_usd
                try:
                    if _save_batch(session, inp, res):
                        result.generated += 1
                except Exception as e:  # ex.: o carro foi mesclado (apagado) enquanto o lote rodava
                    session.rollback()
                    result.failed.append(f"carro #{inp.car_id}: {e}"[:200])
            if on_progress:
                on_progress(done / total, f"{done}/{total} resumo(s) · US$ {result.cost_usd:.3f}")
            if should_cancel and should_cancel():
                for f in futures:
                    f.cancel()
                raise JobCanceled()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    if result.failed and not result.generated:
        raise RuntimeError(result.failed[0])
    return result
