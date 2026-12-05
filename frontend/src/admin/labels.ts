// Rótulos e cores do admin (vídeos, jobs, abas). Os de carro e evento ficam em ../format.ts.
import type { JobStatus, JobType, VideoStatus } from "./api";
import { formatTime } from "../format";

const chip = (c: string) => `${c} ring-1 ring-inset`;

export const VIDEO_STATUS: Record<VideoStatus, { label: string; chip: string }> = {
  discovered: { label: "Descoberto", chip: chip("bg-stone-100 text-stone-700 ring-stone-300") },
  selected: { label: "Selecionado", chip: chip("bg-sky-50 text-sky-800 ring-sky-200") },
  downloading: { label: "Baixando", chip: chip("bg-amber-50 text-amber-800 ring-amber-200") },
  downloaded: { label: "Baixado", chip: chip("bg-indigo-50 text-indigo-800 ring-indigo-200") },
  transcribing: { label: "Transcrevendo", chip: chip("bg-amber-50 text-amber-800 ring-amber-200") },
  transcribed: { label: "Transcrito", chip: chip("bg-emerald-50 text-emerald-800 ring-emerald-200") },
  analyzing: { label: "Analisando", chip: chip("bg-amber-50 text-amber-800 ring-amber-200") },
  analyzed: { label: "Aguardando revisão", chip: chip("bg-violet-50 text-violet-800 ring-violet-200") },
  reviewed: { label: "Revisado", chip: chip("bg-teal-50 text-teal-800 ring-teal-200") },
  error: { label: "Erro", chip: chip("bg-red-50 text-red-800 ring-red-200") },
};

export const VIDEO_STATUS_ORDER = Object.keys(VIDEO_STATUS) as VideoStatus[];

export const JOB_TYPE: Record<JobType, string> = {
  sync: "Sincronização",
  download: "Download",
  transcribe: "Transcrição",
  analyze: "Análise",
  summarize: "Resumos dos carros",
};

export const JOB_STATUS: Record<JobStatus, { label: string; chip: string }> = {
  queued: { label: "Na fila", chip: chip("bg-sky-50 text-sky-800 ring-sky-200") },
  running: { label: "Executando", chip: chip("bg-amber-50 text-amber-800 ring-amber-200") },
  done: { label: "Concluído", chip: chip("bg-emerald-50 text-emerald-800 ring-emerald-200") },
  failed: { label: "Falhou", chip: chip("bg-red-50 text-red-800 ring-red-200") },
  canceled: { label: "Cancelado", chip: chip("bg-stone-100 text-stone-700 ring-stone-300") },
};

export const TAB_LABELS: Record<string, string> = { videos: "Vídeos", streams: "Lives", shorts: "Shorts" };

/** 377 -> "6:17"; null -> "—" */
export function duration(seconds: number | null | undefined): string {
  return seconds === null || seconds === undefined ? "—" : formatTime(Math.floor(seconds));
}

/** Data e hora locais do backend (ISO sem fuso). */
export function dateBR(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleDateString("pt-BR") : "—";
}

export function dateTimeBR(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return `${d.toLocaleDateString("pt-BR")} ${d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
}

/** Tempo entre `start` e `end` (ou agora). */
export function elapsed(start: string | null, end?: string | null): string {
  if (!start) return "—";
  const ms = (end ? new Date(end) : new Date()).getTime() - new Date(start).getTime();
  return duration(Math.max(0, ms / 1000));
}

export const usd = (v: number, digits = 2) => `US$ ${v.toFixed(digits)}`;

/** Tira os códigos de cor do terminal (o yt-dlp os põe nas mensagens de erro já gravadas no banco). */
export const plain = (text: string | null | undefined) => (text ?? "").replace(/\x1b\[[0-9;]*[A-Za-z]/g, "");
