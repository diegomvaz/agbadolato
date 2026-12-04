import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useTitle } from "../../format";
import { api, useVideos, type Estimate, type VideoFilters, type VideoRow, type VideoStatus } from "../api";
import { ErrorState } from "../components/States";
import { AdminHeader, Button, Card, Chip, Field, PageSkeleton, VideoStatusChip, buttonClass, inputClass } from "../components/ui";
import { useAction } from "../feedback";
import { JOB_TYPE, TAB_LABELS, VIDEO_STATUS, VIDEO_STATUS_ORDER, dateBR, dateTimeBR, duration, plain, usd } from "../labels";

// vídeos exclusivos para membros não são analisados: por padrão ficam fora da lista ("all" mostra todos)
const DEFAULT_MEMBERS = "hide";

function readFilters(sp: URLSearchParams): VideoFilters {
  const members = sp.get("members") ?? DEFAULT_MEMBERS;
  return {
    status: sp.getAll("status") as VideoStatus[],
    q: sp.get("q") ?? "",
    date_from: sp.get("date_from") ?? "",
    date_to: sp.get("date_to") ?? "",
    tab: sp.get("tab") ?? "",
    members: (members === "all" ? "" : members) as VideoFilters["members"],
  };
}

/** Filtros guardados na URL (voltar do vídeo mantém a lista como estava). */
function useFilters() {
  const [sp, setSp] = useSearchParams();
  const filters = readFilters(sp);
  const page = Number(sp.get("page") ?? 1) || 1;
  // lê a URL atual (e não a da última renderização): a busca com atraso não desfaz outro filtro
  const set = (patch: Partial<VideoFilters> & { page?: number }) =>
    setSp(
      (prev) => {
        const next = { ...readFilters(prev), page: 1, ...patch };
        const out = new URLSearchParams();
        for (const [k, v] of Object.entries(next)) {
          if (k === "members") {
            if (v !== DEFAULT_MEMBERS) out.set(k, v ? String(v) : "all");
          } else if (Array.isArray(v)) v.forEach((x) => out.append(k, x));
          else if (v && !(k === "page" && v === 1)) out.set(k, String(v));
        }
        return out;
      },
      { replace: true },
    );
  return { filters, page, set };
}

export function Videos() {
  useTitle("Vídeos");
  const { filters, page, set } = useFilters();
  const [q, setQ] = useState(filters.q);
  useEffect(() => setQ(filters.q), [filters.q]); // voltar/avançar do navegador
  useEffect(() => {
    const t = setTimeout(() => q !== filters.q && set({ q }), 400);
    return () => clearTimeout(t);
  }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  const { data, error, refetch } = useVideos(filters, page);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [estimate, setEstimate] = useState<Estimate | null>(null);

  const clearSelection = () => {
    setSelected(new Set());
    setEstimate(null);
  };
  const invalidate = [["admin"]];
  const sync = useAction(() => api.post("/sync"), { invalidate });
  const process = useAction((ids: string[]) => api.post("/videos/process", { ids }), { invalidate, onSuccess: clearSelection });
  const analyze = useAction((ids: string[]) => api.post("/videos/analyze", { ids }), { invalidate, onSuccess: clearSelection });
  const processOne = useAction((yid: string) => api.post(`/videos/${yid}/download`), { invalidate });
  const estimateAction = useAction((ids: string[]) => api.post<Estimate>("/videos/analyze/estimate", { ids }), {
    onSuccess: setEstimate,
  });

  const selectable = useMemo(() => (data?.videos ?? []).filter((v) => !(v.members_only && !data?.members_ok)), [data]);
  const allPageSelected = selectable.length > 0 && selectable.every((v) => selected.has(v.youtube_id));
  const toggle = (yid: string) =>
    setSelected((s) => {
      const n = new Set(s);
      if (n.has(yid)) n.delete(yid);
      else n.add(yid);
      return n;
    });
  const togglePage = () =>
    setSelected((s) => {
      const n = new Set(s);
      selectable.forEach((v) => (allPageSelected ? n.delete(v.youtube_id) : n.add(v.youtube_id)));
      return n;
    });

  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  const ids = [...selected];

  return (
    <div>
      <AdminHeader title="Vídeos">
        <span className="text-sm text-stone-500">
          {data.last_sync ? `Última sincronização: ${dateTimeBR(data.last_sync)}` : "Canal ainda não sincronizado"}
        </span>
        <Button variant="primary" className="ml-auto" busy={sync.pending} onClick={() => sync.run()}>
          ↻ Sincronizar canal
        </Button>
      </AdminHeader>

      {/* atalhos por status */}
      <div className="mb-4 flex flex-wrap gap-2">
        <button onClick={() => set({ status: [] })} className={`rounded-full px-3 py-1 text-xs font-medium ring-1 ring-inset ${filters.status.length ? "bg-white ring-stone-300" : "bg-ink text-white ring-ink"}`}>
          Todos ({data.total_videos.toLocaleString("pt-BR")})
        </button>
        {VIDEO_STATUS_ORDER.filter((s) => data.counts[s]).map((s) => (
          <button
            key={s}
            onClick={() => set({ status: filters.status.length === 1 && filters.status[0] === s ? [] : [s] })}
            title="Clique de novo para tirar o filtro"
            className={`rounded-full px-3 py-1 text-xs font-medium ${VIDEO_STATUS[s].chip} ${
              filters.status.length === 1 && filters.status[0] === s ? "ring-2 ring-ink" : "hover:ring-2"
            }`}
          >
            {VIDEO_STATUS[s].label} ({data.counts[s]?.toLocaleString("pt-BR")})
          </button>
        ))}
      </div>

      {/* filtros */}
      <Card className="mb-4 flex flex-wrap items-end gap-4 p-4">
        <Field label="Buscar no título" className="w-64">
          <input className={inputClass} type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="ex.: Opala, Galaxie…" />
        </Field>
        <Field label="De">
          <input className={inputClass} type="date" value={filters.date_from} onChange={(e) => set({ date_from: e.target.value })} />
        </Field>
        <Field label="Até">
          <input className={inputClass} type="date" value={filters.date_to} onChange={(e) => set({ date_to: e.target.value })} />
        </Field>
        <Field label="Aba">
          <select className={inputClass} value={filters.tab} onChange={(e) => set({ tab: e.target.value })}>
            <option value="">Todas</option>
            {data.tabs.map((t) => (
              <option key={t} value={t}>
                {TAB_LABELS[t] ?? t}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Membros">
          <select className={inputClass} value={filters.members} onChange={(e) => set({ members: e.target.value as VideoFilters["members"] })}>
            <option value="">Todos</option>
            <option value="hide">Sem os de membros</option>
            <option value="only">Só de membros</option>
          </select>
        </Field>
        <fieldset className="flex flex-col gap-1 text-xs font-medium text-stone-500">
          <legend className="mb-1">Status</legend>
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            {VIDEO_STATUS_ORDER.map((s) => (
              <label key={s} className="inline-flex items-center gap-1 text-sm font-normal text-stone-800">
                <input
                  type="checkbox"
                  className="accent-brass-600"
                  checked={filters.status.includes(s)}
                  onChange={(e) => set({ status: e.target.checked ? [...filters.status, s] : filters.status.filter((x) => x !== s) })}
                />
                {VIDEO_STATUS[s].label}
              </label>
            ))}
          </div>
        </fieldset>
      </Card>

      {/* ações em massa */}
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <span className="text-sm text-stone-600">{selected.size} selecionado(s)</span>
        <Button variant="primary" disabled={!selected.size} busy={process.pending} title="Baixar, transcrever e analisar" onClick={() => process.run(ids)}>
          Processar selecionados
        </Button>
        <Button disabled={!selected.size} busy={estimateAction.pending} title="Só os já transcritos; mostra a estimativa de custo antes" onClick={() => estimateAction.run(ids)}>
          Analisar selecionados
        </Button>
        <Button disabled={!selected.size} onClick={clearSelection}>
          Limpar seleção
        </Button>
      </div>

      {estimate && (
        <EstimateCard
          estimate={estimate}
          busy={analyze.pending}
          onConfirm={() => analyze.run(ids)}
          onClose={() => setEstimate(null)}
        />
      )}

      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-stone-50 text-left text-xs uppercase text-stone-500">
            <tr>
              <th className="w-8 p-3">
                <input type="checkbox" className="accent-brass-600" checked={allPageSelected} onChange={togglePage} title="Selecionar todos da página" />
              </th>
              <th className="w-32 p-3" />
              <th className="p-3">Título</th>
              <th className="whitespace-nowrap p-3">Publicado</th>
              <th className="p-3">Duração</th>
              <th className="p-3">Status</th>
              <th className="p-3 text-right">Ações</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {data.videos.map((v) => (
              <VideoLine
                key={v.youtube_id}
                v={v}
                blocked={v.members_only && !data.members_ok}
                checked={selected.has(v.youtube_id)}
                onToggle={() => toggle(v.youtube_id)}
                onProcess={() => processOne.run(v.youtube_id)}
              />
            ))}
            {!data.videos.length && (
              <tr>
                <td colSpan={7} className="p-8 text-center text-stone-500">
                  Nenhum vídeo encontrado.{data.total_videos === 0 && " Use “Sincronizar canal” para listar os vídeos do YouTube."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </Card>

      <div className="mt-3 flex items-center justify-between text-sm text-stone-600">
        <span>
          {data.total.toLocaleString("pt-BR")} vídeo(s) · página {data.page} de {data.pages}
        </span>
        <div className="flex gap-2">
          {data.page > 1 && (
            <Button size="sm" onClick={() => set({ ...filters, page: data.page - 1 })}>
              ← Anterior
            </Button>
          )}
          {data.page < data.pages && (
            <Button size="sm" onClick={() => set({ ...filters, page: data.page + 1 })}>
              Próxima →
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

function VideoLine({ v, blocked, checked, onToggle, onProcess }: { v: VideoRow; blocked: boolean; checked: boolean; onToggle: () => void; onProcess: () => void }) {
  const job = v.job;
  return (
    <tr className="hover:bg-brass-400/5">
      <td className="p-3">
        <input type="checkbox" className="accent-brass-600" disabled={blocked} checked={checked} onChange={onToggle} title={blocked ? "Exclusivo para membros do canal" : undefined} />
      </td>
      <td className="p-3">
        <Link to={`/videos/${v.youtube_id}`}>
          {v.thumbnail_url && <img src={v.thumbnail_url} alt="" loading="lazy" className="aspect-video w-28 rounded-md object-cover" />}
        </Link>
      </td>
      <td className="p-3">
        <Link to={`/videos/${v.youtube_id}`} className="font-medium hover:text-brass-600">
          {v.title}
        </Link>
        {v.source_tab !== "videos" && <Chip className="ml-1 bg-stone-100 text-stone-600">{TAB_LABELS[v.source_tab] ?? v.source_tab}</Chip>}
        {v.members_only && (
          <Chip className="ml-1 bg-purple-100 text-purple-800" title="Exclusivo para membros do canal">
            Membros
          </Chip>
        )}
        {v.status === "error" && v.error && <div className="mt-1 line-clamp-2 text-xs text-red-700">{plain(v.error)}</div>}
      </td>
      <td className="whitespace-nowrap p-3" title={v.published_at_exact ? undefined : "Data aproximada (fica exata depois do download)"}>
        {v.published_at && !v.published_at_exact && "≈ "}
        {dateBR(v.published_at)}
      </td>
      <td className="p-3 font-mono text-xs">{duration(v.duration_s)}</td>
      <td className="p-3">
        <VideoStatusChip status={v.status} />
        {job && (
          <div className="mt-1 text-xs text-stone-500">
            {JOB_TYPE[job.type]} {job.status === "running" ? `${Math.round(job.progress * 100)}%` : "na fila"}
          </div>
        )}
      </td>
      <td className="whitespace-nowrap p-3 text-right">
        <div className="inline-flex gap-1.5">
          {(v.status === "discovered" || v.status === "error") && !job && !blocked && (
            <Button size="sm" onClick={onProcess}>
              Processar
            </Button>
          )}
          {v.status === "analyzed" && (
            <Link to={`/review/${v.youtube_id}`} className={buttonClass("primary", "sm")}>
              Revisar
            </Link>
          )}
          <Link to={`/videos/${v.youtube_id}`} className={buttonClass("secondary", "sm")}>
            Ver
          </Link>
        </div>
      </td>
    </tr>
  );
}

function EstimateCard({ estimate: e, busy, onConfirm, onClose }: { estimate: Estimate; busy: boolean; onConfirm: () => void; onClose: () => void }) {
  if (!e.n_videos) {
    return (
      <div className="mb-4 flex items-center justify-between gap-2 rounded-xl bg-violet-50 px-4 py-3 text-sm text-violet-900 ring-1 ring-violet-200">
        <span>
          Nenhum dos {e.n_selected} vídeo(s) selecionado(s) está transcrito e pendente de análise. Use “Processar selecionados” para baixar e
          transcrever antes.
        </span>
        <button className="opacity-60 hover:opacity-100" onClick={onClose} aria-label="Fechar">
          ✕
        </button>
      </div>
    );
  }
  return (
    <div className="mb-4 rounded-xl bg-violet-50 px-4 py-3 text-sm text-violet-900 ring-1 ring-violet-200">
      <p>
        Analisar <strong>{e.n_videos}</strong> vídeo(s) com o Claude ({e.model}, effort {e.effort})? São {Math.round(e.minutes)} min de vídeo, com
        custo estimado de <strong>{usd(e.estimate)}</strong>{" "}
        <span className="text-violet-700">
          ({e.based_on >= 3 ? `média de ${e.based_on} análises já feitas` : "estimativa inicial; fica mais precisa depois de algumas análises"}).
        </span>
      </p>
      {e.n_selected > e.n_videos && (
        <p className="mt-1 text-xs text-violet-700">
          {e.n_selected - e.n_videos} dos selecionados ficam de fora: ainda não foram transcritos ou já foram analisados.
        </p>
      )}
      <div className="mt-2 flex gap-2">
        <Button variant="primary" size="sm" busy={busy} onClick={onConfirm}>
          Confirmar análise
        </Button>
        <Button size="sm" onClick={onClose}>
          Cancelar
        </Button>
      </div>
    </div>
  );
}
