import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useCars, useMeta, type CarCard as Car } from "../api";
import { CarCard, CarGridSkeleton } from "../components/CarCard";
import { CarImage, PageHeader, QueryState, StatusBadge } from "../components/ui";
import { STATUS, formatDate, plural, useTitle } from "../format";

type SortKey = "name" | "year" | "status" | "events" | "last_date";

export function Cars() {
  useTitle("Carros");
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const make = params.get("make") ?? "";
  const warehouse = params.get("warehouse") ?? "";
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
      { replace: true },
    );
  }

  const meta = useMeta();
  const cars = useCars({ q: debounced, status, make, warehouse });
  const hasFilters = Boolean(status || make || warehouse || debounced);

  return (
    <>
      <PageHeader
        title="Carros"
        subtitle={meta.data && `${plural(meta.data.total_cars, "carro", "carros")} na coleção. Busque pelo nome, apelido ou como o Alexandre chama cada um.`}
      />

      <div className="sticky top-16 z-20 border-y border-stone-200 bg-paper/95 backdrop-blur">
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
          <div className="flex flex-wrap gap-1.5">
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
                    setParams({}, { replace: true });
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
              <CarTable cars={cars.data} />
            ) : (
              <div className={`grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 ${cars.isFetching ? "opacity-60" : ""}`}>
                {cars.data.map((c) => (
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

function CarTable({ cars }: { cars: Car[] }) {
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "name", dir: 1 });
  const rows = useMemo(() => {
    const value = (c: Car): string | number => {
      switch (sort.key) {
        case "year":
          return c.year ?? 0;
        case "events":
          return c.events;
        case "last_date":
          return c.last_date ?? "";
        case "status":
          return STATUS[c.status].label;
        default:
          return c.name.toLowerCase();
      }
    };
    return [...cars].sort((a, b) => (value(a) > value(b) ? 1 : value(a) < value(b) ? -1 : 0) * sort.dir);
  }, [cars, sort]);

  const th = (key: SortKey, label: string, className = "") => (
    <th className={`cursor-pointer select-none p-3 font-medium hover:text-ink ${className}`} onClick={() => setSort({ key, dir: sort.key === key ? (-sort.dir as 1 | -1) : 1 })}>
      {label} {sort.key === key ? (sort.dir === 1 ? "↑" : "↓") : ""}
    </th>
  );

  // A tabela rola dentro da própria caixa (que tem a altura da tela, descontados o menu e os filtros):
  // assim o cabeçalho fica preso no topo dela. Com a rolagem da página, a caixa com overflow-x impediria o sticky.
  return (
    <div className="max-h-[calc(100dvh-15rem)] min-h-80 overflow-auto rounded-2xl bg-white shadow-sm ring-1 ring-stone-200">
      <table className="w-full text-sm">
        <thead className="sticky top-0 z-10 bg-stone-50 text-left text-xs uppercase tracking-wide text-stone-500 shadow-[0_1px_0_var(--color-stone-200)]">
          <tr>
            <th className="w-24 p-3" />
            {th("name", "Carro")}
            {th("year", "Ano")}
            <th className="p-3 font-medium">Cor</th>
            {th("status", "Status")}
            <th className="p-3 font-medium">Local</th>
            {th("events", "Atualizações", "text-right")}
            {th("last_date", "Última", "whitespace-nowrap")}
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
                  {[c.make, c.model, c.version].filter(Boolean).join(" ") || c.name}
                </Link>
                {c.nickname && <div className="text-xs italic text-stone-500">“{c.nickname}”</div>}
              </td>
              <td className="p-3">{c.year ?? ""}</td>
              <td className="p-3">{c.color ?? ""}</td>
              <td className="p-3">
                <StatusBadge status={c.status} />
              </td>
              <td className="p-3 text-stone-600">{c.warehouse?.name ?? ""}</td>
              <td className="p-3 text-right tabular-nums">{c.events}</td>
              <td className="whitespace-nowrap p-3 text-stone-600">{formatDate(c.last_date)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
