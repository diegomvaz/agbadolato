// Cliente da API do admin (/api/admin). Os tipos espelham app/admin_schemas.py.
// As leituras do catálogo que o site público já tem (/api/meta, /api/warehouses…) vêm de ../api.
import { useQuery } from "@tanstack/react-query";
import { NotFoundError, type CarCard, type CarDetail, type CarStatus, type EventType } from "../api";

export type VideoStatus =
  | "discovered"
  | "selected"
  | "downloading"
  | "downloaded"
  | "transcribing"
  | "transcribed"
  | "analyzing"
  | "analyzed"
  | "reviewed"
  | "error";
export type JobType = "sync" | "download" | "transcribe" | "analyze" | "summarize";
export type JobStatus = "queued" | "running" | "done" | "failed" | "canceled";
export type SuggestionKind = "new_car" | "car_update" | "alias" | "event" | "new_warehouse" | "new_person";
export type SuggestionState = "pending" | "approved" | "rejected" | "superseded";

export interface Message {
  message: string;
}

export interface VideoBrief {
  youtube_id: string;
  title: string;
}

export interface Job {
  id: number;
  type: JobType;
  status: JobStatus;
  force: boolean;
  progress: number;
  message: string | null;
  error: string | null;
  cancel_requested: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  video: VideoBrief | null;
}

export interface VideoRow {
  youtube_id: string;
  title: string;
  url: string;
  thumbnail_url: string | null;
  published_at: string | null;
  published_at_exact: boolean;
  duration_s: number | null;
  source_tab: string;
  members_only: boolean;
  status: VideoStatus;
  error: string | null;
  job: Job | null;
}

export interface VideoList {
  videos: VideoRow[];
  total: number;
  page: number;
  pages: number;
  has_active: boolean;
  members_ok: boolean;
  counts: Partial<Record<VideoStatus, number>>;
  total_videos: number;
  tabs: string[];
  last_sync: string | null;
}

export interface VideoDetail {
  video: VideoRow;
  transcript: { model: string; language: string; audio_duration_s: number | null; processing_s: number | null; created_at: string } | null;
  segments: { start: number; end: number; text: string }[];
  jobs: Job[];
  has_audio: boolean;
  members_ok: boolean;
}

export interface Estimate {
  n_selected: number;
  n_videos: number;
  minutes: number;
  estimate: number;
  based_on: number;
  model: string;
  effort: string;
}

export interface JobsList {
  running: Job[];
  queued: Job[];
  recent: Job[];
}

export interface Status {
  review_count: number;
  worker: { alive: boolean; running: Job[]; queued: number };
}

// ---------- revisão ----------

export interface Analysis {
  model: string;
  served_by_model: string | null;
  prompt_version: string;
  effort: string;
  cost_usd: number;
  created_at: string;
}

export interface ReviewQueue {
  videos: { video: VideoRow; cars: number; new: number; low: number; events: number; cost_usd: number | null }[];
  total_cost: number;
  n_analyses: number;
}

export interface EventPayload {
  type: EventType;
  description: string;
  new_status: CarStatus | null;
  new_warehouse: string | null;
  people: string[];
}

export type CarFieldKey = "make" | "model" | "version" | "year" | "color" | "nickname" | "plate";
export type Identification = Partial<Record<CarFieldKey, string | number | null>>;

export interface Suggestion {
  id: number;
  kind: SuggestionKind;
  state: SuggestionState;
  payload: Record<string, unknown>;
  timestamp_s: number | null;
  quote: string | null;
  confidence: number | null;
  link_confidence: number | null;
  link_reason: string | null;
  review_note: string | null;
}

export interface ReviewGroup {
  key: string;
  title: string;
  rejected: boolean;
  low_confidence: boolean;
  review_note: string | null;
  car: { id: number; name: string; status: CarStatus; fields: Identification; aliases: string[] } | null;
  pending: { id: number; name: string; video: VideoBrief | null; video_date: string | null } | null;
  new_car: Suggestion | null;
  update: Suggestion | null;
  aliases: Suggestion[];
  events: Suggestion[];
}

export interface ReviewOptions {
  field_labels: Record<CarFieldKey, string>;
  event_types: EventType[];
  car_statuses: CarStatus[];
  warehouses: string[];
  low_confidence: number;
}

/** Carro citado num texto da análise ("car:62" ou "pending:15"). */
export interface Mention {
  kind: "car" | "pending";
  id: number;
  name: string;
  status: CarStatus | null;
  warehouse: string | null;
  image: string | null;
  video_title: string | null;
  video_date: string | null;
}

export interface ReviewVideo {
  video: VideoRow;
  analysis: Analysis | null;
  summary: string;
  can_approve: boolean;
  groups: ReviewGroup[];
  warehouses: Suggestion[];
  people: Suggestion[];
  options: ReviewOptions;
  mentions: Record<string, Mention>;
}

export interface LinkOptions {
  cars: { id: number; name: string }[];
  pendings: { id: number; name: string; video_title: string | null; video_date: string | null }[];
}

export type SuggestionEdit = Partial<
  Identification & {
    type: EventType;
    description: string | null;
    new_status: CarStatus | null;
    new_warehouse: string | null;
    name: string | null;
    role: string | null;
    people: string[];
  }
>;

// ---------- catálogo ----------

export interface AdminCar {
  car: CarDetail;
  image: string | null;
  cover_photo: string | null;
  alias_items: { id: number; alias: string }[];
  summary: AdminSummary;
}

export interface AdminSummary {
  text: string | null; // null = ainda não gerado
  edited: boolean; // escrito ou editado à mão (não entra na geração em lote)
  stale: boolean; // falta ou está desatualizado
  events: number; // atualizações cobertas pelo texto
  current_events: number;
  model: string | null;
  cost_usd: number;
  generated_at: string | null;
  updated_at: string | null;
}

export interface SummariesStatus {
  pending: number; // faltam ou estão desatualizados e entram na geração em lote
  missing: number;
  edited_stale: number; // editados à mão desatualizados (ficam como estão)
  stale_ids: number[];
  estimated_cost_usd: number;
  job: Job | null;
}

export type CarFields = Partial<Record<CarFieldKey | "chassis" | "notes", string | number | null>>;

export interface FrameGroup {
  event_id: number;
  date: string;
  type: EventType;
  description: string;
  video: VideoBrief;
  available: boolean;
  frames: string[];
  times: number[];
}

export interface BackupList {
  database: string;
  is_postgres: boolean;
  folder: string;
  backups: { name: string; size_mb: number; modified: string }[];
}

// ---------- chamadas ----------

/** Erro da API com a mensagem para o usuário (o `detail` do FastAPI). */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/admin${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = (await res.json()).detail;
    } catch {
      detail = undefined;
    }
    if (res.status === 404 && method === "GET") throw new NotFoundError(path);
    const message = typeof detail === "string" ? detail : `Erro ${res.status} em ${path}`;
    throw new ApiError(message, res.status);
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T = Message>(path: string, body: unknown = {}) => request<T>("POST", path, body),
  del: <T = Message>(path: string) => request<T>("DELETE", path),
};

export function qs(params: Record<string, string | number | string[] | undefined | null>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (Array.isArray(v)) v.forEach((x) => sp.append(k, x));
    else if (v !== undefined && v !== null && v !== "") sp.append(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

// ---------- hooks de leitura ----------

export const useStatus = () =>
  useQuery({ queryKey: ["admin", "status"], queryFn: () => api.get<Status>("/status"), refetchInterval: 3000, staleTime: 0 });

export interface VideoFilters {
  status: VideoStatus[];
  q: string;
  date_from: string;
  date_to: string;
  tab: string;
  members: "" | "hide" | "only";
}

export const useVideos = (f: VideoFilters, page: number) =>
  useQuery({
    queryKey: ["admin", "videos", f, page],
    queryFn: () => api.get<VideoList>(`/videos${qs({ ...f, page })}`),
    placeholderData: (prev) => prev,
    refetchInterval: (q) => (q.state.data?.has_active ? 5000 : false),
    staleTime: 0,
  });

/** Página do vídeo; enquanto houver job ativo, recarrega a cada 3 s (progresso e, no fim, a transcrição). */
export const useVideo = (yid: string) =>
  useQuery({
    queryKey: ["admin", "video", yid],
    queryFn: () => api.get<VideoDetail>(`/videos/${yid}`),
    staleTime: 0,
    refetchInterval: (q) => (q.state.data?.video.job ? 3000 : false),
  });

export const useJobs = () =>
  useQuery({ queryKey: ["admin", "jobs"], queryFn: () => api.get<JobsList>("/jobs"), refetchInterval: 2000, staleTime: 0 });

export const useReviewQueue = () =>
  useQuery({ queryKey: ["admin", "review-queue"], queryFn: () => api.get<ReviewQueue>("/review"), staleTime: 0 });

export const useReview = (yid: string) =>
  useQuery({ queryKey: ["admin", "review", yid], queryFn: () => api.get<ReviewVideo>(`/review/${yid}`), staleTime: 0 });

export const useLinkOptions = (yid: string, q: string, enabled: boolean) =>
  useQuery({
    queryKey: ["admin", "link-options", yid, q],
    queryFn: () => api.get<LinkOptions>(`/review/${yid}/link-options${qs({ q })}`),
    enabled,
    placeholderData: (prev) => prev,
  });

export interface CarFilters {
  q?: string;
  status?: string;
  warehouse?: string;
  make?: string;
  year?: string; // "none" = sem ano
}

export const useAdminCars = (f: CarFilters) =>
  useQuery({
    queryKey: ["admin", "cars", f],
    queryFn: () => api.get<CarCard[]>(`/cars${qs({ ...f })}`),
    placeholderData: (prev) => prev,
    staleTime: 0,
  });

export const useAdminCar = (id: number) =>
  useQuery({ queryKey: ["admin", "car", id], queryFn: () => api.get<AdminCar>(`/cars/${id}`), staleTime: 0 });

/** Resumos pendentes; enquanto a geração em lote estiver na fila ou rodando, recarrega a cada 3 s. */
export const useSummaries = () =>
  useQuery({
    queryKey: ["admin", "summaries"],
    queryFn: () => api.get<SummariesStatus>("/summaries"),
    staleTime: 0,
    refetchInterval: (q) => (q.state.data?.job ? 3000 : false),
  });

export const useFrames = (id: number, enabled: boolean) =>
  useQuery({ queryKey: ["admin", "frames", id], queryFn: () => api.get<FrameGroup[]>(`/cars/${id}/frames`), enabled });

export const useBackups = () =>
  useQuery({ queryKey: ["admin", "backups"], queryFn: () => api.get<BackupList>("/backup"), staleTime: 0 });
