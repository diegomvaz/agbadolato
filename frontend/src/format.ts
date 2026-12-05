import { useEffect } from "react";
import type { CarStatus, EventType } from "./api";

// cores de cada status (os rótulos vêm de /api/meta, mas ficam aqui também para não piscar ao carregar)
export const STATUS: Record<CarStatus, { label: string; dot: string; chip: string }> = {
  original: { label: "Original", dot: "bg-sky-500", chip: "bg-sky-50 text-sky-800 ring-sky-200" },
  restored: { label: "Restaurado", dot: "bg-emerald-500", chip: "bg-emerald-50 text-emerald-800 ring-emerald-200" },
  in_restoration: { label: "Em restauração", dot: "bg-amber-500", chip: "bg-amber-50 text-amber-800 ring-amber-200" },
  restoration_queue: { label: "Fila de restauração", dot: "bg-orange-500", chip: "bg-orange-50 text-orange-800 ring-orange-200" },
  awaiting_documents: { label: "Aguardando documentação", dot: "bg-violet-500", chip: "bg-violet-50 text-violet-800 ring-violet-200" },
  stopped: { label: "Parado", dot: "bg-stone-500", chip: "bg-stone-100 text-stone-700 ring-stone-300" },
  for_sale: { label: "À venda", dot: "bg-lime-500", chip: "bg-lime-50 text-lime-800 ring-lime-200" },
  sold: { label: "Vendido", dot: "bg-stone-400", chip: "bg-stone-100 text-stone-500 ring-stone-200" },
  unknown: { label: "Sem status", dot: "bg-stone-300", chip: "bg-white text-stone-500 ring-stone-200" },
};

export const EVENT: Record<EventType, { label: string; icon: string }> = {
  maintenance: { label: "Manutenção", icon: "🔧" },
  restoration: { label: "Restauração", icon: "🎨" },
  problem: { label: "Problema", icon: "⚠️" },
  part_replacement: { label: "Troca de peça", icon: "⚙️" },
  warehouse_move: { label: "Mudança de local", icon: "🚚" },
  documentation: { label: "Documentação", icon: "📄" },
  acquisition: { label: "Chegada", icon: "🔑" },
  sale: { label: "Saída", icon: "👋" },
  note: { label: "Observação", icon: "💬" },
};

const dateFmt = new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });

/** "2026-10-29" -> "29 de out. de 2026" */
export function formatDate(iso: string | null | undefined): string {
  return iso ? dateFmt.format(new Date(`${iso}T00:00:00Z`)) : "";
}

const monthFmt = new Intl.DateTimeFormat("pt-BR", { month: "long", year: "numeric", timeZone: "UTC" });

/** "2026-11-20" -> "novembro de 2026" */
export function formatMonth(iso: string | null | undefined): string {
  return iso ? monthFmt.format(new Date(`${iso}T00:00:00Z`)) : "";
}

/** 377 -> "6:17" */
export function formatTime(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = String(seconds % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}

export function plural(n: number, one: string, many: string): string {
  return `${n.toLocaleString("pt-BR")} ${n === 1 ? one : many}`;
}

export function useTitle(title: string | undefined) {
  useEffect(() => {
    document.title = title ? `${title} · Coleção AG Badolato` : "Coleção AG Badolato";
  }, [title]);
}

/** "julho de 2026" -> "Julho de 2026" (só a primeira letra; o CSS `capitalize` faria "Julho De 2026") */
export function capitalize(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}
