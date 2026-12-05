import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useMeta, type CarCard as Car, type CarStatus } from "../../api";
import { CarCard, CarGridSkeleton } from "../../components/CarCard";
import { CarImage, StatusBadge } from "../../components/ui";
import { STATUS, formatDate, useTitle } from "../../format";
import { api, useAdminCars, useSummaries, type CarFilters } from "../api";
import { useAction } from "../feedback";
import { ErrorState } from "../components/States";
import { AdminHeader, Button, Card, Empty, Field, buttonClass, inputClass } from "../components/ui";

type SortKey = "name" | "year" | "status" | "warehouse" | "events" | "last_date";

export function Cars() {
  useTitle("Carros");
  const [sp, setSp] = useSearchParams();
  const filters: CarFilters = {
    q: sp.get("q") ?? "",
    status: sp.get("status") ?? "",
    warehouse: sp.get("warehouse") ?? "",
    make: sp.get("make") ?? "",
    year: sp.get("year") ?? "",
  };
  const view = sp.get("view") === "table" ? "table" : "gallery";
  const onlyStale = sp.get("resumo") === "pendente";
  // lê a URL atual (e não a da última renderização): a busca com atraso não desfaz outro filtro
  const set = (patch: Record<string, string>) =>
    setSp(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(patch)) {
          if (v) next.set(k, v);
          else next.delete(k);
        }
        return next;
      },
      { replace: true },
    );
  const [q, setQ] = useState(filters.q ?? "");
  useEffect(() => setQ(filters.q ?? ""), [filters.q]); // voltar/avançar do navegador
  useEffect(() => {
    const t = setTimeout(() => q !== filters.q && set({ q }), 300);
    return () => clearTimeout(t);
  }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  const { data: meta } = useMeta();
  const { data: allCars, error, refetch, isFetching } = useAdminCars(filters);
  const { data: summaries } = useSummaries();
  const staleIds = useMemo(() => new Set(summaries?.stale_ids ?? []), [summaries]);
  const cars = onlyStale && allCars ? allCars.filter((c) => staleIds.has(c.id)) : allCars;

  return (
    <div>
      <AdminHeader title="Carros">
        {meta && <span className="text-sm text-stone-500">{meta.total_cars} no catálogo</span>}
        <Link to="/cars/new" className={`${buttonClass("primary")} ml-auto`}>
          + Novo carro
        </Link>
      </AdminHeader>

      {meta && (
        <div className="mb-4 flex flex-wrap gap-2">
          <button onClick={() => set({ status: "" })} className={`rounded-full px-3 py-1 text-xs font-medium ring-1 ring-inset ${filters.status ? "bg-white ring-stone-300" : "bg-ink text-white ring-ink"}`}>
            Todos ({meta.total_cars})
          </button>
          {meta.statuses
            .filter((s) => s.count)
            .map((s) => (
              <button
                key={s.status}
                onClick={() => set({ status: filters.status === s.status ? "" : s.status })}
                title="Clique de novo para tirar o filtro"
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ring-1 ring-inset ${STATUS[s.status].chip} ${
                  filters.status === s.status ? "ring-2 ring-ink" : ""
                }`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${STATUS[s.status].dot}`} />
                {STATUS[s.status].label} ({s.count})
              </button>
            ))}
        </div>
      )}

      <SummariesBanner onlyStale={onlyStale} onToggle={() => set({ resumo: onlyStale ? "" : "pendente" })} />

      <Card className="mb-4 flex flex-wrap items-end gap-4 p-4">
        <Field label="Buscar" className="w-64">
          <input className={inputClass} type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="marca, modelo, apelido, alias…" />
        </Field>
        <Field label="Marca">
          <select className={inputClass} value={filters.make} onChange={(e) => set({ make: e.target.value })}>
            <option value="">Todas</option>
            {meta?.makes.map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>
        </Field>
        <Field label="Ano">
          <select className={inputClass} value={filters.year} onChange={(e) => set({ year: e.target.value })}>
            <option value="">Todos</option>
            {meta?.years.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
            <option value="none">Sem ano</option>
          </select>
        </Field>
        <Field label="Local">
          <select className={inputClass} value={filters.warehouse} onChange={(e) => set({ warehouse: e.target.value })}>
            <option value="">Todos</option>
            <option value="none">Sem local conhecido</option>
            {meta?.warehouses.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name}
              </option>
            ))}
          </select>
        </Field>
        <div className="ml-auto flex rounded-full bg-stone-100 p-1 text-sm">
          {(["gallery", "table"] as const).map((v) => (
            <button key={v} onClick={() => set({ view: v === "gallery" ? "" : v })} className={`rounded-full px-3 py-1 font-medium ${view === v ? "bg-white shadow-sm" : "text-stone-500"}`}>
              {v === "gallery" ? "Galeria" : "Tabela"}
            </button>
          ))}
        </div>
      </Card>

      {error ? (
        <ErrorState error={error} retry={refetch} />
      ) : !cars ? (
        <CarGridSkeleton />
      ) : !cars.length ? (
        <Empty>Nenhum carro encontrado.</Empty>
      ) : view === "gallery" ? (
        <div className={`grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 ${isFetching ? "opacity-70" : ""}`}>
          {cars.map((c) => (
            <CarCard key={c.id} car={c} />
          ))}
        </div>
      ) : (
        <CarsTable cars={cars} staleIds={staleIds} />
      )}
    </div>
  );
}

/** Resumos que faltam ou estão desatualizados, com o botão que põe a geração em lote na fila (pista de IA). */
function SummariesBanner({ onlyStale, onToggle }: { onlyStale: boolean; onToggle: () => void }) {
  const { data } = useSummaries();
  const generate = useAction(() => api.post("/summaries/generate"), { invalidate: [["admin", "summaries"]] });
  if (!data || (!data.pending && !data.edited_stale && !data.job)) return null;
  const job = data.job;
  return (
    <Card className="mb-4 flex flex-wrap items-center gap-3 border-l-4 border-violet-400 p-3 text-sm">
      <span className="text-violet-700">✦</span>
      {job ? (
        <span className="text-stone-700">
          {job.status === "running" ? `Gerando resumos: ${job.message ?? "começando…"}` : "Geração dos resumos na fila (pista de IA)."}
        </span>
      ) : (
        <span className="text-stone-700">
          {data.pending > 0 && (
            <>
              <strong>{data.pending}</strong> {data.pending === 1 ? "resumo falta ou está desatualizado" : "resumos faltam ou estão desatualizados"}
              {data.missing > 0 && ` (${data.missing} sem resumo)`} · estimativa US$ {data.estimated_cost_usd.toFixed(2)}
            </>
          )}
          {data.edited_stale > 0 && (
            <span className="text-stone-500">
              {data.pending > 0 ? " · " : ""}
              {data.edited_stale} editado(s) à mão desatualizado(s), que ficam como estão
            </span>
          )}
        </span>
      )}
      <span className="ml-auto flex gap-2">
        <Button size="sm" variant="ghost" onClick={onToggle}>
          {onlyStale ? "Mostrar todos" : "Ver quais"}
        </Button>
        {!job && data.pending > 0 && (
          <Button size="sm" variant="primary" busy={generate.pending} onClick={() => generate.run()}>
            Atualizar resumos
          </Button>
        )}
      </span>
    </Card>
  );
}

function CarsTable({ cars, staleIds }: { cars: Car[]; staleIds: Set<number> }) {
  const navigate = useNavigate();
  const [sort, setSort] = useState<{ key: SortKey; asc: boolean }>({ key: "name", asc: true });
  const statusOrder = Object.keys(STATUS) as CarStatus[];
  const sorted = useMemo(() => {
    const val = (c: Car): string | number => {
      switch (sort.key) {
        case "year":
          return c.year ?? 0;
        case "events":
          return c.events;
        case "status":
          return statusOrder.indexOf(c.status);
        case "warehouse":
          return c.warehouse?.name ?? "";
        case "last_date":
          return c.last_date ?? "";
        default:
          return c.name;
      }
    };
    return [...cars].sort((a, b) => {
      const va = val(a);
      const vb = val(b);
      const cmp = typeof va === "number" && typeof vb === "number" ? va - vb : String(va).localeCompare(String(vb), "pt-BR");
      return sort.asc ? cmp : -cmp;
    });
  }, [cars, sort]); // eslint-disable-line react-hooks/exhaustive-deps

  const th = (key: SortKey, label: string) => (
    <th className="cursor-pointer select-none p-3 hover:text-ink" onClick={() => setSort((s) => ({ key, asc: s.key === key ? !s.asc : true }))}>
      {label} {sort.key === key ? (sort.asc ? "▲" : "▼") : ""}
    </th>
  );
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-stone-50 text-left text-xs uppercase text-stone-500">
          <tr>
            <th className="w-24 p-3" />
            {th("name", "Carro")}
            {th("year", "Ano")}
            {th("status", "Status")}
            {th("warehouse", "Local")}
            {th("events", "Eventos")}
            {th("last_date", "Última atualização")}
            <th className="p-3">Resumo</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-stone-100">
          {sorted.map((c) => (
            <tr key={c.id} className="cursor-pointer hover:bg-brass-400/5" onClick={() => navigate(`/cars/${c.id}`)}>
              <td className="p-2">
                <CarImage src={c.image} alt="" className="aspect-video w-20 rounded-md" />
              </td>
              <td className="p-3 font-medium">
                {c.model || c.nickname ? c.name : `Carro #${c.id}`}
                {c.nickname && <span className="ml-1 text-xs italic text-stone-500">“{c.nickname}”</span>}
              </td>
              <td className="p-3">{c.year ?? "—"}</td>
              <td className="p-3">
                <StatusBadge status={c.status} />
              </td>
              <td className="p-3">{c.warehouse?.name ?? "—"}</td>
              <td className="p-3">{c.events}</td>
              <td className="whitespace-nowrap p-3">{formatDate(c.last_date)}</td>
              <td className="p-3">{staleIds.has(c.id) ? <span className="text-xs text-amber-700">desatualizado</span> : <span className="text-xs text-stone-400">em dia</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
