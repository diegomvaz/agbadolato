import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useCars, useMeta, type CarCard as Car } from "../api";
import { CarCard, CarGridSkeleton, carTitle } from "../components/CarCard";
import { CarImage, PageHeader, QueryState, StatusBadge } from "../components/ui";
import { STATUS, formatDate, plural, useTitle } from "../format";

type SortKey = "name" | "year" | "color" | "status" | "warehouse" | "events" | "last_date";

const HEADER_HEIGHT = 64; // menu do topo (h-16 no Layout)

export function Cars() {
  useTitle("Carros");
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const make = params.get("make") ?? "";
  const warehouse = params.get("warehouse") ?? "";
  const year = params.get("year") ?? "";
  const view = params.get("view") === "table" ? "table" : "gallery";
  const [q, setQ] = useState(params.get("q") ?? "");
  const [debounced, setDebounced] = useState(q);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 250);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    setParam("q", debounced);
  }, [debounced]);

  function setParam(key: string, value: string) {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true, preventScrollReset: true }, // filtros na URL não devem voltar a página ao topo
    );
  }

  const meta = useMeta();
  const cars = useCars({ q: debounced, status, make, warehouse, year });
  const hasFilters = Boolean(status || make || warehouse || year || debounced);
  const gallery = useMemo(() => defaultOrder(cars.data ?? []), [cars.data]);

  // altura da barra de filtros (fixa no topo), para o cabeçalho da tabela grudar logo abaixo dela
  const filtersRef = useRef<HTMLDivElement>(null);
  const [filtersHeight, setFiltersHeight] = useState(0);
  useEffect(() => {
    const el = filtersRef.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setFiltersHeight(el.offsetHeight));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return (
    <>
      <PageHeader
        title="Carros"
        subtitle={meta.data && `${plural(meta.data.total_cars, "carro", "carros")} na coleção. Busque pelo nome, apelido ou como o Alexandre chama cada um.`}
      />

      <div ref={filtersRef} className="sticky top-16 z-20 border-y border-stone-200 bg-paper/95 backdrop-blur">
        <div className="container-page flex flex-col gap-3 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-60 flex-1">
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-stone-400">🔍</span>
              <input
                type="search"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Dart, Opala, “o Galaxie do vovô”…"
                className="w-full rounded-full border border-stone-300 bg-white py-2 pl-9 pr-4 text-sm outline-none focus:border-brass-500 focus:ring-2 focus:ring-brass-400/30"
              />
            </div>
            <Select value={make} onChange={(v) => setParam("make", v)} label="Todas as marcas" options={(meta.data?.makes ?? []).map((m) => [m, m])} />
            <Select
              value={year}
              onChange={(v) => setParam("year", v)}
              label="Todos os anos"
              options={[...(meta.data?.years ?? []).map((y) => [String(y), String(y)] as [string, string]), ["none", "Ano não informado"]]}
            />
            <Select
              value={warehouse}
              onChange={(v) => setParam("warehouse", v)}
              label="Todos os locais"
              options={[...(meta.data?.warehouses ?? []).map((w) => [String(w.id), w.name] as [string, string]), ["none", "Sem local conhecido"]]}
            />
            <div className="flex rounded-full bg-stone-200/70 p-0.5 text-sm">
              {(["gallery", "table"] as const).map((v) => (
                <button
                  key={v}
                  onClick={() => setParam("view", v === "table" ? "table" : "")}
                  className={`rounded-full px-3 py-1.5 font-medium ${view === v ? "bg-white shadow-sm" : "text-stone-600"}`}
                >
                  {v === "gallery" ? "Galeria" : "Tabela"}
                </button>
              ))}
            </div>
          </div>
          {/* no celular, uma linha só com rolagem lateral (a barra é fixa e não pode ocupar meia tela) */}
          <div className="-mx-4 flex gap-1.5 overflow-x-auto px-4 [scrollbar-width:none] sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
            <Chip active={!status} onClick={() => setParam("status", "")}>
              Todos
            </Chip>
            {meta.data?.statuses
              .filter((s) => s.count)
              .map((s) => (
                <Chip key={s.status} active={status === s.status} onClick={() => setParam("status", status === s.status ? "" : s.status)}>
                  <span className={`h-2 w-2 rounded-full ${STATUS[s.status].dot}`} />
                  {s.label} <span className="opacity-60">{s.count}</span>
                </Chip>
              ))}
          </div>
        </div>
      </div>

      <div className="container-page pt-6">
        {cars.error ? (
          <QueryState error={cars.error} retry={() => cars.refetch()} />
        ) : cars.isPending ? (
          <CarGridSkeleton />
        ) : (
          <>
            <div className="mb-4 flex items-center gap-3 text-sm text-stone-500">
              <span>{plural(cars.data.length, "carro encontrado", "carros encontrados")}</span>
              {hasFilters && (
                <button
                  onClick={() => {
                    setQ("");
                    setParams({}, { replace: true, preventScrollReset: true });
                  }}
                  className="font-medium text-brass-600 hover:underline"
                >
                  Limpar filtros
                </button>
              )}
            </div>
            {cars.data.length === 0 ? (
              <div className="rounded-2xl bg-white p-12 text-center text-stone-500 ring-1 ring-stone-200">Nenhum carro com esses filtros.</div>
            ) : view === "table" ? (
              <CarTable cars={cars.data} stickyTop={HEADER_HEIGHT + filtersHeight} />
            ) : (
              <div className={`grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 ${cars.isFetching ? "opacity-60" : ""}`}>
                {gallery.map((c) => (
                  <CarCard key={c.id} car={c} />
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </>
  );
}

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={`flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium ring-1 transition ${
        active ? "bg-ink text-white ring-ink" : "bg-white text-stone-700 ring-stone-300 hover:ring-stone-400"
      }`}
    >
      {children}
    </button>
  );
}

function Select({ value, onChange, label, options }: { value: string; onChange: (v: string) => void; label: string; options: [string, string][] }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={`max-w-48 rounded-full border bg-white px-3 py-2 text-sm outline-none focus:border-brass-500 ${
        value ? "border-brass-500 font-medium" : "border-stone-300"
      }`}
    >
      <option value="">{label}</option>
      {options.map(([v, l]) => (
        <option key={v} value={v}>
          {l}
        </option>
      ))}
    </select>
  );
}

const collator = new Intl.Collator("pt-BR", { sensitivity: "base", numeric: true });
const byTitle = (a: Car, b: Car) => collator.compare(carTitle(a), carTitle(b));

/** Ordem padrão da galeria e da tabela: primeiro os carros com foto escolhida, cada grupo de A a Z. */
function defaultOrder(cars: Car[]): Car[] {
  return [...cars].sort((a, b) => Number(!a.image) - Number(!b.image) || byTitle(a, b));
}

function CarTable({ cars, stickyTop }: { cars: Car[]; stickyTop: number }) {
  // null = ordem padrão (com foto primeiro), até a pessoa clicar numa coluna
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 } | null>(null);
  const rows = useMemo(() => {
    if (!sort) return defaultOrder(cars);
    // null = célula vazia, que vai sempre para o fim (nas duas direções)
    const value = (c: Car): string | number | null => {
      switch (sort.key) {
        case "year":
          return c.year;
        case "color":
          return c.color || null;
        case "status":
          return c.status === "unknown" ? null : STATUS[c.status].label;
        case "warehouse":
          return c.warehouse?.name ?? null;
        case "events":
          return c.events;
        case "last_date":
          return c.last_date;
        default:
          return carTitle(c);
      }
    };
    return [...cars].sort((a, b) => {
      const va = value(a);
      const vb = value(b);
      if (va === null || vb === null) return va === vb ? byTitle(a, b) : va === null ? 1 : -1;
      const cmp = typeof va === "number" && typeof vb === "number" ? va - vb : collator.compare(String(va), String(vb));
      return cmp ? cmp * sort.dir : byTitle(a, b); // empates: sempre A→Z pelo nome
    });
  }, [cars, sort]);

  // O cabeçalho gruda no topo da janela, logo abaixo do menu e da barra de filtros (`stickyTop`).
  // Para isso a caixa não pode ter rolagem própria: `overflow-clip` só recorta os cantos. Em telas
  // estreitas, as colunas secundárias somem para a tabela caber sem rolagem lateral.
  const head = "sticky z-10 bg-stone-50 p-3 font-medium shadow-[0_1px_0_var(--color-stone-200)]";
  const th = (key: SortKey, label: string, className = "") => {
    const dir = sort?.key === key ? sort.dir : null; // direção, se esta é a coluna ativa
    return (
      <th
        style={{ top: stickyTop }}
        aria-sort={dir === 1 ? "ascending" : dir === -1 ? "descending" : "none"}
        className={`${head} group cursor-pointer select-none whitespace-nowrap hover:text-ink ${className}`}
        onClick={() => setSort({ key, dir: dir === 1 ? -1 : 1 })}
      >
        <span className="inline-flex items-center gap-1">
          {label}
          <span className={dir ? "text-ink" : "text-stone-300 group-hover:text-stone-400"}>
            {dir === 1 ? "↑" : dir === -1 ? "↓" : "↕"}
          </span>
        </span>
      </th>
    );
  };

  return (
    <div className="overflow-clip rounded-2xl bg-white shadow-sm ring-1 ring-stone-200">
      <table className="w-full text-sm">
        <thead className="text-left text-xs uppercase tracking-wide text-stone-500">
          <tr>
            <th style={{ top: stickyTop }} className={`${head} w-24`} />
            {th("name", "Carro")}
            {th("year", "Ano", "hidden sm:table-cell")}
            {th("color", "Cor", "hidden md:table-cell")}
            {th("status", "Status", "hidden sm:table-cell")}
            {th("warehouse", "Local", "hidden md:table-cell")}
            {th("events", "Atualizações", "text-right")}
            {th("last_date", "Última", "hidden whitespace-nowrap sm:table-cell")}
          </tr>
        </thead>
        <tbody className="divide-y divide-stone-100">
          {rows.map((c) => (
            <tr key={c.id} className="hover:bg-paper/60">
              <td className="p-2">
                <Link to={`/carros/${c.id}`}>
                  <CarImage src={c.image} alt="" className="aspect-video w-20 rounded-md" />
                </Link>
              </td>
              <td className="p-3">
                <Link to={`/carros/${c.id}`} className="font-medium hover:text-brass-600">
                  {carTitle(c)}
                </Link>
                {c.nickname && <div className="text-xs italic text-stone-500">“{c.nickname}”</div>}
              </td>
              <td className="hidden p-3 sm:table-cell">{c.year ?? ""}</td>
              <td className="hidden p-3 md:table-cell">{c.color ?? ""}</td>
              <td className="hidden p-3 sm:table-cell">
                <StatusBadge status={c.status} />
              </td>
              <td className="hidden p-3 text-stone-600 md:table-cell">{c.warehouse?.name ?? ""}</td>
              <td className="p-3 text-right tabular-nums">{c.events}</td>
              <td className="hidden whitespace-nowrap p-3 text-stone-600 sm:table-cell">{formatDate(c.last_date)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
