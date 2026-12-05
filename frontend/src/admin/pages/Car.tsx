import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { Timeline } from "../../components/Timeline";
import { CarImage, PlaceBadge, StatusBadge } from "../../components/ui";
import { EVENT, formatDate, plural, useTitle } from "../../format";
import { api, useAdminCar, useAdminCars, useFrames, type AdminCar } from "../api";
import { CarForm } from "../components/CarForm";
import { CarPicker } from "../components/CarPicker";
import { ErrorState } from "../components/States";
import { AdminHeader, Button, Card, Field, PageSkeleton, inputClass } from "../components/ui";
import { useAction, useFeedback } from "../feedback";
import { duration } from "../labels";

export function Car() {
  const id = Number(useParams().id);
  const { data, error, refetch } = useAdminCar(id);
  useTitle(data?.car.name);
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return <CarPage key={id} data={data} />;
}

// tudo o que mostra este carro (ou a lista) precisa recarregar depois de uma edição
const carKeys = (id: number) => [
  ["admin", "car", id],
  ["admin", "cars"],
  ["admin", "summaries"],
  ["car", id],
  ["cars"],
  ["meta"],
  ["warehouses"],
  ["warehouse"],
];

function CarPage({ data }: { data: AdminCar }) {
  const { car } = data;
  const invalidate = carKeys(car.id);
  const pickerRef = useRef<HTMLDetailsElement>(null);
  const [pickerOpen, setPickerOpen] = useState(false);

  const save = useAction((f: object) => api.post(`/cars/${car.id}`, f), { invalidate });
  const removePhoto = useAction(() => api.post(`/cars/${car.id}/cover`, { frame: null }), {
    invalidate,
    confirm: "Remover a foto principal? A ficha volta a usar a imagem do vídeo mais recente.",
  });
  const deleteEvent = useAction((eventId: number) => api.del(`/events/${eventId}`), {
    invalidate,
    confirm: { text: "Remover este evento da linha do tempo? O status e o local do carro serão recalculados.", danger: true, confirmLabel: "Remover" },
  });

  // separar fichas: mover um evento ou alias para outro carro (os dois carros são recarregados)
  const [moving, setMoving] = useState<Moving | null>(null);
  const { confirm } = useFeedback();
  const allCars = [["admin", "car"], ["admin", "cars"], ["car"], ["cars"], ["meta"], ["warehouses"], ["warehouse"]];
  const move = useAction(
    (v: { what: Moving; carId: number }) =>
      v.what.kind === "event"
        ? api.post(`/events/${v.what.id}/move`, { car_id: v.carId })
        : api.post(`/cars/${car.id}/aliases/${v.what.id}/move`, { car_id: v.carId }),
    { invalidate: allCars },
  );
  const pickTarget = async (target: { id: number; name: string }) => {
    if (!moving) return;
    const what = moving.kind === "event" ? "este evento" : `o alias “${moving.label}”`;
    setMoving(null);
    const extra = moving.kind === "event" ? " O status e o local dos dois carros serão recalculados." : "";
    if (await confirm(`Mover ${what} para “${target.name}” (#${target.id})?${extra}`, { confirmLabel: "Mover" })) {
      move.run({ what: moving, carId: target.id });
    }
  };

  const openPicker = () => {
    if (pickerRef.current) pickerRef.current.open = true;
    pickerRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <div>
      <AdminHeader title={car.name} back={{ to: "/cars", label: "Carros" }} />

      <Card className="flex flex-col gap-5 p-4 md:flex-row">
        <div className="shrink-0 md:w-80">
          <CarImage src={data.image} alt="" className="aspect-video w-full rounded-lg" />
          {!data.cover_photo && data.image && <p className="mt-1 text-xs text-stone-500">Imagem do vídeo mais recente em que o carro aparece.</p>}
          <div className="mt-1 flex gap-3 text-xs">
            <button className="font-medium text-brass-600 hover:underline" onClick={openPicker}>
              Escolher foto
            </button>
            {data.cover_photo && (
              <button className="text-stone-500 hover:text-red-700" onClick={() => removePhoto.run()}>
                remover foto
              </button>
            )}
          </div>
        </div>
        <div className="min-w-0 flex-1 space-y-2">
          {car.nickname && <p className="italic text-stone-600">“{car.nickname}”</p>}
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={car.status} size="md" />
            {car.warehouse && <PlaceBadge {...car.warehouse} />}
            {car.state_as_of && <span className="text-xs text-stone-500">desde o vídeo de {formatDate(car.state_as_of)}</span>}
          </div>
          <p className="text-xs text-stone-500">Status e local vêm do evento mais recente (pela data do vídeo). Para mudá-los, aprove, remova ou mova eventos.</p>
          <p className="text-sm text-stone-600">
            {plural(car.events, "evento", "eventos")} em {plural(car.videos.length, "vídeo", "vídeos")}
          </p>
        </div>
      </Card>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section>
          <details ref={pickerRef} className="mb-4 rounded-2xl bg-white p-4 shadow-sm ring-1 ring-stone-200" onToggle={(e) => setPickerOpen(e.currentTarget.open)}>
            <summary className="cursor-pointer font-semibold">Escolher foto principal</summary>
            <p className="mb-3 mt-1 text-xs text-stone-500">
              Frames do vídeo no momento de cada evento e alguns segundos depois. Clique na imagem em que o carro aparece melhor.
            </p>
            {pickerOpen && <FramePicker carId={car.id} cover={data.cover_photo} />}
          </details>

          <SummaryCard data={data} invalidate={invalidate} />

          <h2 className="mb-3 text-lg font-semibold">Linha do tempo</h2>
          <Timeline
            events={car.timeline}
            actions={(e) => (
              <span className="flex gap-3">
                <button
                  className="text-xs text-stone-400 hover:text-brass-600"
                  title="Este evento é de outro carro (ex.: dois carros iguais numa ficha só)"
                  onClick={() => setMoving({ kind: "event", id: e.id, label: e.description })}
                >
                  mover
                </button>
                <button className="text-xs text-stone-400 hover:text-red-700" title="Remover este evento" onClick={() => deleteEvent.run(e.id)}>
                  remover
                </button>
              </span>
            )}
          />
        </section>

        <aside className="space-y-4">
          <Card className="p-4">
            <h2 className="mb-3 font-semibold">Ficha</h2>
            <CarForm key={car.id} initial={car} submitLabel="Salvar ficha" busy={save.pending} onSubmit={(f) => save.run(f)} />
          </Card>
          <Aliases data={data} invalidate={invalidate} onMove={(a) => setMoving({ kind: "alias", id: a.id, label: a.alias })} />
          <Card className="space-y-2 p-4">
            <h2 className="font-semibold">Vídeos em que aparece</h2>
            <ul className="space-y-1 text-sm">
              {car.videos.map(({ video, events }) => (
                <li key={video.youtube_id}>
                  <Link to={`/videos/${video.youtube_id}`} className="text-brass-600 hover:underline">
                    {video.title}
                  </Link>
                  <span className="text-xs text-stone-500">
                    {" "}
                    · {formatDate(video.published_at)} · {plural(events, "evento", "eventos")}
                  </span>
                </li>
              ))}
              {!car.videos.length && <li className="text-stone-500">Nenhum.</li>}
            </ul>
          </Card>
          <MergeCar carId={car.id} invalidate={invalidate} />
        </aside>
      </div>
      {moving && (
        <CarPicker
          title={moving.kind === "event" ? "Mover evento para outro carro" : "Mover alias para outro carro"}
          description={moving.kind === "event" ? `“${moving.label}”` : `Alias “${moving.label}”`}
          excludeId={car.id}
          onPick={pickTarget}
          onClose={() => setMoving(null)}
        />
      )}
    </div>
  );
}

interface Moving {
  kind: "event" | "alias";
  id: number;
  label: string;
}

/** Resumo do carro: o texto do site público, se está em dia, e as ações (gerar de novo, editar). */
function SummaryCard({ data, invalidate }: { data: AdminCar; invalidate: unknown[][] }) {
  const { summary } = data;
  const id = data.car.id;
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const generate = useAction(() => api.post(`/cars/${id}/summary/generate`), {
    invalidate,
    confirm: summary.edited ? { text: "Gerar um resumo novo? O texto editado à mão será substituído.", confirmLabel: "Gerar" } : undefined,
  });
  const save = useAction((t: string) => api.post(`/cars/${id}/summary`, { text: t }), { invalidate, onSuccess: () => setEditing(false) });
  const newEvents = summary.current_events - summary.events;

  return (
    <Card className="mb-6 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">Resumo</h2>
        {summary.text && (
          <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${summary.edited ? "bg-sky-50 text-sky-800" : "bg-violet-50 text-violet-800"}`}>
            {summary.edited ? "editado à mão" : "✦ gerado por IA"}
          </span>
        )}
        {summary.stale && (
          <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
            {!summary.text ? "ainda não gerado" : newEvents > 0 ? `desatualizado: ${plural(newEvents, "atualização nova", "atualizações novas")}` : "desatualizado"}
          </span>
        )}
        <span className="ml-auto flex gap-2">
          {!editing && summary.text && (
            <Button
              size="sm"
              onClick={() => {
                setText(summary.text ?? "");
                setEditing(true);
              }}
            >
              Editar
            </Button>
          )}
          {!editing && (
            <Button size="sm" variant={summary.stale ? "primary" : "secondary"} busy={generate.pending} onClick={() => generate.run()} disabled={!summary.current_events}>
              {summary.text ? "Gerar de novo" : "Gerar resumo"}
            </Button>
          )}
        </span>
      </div>

      {editing ? (
        <div className="mt-3 space-y-2">
          <textarea className={`${inputClass} min-h-60 text-[15px] leading-relaxed`} value={text} onChange={(e) => setText(e.target.value)} />
          <p className="text-xs text-stone-500">
            Separe os parágrafos com uma linha em branco. O texto editado não é substituído pela geração em lote; deixe vazio para remover o resumo.
          </p>
          <div className="flex justify-end gap-2">
            <Button size="sm" onClick={() => setEditing(false)}>
              Cancelar
            </Button>
            <Button size="sm" variant="primary" busy={save.pending} onClick={() => save.run(text)}>
              Salvar resumo
            </Button>
          </div>
        </div>
      ) : summary.text ? (
        <div className="mt-3 space-y-3 text-[15px] leading-relaxed text-stone-800">
          {summary.text.split(/\n\s*\n/).map((p, i) => (
            <p key={i}>{p.trim()}</p>
          ))}
        </div>
      ) : (
        <p className="mt-2 text-sm text-stone-500">
          {summary.current_events
            ? "Este carro ainda não tem resumo. Gere aqui (uns 10 s) ou pela lista de carros, junto com os outros."
            : "O resumo é escrito a partir das atualizações, e este carro ainda não tem nenhuma."}
        </p>
      )}

      {summary.text && !editing && (
        <p className="mt-3 text-xs text-stone-400">
          Cobre {plural(summary.events, "atualização", "atualizações")}
          {summary.updated_at && ` · ${summary.edited ? "editado" : "gerado"} em ${formatDate(summary.updated_at.slice(0, 10))}`}
          {!summary.edited && summary.cost_usd > 0 && ` · US$ ${summary.cost_usd.toFixed(3)}`}
          {summary.edited && summary.stale && " · editado à mão: não entra na geração em lote"}
        </p>
      )}
    </Card>
  );
}

function FramePicker({ carId, cover }: { carId: number; cover: string | null }) {
  const { data, error } = useFrames(carId, true);
  const choose = useAction((frame: string) => api.post(`/cars/${carId}/cover`, { frame }), { invalidate: carKeys(carId) });
  const [broken, setBroken] = useState<Set<string>>(new Set());
  if (error) return <p className="text-sm text-red-700">{error.message}</p>;
  if (!data) return <p className="text-sm text-stone-500">Carregando…</p>;
  if (!data.length) return <p className="text-sm text-stone-500">Este carro ainda não tem eventos; não há momentos de vídeo para escolher.</p>;
  return (
    <div className="space-y-3">
      {data.map((g) => (
        <div key={`${g.video.youtube_id}-${g.event_id}`}>
          <div className="mb-1 text-xs text-stone-500">
            {formatDate(g.date)} · {EVENT[g.type].label} · {g.description}
          </div>
          {g.available ? (
            <div className="grid grid-cols-3 gap-2">
              {g.frames.map((name, i) =>
                broken.has(name) ? null : (
                  <button
                    key={name}
                    disabled={choose.pending}
                    onClick={() => choose.run(name)}
                    title="Usar como foto principal"
                    className={`group relative overflow-hidden rounded-lg ring-brass-500 hover:ring-4 ${cover === `frames/${name}` ? "ring-4" : ""}`}
                  >
                    <img
                      src={`/api/admin/cars/${carId}/frames/${name}`}
                      alt={`[${duration(g.times[i])}]`}
                      loading="lazy"
                      className="aspect-video w-full bg-stone-200 object-cover"
                      onError={() => setBroken((b) => new Set(b).add(name))}
                    />
                    <span className="absolute bottom-1 left-1 rounded-full bg-black/60 px-1.5 text-xs text-white">{duration(g.times[i])}</span>
                  </button>
                ),
              )}
            </div>
          ) : (
            <p className="text-xs text-stone-400">O vídeo não está baixado neste computador; não dá para extrair frames.</p>
          )}
        </div>
      ))}
    </div>
  );
}

function Aliases({ data, invalidate, onMove }: { data: AdminCar; invalidate: unknown[][]; onMove: (a: { id: number; alias: string }) => void }) {
  const [alias, setAlias] = useState("");
  const add = useAction((a: string) => api.post(`/cars/${data.car.id}/aliases`, { alias: a }), { invalidate, onSuccess: () => setAlias("") });
  const remove = useAction((aliasId: number) => api.del(`/cars/${data.car.id}/aliases/${aliasId}`), { invalidate, toast: false });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (alias.trim()) add.run(alias.trim());
  };
  return (
    <Card className="space-y-2 p-4">
      <h2 className="font-semibold">Aliases</h2>
      <p className="text-xs text-stone-500">Como o Alexandre chama este carro nos vídeos. Ajudam o Claude a reconhecê-lo.</p>
      <div className="flex flex-wrap gap-1">
        {data.alias_items.map((a) => (
          <span key={a.id} className="inline-flex items-center gap-1 rounded-full bg-stone-100 px-2 py-0.5 text-xs text-stone-700">
            {a.alias}
            <button className="text-stone-400 hover:text-brass-600" onClick={() => onMove(a)} title="Mover para outro carro" aria-label={`Mover ${a.alias} para outro carro`}>
              ⇄
            </button>
            <button className="text-stone-400 hover:text-red-700" onClick={() => remove.run(a.id)} aria-label={`Remover ${a.alias}`}>
              ✕
            </button>
          </span>
        ))}
        {!data.alias_items.length && <span className="text-xs text-stone-500">Nenhum.</span>}
      </div>
      <form className="flex gap-2" onSubmit={submit}>
        <input className={inputClass} value={alias} onChange={(e) => setAlias(e.target.value)} placeholder="novo alias, ex.: o Dart vermelho" />
        <Button type="submit" size="sm" busy={add.pending}>
          Adicionar
        </Button>
      </form>
    </Card>
  );
}

function MergeCar({ carId, invalidate }: { carId: number; invalidate: unknown[][] }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 300);
    return () => clearTimeout(t);
  }, [q]);
  const { data } = useAdminCars({ q: debounced });
  const options = open ? (data ?? []).filter((c) => c.id !== carId).slice(0, 15) : [];
  const { confirm } = useFeedback();
  const merge = useAction((otherId: number) => api.post(`/cars/${carId}/merge`, { other_id: otherId }), { invalidate });
  const ask = async (c: { id: number; name: string; events: number }) => {
    const text = `Mesclar “${c.name}” (${plural(c.events, "evento", "eventos")}) nesta ficha? A ficha “${c.name}” será apagada e tudo dela vem para cá.`;
    if (await confirm(text, { danger: true, confirmLabel: "Mesclar" })) merge.run(c.id);
  };
  return (
    <details className="rounded-2xl bg-white p-4 shadow-sm ring-1 ring-stone-200" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold">Mesclar com outro carro…</summary>
      <p className="mt-2 text-xs text-stone-500">
        Use quando a mesma ficha foi criada duas vezes. A outra ficha é apagada, e os eventos, aliases e dados dela vêm para esta.
      </p>
      <Field label="" className="mt-2">
        <input type="search" className={inputClass} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar a ficha duplicada…" />
      </Field>
      <ul className="mt-2 divide-y divide-stone-100">
        {options.map((c) => (
          <li key={c.id} className="flex items-center gap-2 py-1.5 text-sm">
            <CarImage src={c.image} alt="" className="aspect-video w-14 shrink-0 rounded" />
            <span className="min-w-0 flex-1 truncate">
              {c.name} <span className="text-xs text-stone-500">· {plural(c.events, "evento", "eventos")}</span>
            </span>
            <Button size="sm" variant="danger" busy={merge.pending} onClick={() => ask(c)}>
              Mesclar aqui
            </Button>
          </li>
        ))}
      </ul>
    </details>
  );
}

