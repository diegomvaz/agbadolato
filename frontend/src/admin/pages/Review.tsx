import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type FocusEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router";
import type { CarStatus, EventType } from "../../api";
import { StatusBadge } from "../../components/ui";
import { EVENT, STATUS, useTitle } from "../../format";
import {
  api,
  useLinkOptions,
  useReview,
  type CarFieldKey,
  type EventPayload,
  type Identification,
  type ReviewGroup,
  type ReviewOptions,
  type ReviewQueue,
  type ReviewVideo,
  type Suggestion,
  type SuggestionEdit,
  type SuggestionState,
} from "../api";
import { PlayerFrame, SeekLink, SeekProvider } from "../components/InlinePlayer";
import { MentionText } from "../components/MentionText";
import { ErrorState } from "../components/States";
import { Button, Card, Chip, PageSkeleton, Spinner, VideoStatusChip, inputClass } from "../components/ui";
import { useAction, useFeedback } from "../feedback";
import { dateBR, dateTimeBR, usd } from "../labels";

const small = "rounded-md border-0 bg-white px-2 py-0.5 text-xs ring-1 ring-inset ring-stone-300 focus:ring-2 focus:ring-brass-500 focus:outline-none";

export function Review() {
  const { yid = "" } = useParams();
  const { data, error, refetch } = useReview(yid);
  useTitle(data && `Revisão: ${data.video.title}`);
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return (
    <SeekProvider>
      <ReviewPage data={data} />
    </SeekProvider>
  );
}

/** Ações da revisão: todas recarregam a revisão do vídeo (e a fila/contador do menu). */
function useReviewKeys(yid: string) {
  return [["admin", "review", yid], ["admin", "review-queue"], ["admin", "status"]];
}

/**
 * Gravações da revisão (edições inline e rejeitar/restaurar), em fila:
 * - vão ao servidor uma de cada vez, na ordem dos cliques (dois cliques rápidos não chegam invertidos);
 * - a revisão só é recarregada quando a fila esvazia (uma recarga no meio não desfaz na tela um clique ainda não gravado);
 * - a aprovação espera a fila (a última edição sai no blur, logo antes do clique em "Aprovar");
 * - a página mostra "Salvando…" / "✓ Salvo".
 */
interface EditTracker {
  write: (request: () => Promise<unknown>) => void;
  settle: () => Promise<unknown>;
  pending: number;
  saved: boolean;
}
const EditContext = createContext<EditTracker | null>(null);

function useEditTracker(yid: string): EditTracker {
  const qc = useQueryClient();
  const { toast } = useFeedback();
  const chain = useRef<Promise<unknown>>(Promise.resolve());
  const count = useRef(0);
  const [pending, setPending] = useState(0);
  const [saved, setSaved] = useState(false);
  const write = useCallback(
    (request: () => Promise<unknown>) => {
      qc.cancelQueries({ queryKey: ["admin", "review", yid] }); // uma recarga antiga não sobrescreve a tela
      count.current += 1;
      setPending(count.current);
      setSaved(false);
      chain.current = chain.current
        .then(request)
        .catch((e) => toast(e instanceof Error ? e.message : String(e), "error"))
        .finally(() => {
          count.current -= 1;
          setPending(count.current);
          setSaved(true);
          if (count.current === 0) {
            // recarrega do servidor (e, se algo falhou, a tela volta ao estado gravado)
            qc.invalidateQueries({ queryKey: ["admin", "review", yid] });
            qc.invalidateQueries({ queryKey: ["admin", "review-queue"] });
          }
        });
    },
    [qc, toast, yid],
  );
  const settle = useCallback(() => chain.current, []);
  return { write, settle, pending, saved };
}

/** Edição inline de uma sugestão: entra na fila de gravações. */
function useEdit() {
  const tracker = useContext(EditContext);
  return (id: number, changes: SuggestionEdit) => tracker?.write(() => api.post(`/suggestions/${id}/edit`, changes));
}

function ReviewPage({ data }: { data: ReviewVideo }) {
  const { video, analysis, groups } = data;
  const yid = video.youtube_id;
  const navigate = useNavigate();
  const keys = useReviewKeys(yid);
  const tracker = useEditTracker(yid);
  const qc = useQueryClient();
  // a fila de revisão some com o vídeo já na hora (a recarga do servidor vem em segundo plano)
  const dropFromQueue = () =>
    qc.setQueryData<ReviewQueue>(["admin", "review-queue"], (d) => d && { ...d, videos: d.videos.filter((x) => x.video.youtube_id !== yid) });
  const approve = useAction(async () => {
    await tracker.settle(); // não aprova antes de gravar a última edição ou clique
    return api.post<{ message: string; next: string | null }>(`/review/${yid}/approve`);
  }, {
    invalidate: [["admin"], ["cars"], ["car"], ["meta"], ["warehouses"], ["people"]],
    waitRefresh: false, // vai direto para o próximo vídeo; as outras telas recarregam em segundo plano
    confirm: "Aprovar este vídeo? As sugestões não rejeitadas entram no catálogo.",
    onSuccess: (r) => {
      dropFromQueue();
      navigate(r.next ? `/review/${r.next}` : "/review");
    },
  });
  const reject = useAction(() => api.post(`/review/${yid}/reject`), {
    invalidate: keys,
    confirm: { text: "Descartar toda a análise deste vídeo? Ele volta para “Transcrito” e pode ser analisado de novo.", danger: true, confirmLabel: "Descartar" },
    waitRefresh: false,
    onSuccess: () => {
      dropFromQueue();
      navigate("/review");
    },
  });
  const active = groups.filter((g) => !g.rejected).length;

  return (
    <EditContext.Provider value={tracker}>
      <Link to="/review" className="text-sm text-stone-500 hover:text-brass-600">
        ← Fila de revisão
      </Link>
      <div className="mt-3 grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <aside className="space-y-3 self-start lg:sticky lg:top-20">
          <PlayerFrame youtubeId={yid} title={video.title} />
          <Card className="space-y-2 p-4">
            <h1 className="font-display text-lg font-semibold leading-snug">{video.title}</h1>
            <div className="flex flex-wrap items-center gap-2 text-sm text-stone-500">
              Publicado em {dateBR(video.published_at)} <VideoStatusChip status={video.status} />
            </div>
            {data.summary && <p className="text-sm text-stone-700">{data.summary}</p>}
            <p className="text-xs text-stone-500">
              {analysis && `Análise: ${analysis.served_by_model ?? analysis.model} · effort ${analysis.effort} · ${usd(analysis.cost_usd, 3)} · ${dateTimeBR(analysis.created_at)} · `}
              <Link to={`/videos/${yid}`} target="_blank" className="text-brass-600 hover:underline">
                ver transcrição
              </Link>
            </p>
            <p className="text-xs text-stone-500">
              Clique num horário <span className="font-mono">[mm:ss]</span> para levar o player até o trecho.
            </p>
          </Card>
          {data.can_approve ? (
            <Card className="space-y-3 p-4">
              <p className="text-sm text-stone-600">
                Ao aprovar, tudo o que <strong>não foi rejeitado</strong> entra no catálogo: {active} carro(s) e os eventos, aliases, locais e pessoas.
              </p>
              <div className="flex flex-wrap gap-2">
                <Button variant="primary" busy={approve.pending} onClick={() => approve.run()}>
                  ✓ Aprovar vídeo
                </Button>
                <Button variant="danger" busy={reject.pending} onClick={() => reject.run()}>
                  Descartar análise
                </Button>
              </div>
              <p className="h-4 text-xs text-stone-500" aria-live="polite">
                {tracker.pending > 0 ? "Salvando alterações…" : tracker.saved ? "✓ Alterações salvas" : "As alterações nos campos são salvas ao sair de cada campo."}
              </p>
            </Card>
          ) : (
            video.status === "reviewed" && <Card className="bg-teal-50 p-4 text-sm text-teal-800">Este vídeo já foi revisado e aprovado.</Card>
          )}
        </aside>

        <section>
          <h2 className="mb-3 text-lg font-semibold">Carros ({groups.length})</h2>
          {groups.map((g) => (
            // a chave muda com o vínculo: trocar de carro recria os campos (que guardam o valor inicial)
            <GroupCard key={[g.key, g.car?.id, g.pending?.id, g.new_car?.id, g.update?.id].join("|")} g={g} data={data} />
          ))}
          {!groups.length && <p className="mb-4 text-sm text-stone-500">Nenhum carro pendente neste vídeo.</p>}

          {(data.warehouses.length > 0 || data.people.length > 0) && (
            <div className="mt-6 grid gap-4 md:grid-cols-2">
              <Card className="p-4">
                <h3 className="mb-2 font-semibold">Locais novos</h3>
                {data.warehouses.map((item) => (
                  <NamedItem key={item.id} item={item} url={video.url} yid={yid} />
                ))}
                {!data.warehouses.length && <p className="text-sm text-stone-500">Nenhum.</p>}
              </Card>
              <Card className="p-4">
                <h3 className="mb-2 font-semibold">Pessoas novas</h3>
                {data.people.map((item) => (
                  <NamedItem key={item.id} item={item} url={video.url} yid={yid} />
                ))}
                {!data.people.length && <p className="text-sm text-stone-500">Nenhuma.</p>}
              </Card>
            </div>
          )}
        </section>
      </div>
      {(approve.pending || reject.pending) && (
        <BusyOverlay
          title={approve.pending ? "Aprovando o vídeo…" : "Descartando a análise…"}
          text={approve.pending ? "Gravando os carros, eventos, aliases, locais e pessoas no catálogo." : "As sugestões voltam a ficar disponíveis para uma nova análise."}
        />
      )}
      <datalist id="warehouse-names">
        {data.options.warehouses.map((w) => (
          <option key={w} value={w} />
        ))}
      </datalist>
    </EditContext.Provider>
  );
}

/** Camada sobre a página enquanto uma ação demorada roda (impede cliques e mostra o andamento). */
function BusyOverlay({ title, text }: { title: string; text: string }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/50 p-4 backdrop-blur-sm" role="alertdialog" aria-busy="true" aria-live="assertive">
      <div className="flex max-w-sm items-center gap-4 rounded-2xl bg-white p-5 shadow-2xl">
        <Spinner className="h-8 w-8 shrink-0 text-brass-600" />
        <div>
          <p className="font-semibold">{title}</p>
          <p className="mt-0.5 text-sm text-stone-600">{text}</p>
        </div>
      </div>
    </div>
  );
}

const toggleState = (s: SuggestionState): SuggestionState => (s === "rejected" ? "pending" : "rejected");

/** Aplica `fn` a todas as sugestões da revisão e recalcula se cada grupo ficou todo rejeitado. */
function mapSuggestions(d: ReviewVideo, fn: (s: Suggestion) => Suggestion): ReviewVideo {
  const m = (s: Suggestion | null) => (s ? fn(s) : null);
  return {
    ...d,
    groups: d.groups.map((g) => {
      const next = { ...g, new_car: m(g.new_car), update: m(g.update), aliases: g.aliases.map(fn), events: g.events.map(fn) };
      const items = [next.new_car, next.update, ...next.aliases, ...next.events].filter((x): x is Suggestion => !!x);
      return { ...next, rejected: items.length > 0 && items.every((x) => x.state === "rejected") };
    }),
    warehouses: d.warehouses.map(fn),
    people: d.people.map(fn),
  };
}

/**
 * Rejeitar/restaurar (tags, eventos, dados citados, locais, pessoas, carro inteiro): muda na tela na hora
 * e grava em segundo plano; a revisão é recarregada depois (e volta ao estado do servidor se der erro).
 */
function useStateToggle(yid: string) {
  const qc = useQueryClient();
  const tracker = useContext(EditContext);
  const apply = (fn: (s: Suggestion) => Suggestion, request: () => Promise<unknown>) => {
    qc.cancelQueries({ queryKey: ["admin", "review", yid] });
    qc.setQueryData<ReviewVideo>(["admin", "review", yid], (d) => d && mapSuggestions(d, fn));
    tracker?.write(request);
  };
  return {
    suggestion: (id: number, state: SuggestionState) =>
      apply((s) => (s.id === id ? { ...s, state } : s), () => api.post(`/suggestions/${id}/state`, { state })),
    group: (g: ReviewGroup, state: SuggestionState) => {
      const ids = new Set([g.new_car, g.update, ...g.aliases, ...g.events].filter((x): x is Suggestion => !!x).map((x) => x.id));
      apply((s) => (ids.has(s.id) ? { ...s, state } : s), () => api.post(`/review/${yid}/group-state`, { group_key: g.key, state }));
    },
  };
}

function GroupCard({ g, data }: { g: ReviewGroup; data: ReviewVideo }) {
  const yid = data.video.youtube_id;
  const head = g.new_car ?? g.update;
  const toggle = useStateToggle(yid);
  // carro citado no texto da análise -> "vincular a este" (mesma ação do "Trocar vínculo")
  const relink = useAction((target: string) => api.post(`/review/${yid}/link`, { group_key: g.key, target }), {
    invalidate: [["admin", "review", yid], ["admin", "review-queue"]],
  });
  const linkedKey = g.car ? `car:${g.car.id}` : g.pending ? `pending:${g.pending.id}` : null;

  return (
    <Card
      className={`mb-4 p-4 ${g.rejected ? "opacity-60" : ""} ${g.low_confidence && !g.rejected ? "ring-2 ring-amber-400" : ""}`}
    >
      <div className="mb-2 flex flex-wrap items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {g.car ? (
              <Chip className="bg-teal-100 text-teal-800">No catálogo</Chip>
            ) : g.pending ? (
              <Chip className="bg-sky-100 text-sky-800">NOVO · proposto em {g.pending.video_date ? dateBR(g.pending.video_date) : "?"}</Chip>
            ) : (
              <Chip className="bg-sky-100 text-sky-800">NOVO</Chip>
            )}
            <h3 className={`font-semibold ${g.rejected ? "line-through" : ""}`}>
              {g.car ? (
                <Link to={`/cars/${g.car.id}`} target="_blank" className="hover:text-brass-600">
                  {g.title}
                </Link>
              ) : (
                g.title
              )}
            </h3>
            {g.car && <StatusBadge status={g.car.status} />}
          </div>
          {head?.link_reason && (
            <p className={`mt-1 text-xs ${g.low_confidence ? "text-amber-800" : "text-stone-500"}`}>
              Vínculo {Math.round((head.link_confidence ?? 0) * 100)}% —{" "}
              <MentionText text={head.link_reason} mentions={data.mentions} linkedKey={linkedKey} onLink={g.rejected ? undefined : (key) => relink.run(key)} />
            </p>
          )}
          {g.pending?.video && <p className="mt-1 text-xs text-stone-500">Proposto no vídeo “{g.pending.video.title}”. Aprovar este vídeo cria o carro.</p>}
          {g.review_note && (
            <p className="mt-1 text-xs text-amber-800">
              ⚠ <MentionText text={g.review_note} mentions={data.mentions} linkedKey={linkedKey} />
            </p>
          )}
        </div>
        <Button
          size="sm"
          title={g.rejected ? undefined : "Não é um carro da coleção ou não deve entrar no catálogo"}
          onClick={() => toggle.group(g, g.rejected ? "pending" : "rejected")}
        >
          {g.rejected ? "Desfazer" : "Ignorar carro"}
        </Button>
      </div>

      {!g.rejected && (
        <>
          <Relink g={g} yid={yid} />
          {g.new_car && <IdentificationFields s={g.new_car} options={data.options} />}
          {!g.new_car && g.update && <UpdateFields g={g} s={g.update} options={data.options} onToggle={(st) => toggle.suggestion(g.update!.id, st)} />}

          {(g.aliases.length > 0 || (g.car?.aliases.length ?? 0) > 0) && (
            <div className="mb-3 flex flex-wrap items-center gap-1 text-xs">
              <span className="mr-1 text-stone-500">Aliases:</span>
              {g.car?.aliases.map((a) => (
                <Chip key={a} className="bg-stone-100 text-stone-500">
                  {a}
                </Chip>
              ))}
              {g.aliases.map((a) => (
                <button
                  key={a.id}
                  onClick={() => toggle.suggestion(a.id, toggleState(a.state))}
                  title={a.state === "rejected" ? "Clique para usar" : "Clique para descartar"}
                  className={`rounded-full px-2 py-0.5 font-medium ${
                    a.state === "rejected" ? "bg-stone-100 text-stone-400 line-through" : "bg-sky-50 text-sky-800 ring-1 ring-sky-200"
                  }`}
                >
                  + {String(a.payload.alias)}
                </button>
              ))}
            </div>
          )}

          <ol className="space-y-2">
            {g.events.map((e) => (
              <EventItem key={e.id} e={e} url={data.video.url} options={data.options} onToggle={() => toggle.suggestion(e.id, toggleState(e.state))} />
            ))}
            {!g.events.length && <li className="text-xs text-stone-500">Sem eventos neste vídeo.</li>}
          </ol>
        </>
      )}
    </Card>
  );
}

function Relink({ g, yid }: { g: ReviewGroup; yid: string }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 300);
    return () => clearTimeout(t);
  }, [q]);
  const { data } = useLinkOptions(yid, debounced, open);
  const link = useAction((target: string) => api.post(`/review/${yid}/link`, { group_key: g.key, target }), { invalidate: useReviewKeys(yid) });
  return (
    <details className="mb-3 text-sm" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="inline cursor-pointer font-medium text-brass-600 hover:underline">Trocar vínculo</summary>
      <div className="mt-2 space-y-2 rounded-xl bg-stone-50 p-3 ring-1 ring-stone-200">
        <div className="flex flex-wrap items-center gap-2">
          <input type="search" className={`${inputClass} max-w-xs`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar carro por nome ou alias…" />
          {!g.new_car && (
            <Button size="sm" busy={link.pending} onClick={() => link.run("new")}>
              É um carro novo
            </Button>
          )}
        </div>
        {data && (
          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <p className="mb-1 text-xs font-medium text-stone-500">No catálogo</p>
              <ul className="space-y-0.5">
                {data.cars.map((c) => (
                  <li key={c.id}>
                    <button className="text-left hover:text-brass-600 hover:underline" onClick={() => link.run(`car:${c.id}`)}>
                      {c.name}
                    </button>
                  </li>
                ))}
                {!data.cars.length && <li className="text-xs text-stone-400">Nenhum.</li>}
              </ul>
            </div>
            <div>
              <p className="mb-1 text-xs font-medium text-stone-500">Novos, propostos em outros vídeos</p>
              <ul className="space-y-0.5">
                {data.pendings.map((p) => (
                  <li key={p.id}>
                    <button className="text-left hover:text-brass-600 hover:underline" onClick={() => link.run(`pending:${p.id}`)}>
                      {p.name}
                    </button>
                    <span className="text-xs text-stone-500"> · {p.video_date ? dateBR(p.video_date) : "?"}</span>
                  </li>
                ))}
                {!data.pendings.length && <li className="text-xs text-stone-400">Nenhum.</li>}
              </ul>
            </div>
          </div>
        )}
      </div>
    </details>
  );
}

/** Campo editado inline: salva ao sair do campo, só se mudou. */
function useBlurSave(save: (value: string) => void) {
  return (e: FocusEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    const el = e.currentTarget;
    if (el.value !== el.defaultValue) {
      el.defaultValue = el.value;
      save(el.value);
    }
  };
}

const fieldValue = (key: CarFieldKey, raw: string): string | number | null => {
  const t = raw.trim();
  if (key === "year") return /^\d+$/.test(t) ? Number(t) : null;
  return t || null;
};

function IdentificationFields({ s, options }: { s: Suggestion; options: ReviewOptions }) {
  const edit = useEdit();
  const ident = (s.payload.identification ?? {}) as Identification;
  return (
    <div className="mb-3 grid grid-cols-2 gap-2 md:grid-cols-4">
      {(Object.entries(options.field_labels) as [CarFieldKey, string][]).map(([key, label]) => (
        <FieldInput key={key} label={label} defaultValue={ident[key]} numeric={key === "year"} onSave={(v) => edit(s.id, { [key]: fieldValue(key, v) })} />
      ))}
    </div>
  );
}

function UpdateFields({ g, s, options, onToggle }: { g: ReviewGroup; s: Suggestion; options: ReviewOptions; onToggle: (st: SuggestionState) => void }) {
  const edit = useEdit();
  const changes = (s.payload.changes ?? {}) as Identification;
  const keys = (Object.keys(changes) as CarFieldKey[]).filter((k) => k in options.field_labels);
  if (!keys.length) return null;
  return (
    <div className={`mb-3 ${s.state === "rejected" ? "opacity-50" : ""}`}>
      <div className="mb-1 flex items-center gap-2">
        <span className="text-xs font-medium text-stone-600">Dados citados neste vídeo</span>
        <button className="text-xs font-medium text-brass-600 hover:underline" onClick={() => onToggle(toggleState(s.state))}>
          {s.state === "rejected" ? "aplicar" : "não aplicar"}
        </button>
      </div>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        {keys.map((key) => {
          const old = g.car?.fields[key];
          return (
            <FieldInput
              key={key}
              label={
                <span>
                  {options.field_labels[key]}
                  {old !== null && old !== undefined && old !== "" && (
                    <>
                      : <s>{String(old)}</s> →
                    </>
                  )}
                </span>
              }
              defaultValue={changes[key]}
              numeric={key === "year"}
              onSave={(v) => edit(s.id, { [key]: fieldValue(key, v) })}
            />
          );
        })}
      </div>
    </div>
  );
}

function FieldInput({ label, defaultValue, numeric, onSave }: { label: ReactNode; defaultValue: unknown; numeric?: boolean; onSave: (v: string) => void }) {
  const onBlur = useBlurSave(onSave);
  return (
    <label className="flex flex-col gap-0.5 text-xs text-stone-500">
      {label}
      <input className={inputClass} defaultValue={defaultValue === null || defaultValue === undefined ? "" : String(defaultValue)} inputMode={numeric ? "numeric" : undefined} onBlur={onBlur} />
    </label>
  );
}

function EventItem({ e, url, options, onToggle }: { e: Suggestion; url: string; options: ReviewOptions; onToggle: () => void }) {
  const edit = useEdit();
  const p = e.payload as unknown as EventPayload;
  const rejected = e.state === "rejected";
  const saveDescription = useBlurSave((v) => edit(e.id, { description: v }));
  const saveWarehouse = useBlurSave((v) => edit(e.id, { new_warehouse: v.trim() || null }));
  const savePeople = useBlurSave((v) =>
    edit(e.id, {
      people: v
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean),
    }),
  );
  return (
    <li className={`rounded-xl p-2 ring-1 ring-stone-200 ${rejected ? "bg-stone-50 opacity-50" : "bg-white"}`}>
      <div className="flex flex-wrap items-center gap-2">
        {e.timestamp_s !== null && <SeekLink seconds={e.timestamp_s} url={url} />}
        <select className={small} defaultValue={p.type} onChange={(ev) => edit(e.id, { type: ev.target.value as EventType })}>
          {options.event_types.map((t) => (
            <option key={t} value={t}>
              {EVENT[t].label}
            </option>
          ))}
        </select>
        <select
          className={small}
          title="Novo status do carro"
          defaultValue={p.new_status ?? ""}
          onChange={(ev) => edit(e.id, { new_status: (ev.target.value || null) as CarStatus | null })}
        >
          <option value="">status: sem mudança</option>
          {options.car_statuses.map((st) => (
            <option key={st} value={st}>
              → {STATUS[st].label}
            </option>
          ))}
        </select>
        <input className={`${small} w-40`} list="warehouse-names" placeholder="local: sem mudança" defaultValue={p.new_warehouse ?? ""} onBlur={saveWarehouse} />
        <button className={`ml-auto text-xs font-medium ${rejected ? "text-brass-600 hover:underline" : "text-red-700 hover:underline"}`} onClick={onToggle}>
          {rejected ? "Restaurar" : "Rejeitar"}
        </button>
      </div>
      <textarea rows={1} className={`${inputClass} mt-1 resize-none [field-sizing:content]`} defaultValue={p.description} onBlur={saveDescription} />
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <q className="min-w-0 flex-1 text-xs italic text-stone-600">{e.quote}</q>
        <input className={`${small} w-48`} placeholder="pessoas (separadas por vírgula)" defaultValue={(p.people ?? []).join(", ")} onBlur={savePeople} />
      </div>
    </li>
  );
}

function NamedItem({ item, url, yid }: { item: Suggestion; url: string; yid: string }) {
  const edit = useEdit();
  const toggle = useStateToggle(yid);
  const rejected = item.state === "rejected";
  const saveName = useBlurSave((v) => edit(item.id, { name: v }));
  const saveRole = useBlurSave((v) => edit(item.id, { role: v }));
  return (
    <div className={`flex flex-wrap items-center gap-2 border-b border-stone-100 py-1.5 last:border-0 ${rejected ? "opacity-50" : ""}`}>
      <input className={`${small} min-w-32 flex-1 text-sm ${rejected ? "line-through" : ""}`} defaultValue={String(item.payload.name ?? "")} onBlur={saveName} />
      {item.kind === "new_person" && <input className={`${small} w-36 text-sm`} placeholder="papel" defaultValue={String(item.payload.role ?? "")} onBlur={saveRole} />}
      {item.timestamp_s !== null && <SeekLink seconds={item.timestamp_s} url={url} title={item.quote ?? undefined} />}
      <button className={`text-xs font-medium ${rejected ? "text-brass-600 hover:underline" : "text-red-700 hover:underline"}`} onClick={() => toggle.suggestion(item.id, toggleState(item.state))}>
        {rejected ? "Restaurar" : "Rejeitar"}
      </button>
    </div>
  );
}
