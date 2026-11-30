import { useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { useCar, type EventType } from "../api";
import { carTitle } from "../components/CarCard";
import { ActivityChart } from "../components/car/ActivityChart";
import { JourneyRow, PeopleList, StatsStrip, TypeBreakdown } from "../components/car/Insights";
import { MonthsTab, TypesTab, VideosTab } from "../components/car/Tabs";
import { CarImage, PlaceBadge, QueryState, StatusBadge } from "../components/ui";
import { activityBuckets, journey, monthGroups, peopleCounts, typeCounts, videoGroups } from "../carStats";
import { capitalize, formatDate, plural, useTitle } from "../format";

const FIELDS = [
  ["make", "Marca"],
  ["model", "Modelo"],
  ["version", "Versão"],
  ["year", "Ano"],
  ["color", "Cor"],
  ["nickname", "Apelido"],
  ["plate", "Placa"],
  ["chassis", "Chassi"],
] as const;

type Tab = "linha" | "tipo" | "videos";
const TABS: { id: Tab; label: string }[] = [
  { id: "linha", label: "Linha do tempo" },
  { id: "tipo", label: "Por tipo" },
  { id: "videos", label: "Por vídeo" },
];

export function Car() {
  const id = Number(useParams().id);
  const car = useCar(id);
  useTitle(car.data?.name);

  // aba, tipo e mês ficam no endereço (?aba=tipo&tipo=problem, ?mes=2026-10), para dar para compartilhar
  const [params, setParams] = useSearchParams();
  const tab: Tab = (["tipo", "videos"] as const).find((t) => t === params.get("aba")) ?? "linha";
  const selectedType = (params.get("tipo") as EventType | null) || null;
  const tabsRef = useRef<HTMLDivElement>(null);

  const events = car.data?.timeline ?? [];
  const months = useMemo(() => monthGroups(events), [events]);
  const [openMonths, setOpenMonths] = useState<Set<string> | null>(null);
  const [focusMonth, setFocusMonth] = useState<string | null>(null);
  // por padrão abre o mês pedido no endereço ou o mais recente
  const open = openMonths ?? new Set([params.get("mes") ?? months[0]?.key].filter(Boolean) as string[]);

  function update(changes: Record<string, string | null>) {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(changes)) v ? next.set(k, v) : next.delete(k);
        return next;
      },
      { replace: true, preventScrollReset: true }, // filtros na URL não devem voltar a página ao topo
    );
  }

  function goToMonths(keys: string[]) {
    setOpenMonths(new Set(keys));
    const latest = [...keys].sort().at(-1) ?? null;
    setFocusMonth(latest);
    update({ aba: null, tipo: null, mes: latest });
    if (!latest) tabsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function goToType(type: EventType | null) {
    update({ aba: "tipo", tipo: type, mes: null });
    tabsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  if (car.error) return <QueryState error={car.error} retry={() => car.refetch()} />;
  if (car.isPending) {
    return (
      <div className="container-page grid gap-8 py-10 lg:grid-cols-2">
        <div className="skeleton aspect-[4/3]" />
        <div className="space-y-4">
          <div className="skeleton h-10 w-3/4" />
          <div className="skeleton h-6 w-1/3" />
          <div className="skeleton h-40" />
        </div>
      </div>
    );
  }

  const c = car.data;
  const specs = FIELDS.filter(([k]) => c[k] !== null && c[k] !== "");
  const buckets = activityBuckets(events);
  const types = typeCounts(events);
  const path = journey(events);
  const people = peopleCounts(events);
  const videos = videoGroups(events);
  const oldest = events.at(-1);
  const busiest = [...buckets].sort((a, b) => b.events.length - a.events.length)[0];
  // tipo mais frequente; com empate no topo, mostra "Empate" e os tipos empatados
  const topTypes = types.filter((t) => t.count === types[0]?.count);
  const frequent =
    topTypes.length === 1
      ? { value: `${topTypes[0].icon} ${topTypes[0].label}`, hint: plural(topTypes[0].count, "vez", "vezes") }
      : { value: "Empate", hint: topTypes.map((t) => t.label).join(", ") };

  // a ficha aparece logo abaixo do topo, antes dos números (celular e desktop)
  const fichaCard = (
    <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-stone-200">
      <h2 className="text-2xl font-semibold">Ficha</h2>
      <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4 lg:grid-cols-[repeat(auto-fit,minmax(8rem,1fr))]">
        {specs.map(([k, label]) => (
          <div key={k}>
            <dt className="text-xs font-medium uppercase tracking-wide text-stone-500">{label}</dt>
            <dd className="mt-0.5 text-lg font-semibold leading-snug text-ink">{c[k]}</dd>
          </div>
        ))}
      </dl>
      {c.notes && <p className="mt-4 whitespace-pre-line border-t border-stone-100 pt-4 text-[15px] text-stone-700">{c.notes}</p>}
    </div>
  );

  return (
    <>
      <section className="relative overflow-hidden bg-ink text-white">
        {c.image && <img src={c.image} alt="" aria-hidden className="absolute inset-0 h-full w-full scale-110 object-cover opacity-30 blur-2xl" />}
        <div className="container-page relative grid items-center gap-8 py-10 lg:grid-cols-[1.2fr_1fr] lg:py-14">
          <CarImage src={c.image} caption alt={c.name} className="aspect-video w-full rounded-2xl shadow-2xl ring-1 ring-white/10" />
          <div>
            <Link to="/carros" className="text-sm text-stone-400 hover:text-white">
              ← Todos os carros
            </Link>
            {/* a marca em destaque só quando o título não é só ela (ex.: "Buick" sem modelo) */}
            {c.make && carTitle(c) !== c.make && <p className="mt-4 text-sm font-medium uppercase tracking-[0.2em] text-brass-400">{c.make}</p>}
            <h1 className="mt-1 text-4xl font-bold leading-tight sm:text-5xl">{carTitle(c)}</h1>
            {c.nickname && <p className="mt-2 font-display text-xl italic text-stone-300">“{c.nickname}”</p>}
            <div className="mt-5 flex flex-wrap items-center gap-2">
              <StatusBadge status={c.status} size="md" />
              {c.warehouse && <PlaceBadge {...c.warehouse} />}
              {c.year && <span className="rounded-full bg-white/10 px-3 py-1 text-sm font-medium">{c.year}</span>}
            </div>
          </div>
        </div>
      </section>

      <div className="container-page relative -mt-6">{fichaCard}</div>

      {events.length > 0 && (
        <div className="container-page relative mt-4">
          <StatsStrip
            items={[
              { label: "Primeira aparição", value: formatDate(oldest?.date) },
              { label: "Última atualização", value: formatDate(c.last_date) },
              { label: "Vídeos", value: String(videos.length), hint: plural(events.length, "citação", "citações") },
              { label: "Período mais falado", value: busiest ? capitalize(busiest.long) : "", hint: busiest && plural(busiest.events.length, "atualização", "atualizações") },
              { label: "Mais frequente", ...frequent },
            ]}
          />
        </div>
      )}

      {events.length > 0 && (
        <section className="container-page mt-10 grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-stone-200">
            <div className="mb-6 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-xl font-semibold">Atualizações ao longo do tempo</h2>
              <span className="text-xs text-stone-500">{buckets[0]?.key.length === 7 ? "por mês" : "por ano"} · clique numa barra para ver</span>
            </div>
            <ActivityChart buckets={buckets} onSelect={goToMonths} />
          </div>
          <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-stone-200">
            <h2 className="mb-3 text-xl font-semibold">O que foi feito</h2>
            <TypeBreakdown types={types} onSelect={goToType} />
          </div>
        </section>
      )}

      <div className="container-page mt-10 grid gap-10 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <section ref={tabsRef} className="scroll-mt-20">
          <div role="tablist" aria-label="Formas de ver as atualizações" className="mb-6 flex gap-1 border-b border-stone-200">
            {TABS.map((t) => (
              <button
                key={t.id}
                role="tab"
                type="button"
                aria-selected={tab === t.id}
                onClick={() => update({ aba: t.id === "linha" ? null : t.id, tipo: null, mes: null })}
                className={`-mb-px shrink-0 border-b-2 px-2.5 py-2.5 text-[15px] font-medium transition sm:px-4 sm:text-base ${
                  tab === t.id ? "border-brass-500 text-ink" : "border-transparent text-stone-500 hover:text-ink"
                }`}
              >
                {t.label}
                <span className="ml-1.5 text-sm text-stone-400">
                  {t.id === "linha" ? months.length : t.id === "tipo" ? types.length : videos.length}
                </span>
              </button>
            ))}
          </div>

          {events.length === 0 ? (
            <p className="text-sm text-stone-500">Nenhuma atualização registrada.</p>
          ) : tab === "linha" ? (
            <MonthsTab
              events={events}
              open={open}
              focus={focusMonth}
              onToggle={(m) => {
                const next = new Set(open);
                next.has(m) ? next.delete(m) : next.add(m);
                setOpenMonths(next);
                setFocusMonth(null);
              }}
              onSetOpen={(ms) => {
                setOpenMonths(new Set(ms));
                setFocusMonth(ms.length === 1 ? ms[0] : null);
                if (ms.length === 1) update({ mes: ms[0] });
              }}
            />
          ) : tab === "tipo" ? (
            <TypesTab events={events} selected={selectedType} onSelect={(t) => update({ tipo: t })} />
          ) : (
            <VideosTab events={events} />
          )}
        </section>

        <aside className="space-y-5">
          {c.aliases.length > 0 && (
            <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-stone-200">
              <h2 className="text-xl font-semibold">Também chamado de</h2>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {c.aliases.map((a) => (
                  <span key={a} className="rounded-full bg-paper px-3 py-1 text-sm italic text-stone-700">
                    {a}
                  </span>
                ))}
              </div>
            </div>
          )}

          {events.length > 0 && (
            <div className="space-y-5 rounded-2xl bg-white p-5 shadow-sm ring-1 ring-stone-200">
              <h2 className="text-xl font-semibold">Jornada</h2>
              <JourneyRow title="Situação" steps={path.statuses} empty="Nenhuma mudança de situação citada." />
              <JourneyRow title="Por onde passou" steps={path.places} empty="Nenhum local citado." />
            </div>
          )}

          {people.length > 0 && (
            <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-stone-200">
              <h2 className="text-xl font-semibold">Quem trabalhou nele</h2>
              <p className="mb-3 mt-1 text-xs text-stone-500">Pessoas citadas nas atualizações, com o número de vezes.</p>
              <PeopleList people={people} />
            </div>
          )}
        </aside>
      </div>
    </>
  );
}


