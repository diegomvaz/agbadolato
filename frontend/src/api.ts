// Cliente da API JSON (/api). Os tipos espelham app/schemas.py.
import { useQuery } from "@tanstack/react-query";

export type CarStatus =
  | "original"
  | "restored"
  | "in_restoration"
  | "restoration_queue"
  | "awaiting_documents"
  | "stopped"
  | "for_sale"
  | "sold"
  | "unknown";

export type EventType =
  | "maintenance"
  | "restoration"
  | "problem"
  | "part_replacement"
  | "warehouse_move"
  | "documentation"
  | "acquisition"
  | "sale"
  | "note";

export interface Ref {
  id: number;
  name: string;
}

export interface Meta {
  total_cars: number;
  total_events: number;
  total_videos: number;
  statuses: { status: CarStatus; label: string; count: number }[];
  event_types: { value: EventType; label: string }[];
  makes: string[];
  years: number[];
  warehouses: Ref[];
  channel_url: string;
}

export interface CarCard {
  id: number;
  name: string;
  make: string | null;
  model: string | null;
  version: string | null;
  year: number | null;
  color: string | null;
  nickname: string | null;
  status: CarStatus;
  warehouse: Ref | null;
  events: number;
  last_date: string | null;
  image: string | null;
}

export interface VideoRef {
  youtube_id: string;
  title: string;
  url: string;
  thumbnail: string | null;
  published_at: string | null;
  duration_s: number | null;
}

export interface TimelineEvent {
  id: number;
  date: string;
  type: EventType;
  description: string;
  quote: string;
  timestamp_s: number;
  link: string;
  new_status: CarStatus | null;
  warehouse: Ref | null;
  people: Ref[];
  video: VideoRef;
  car: Ref | null;
  car_image: string | null;
}

/** Resumo do carro (crônica curta), com parágrafos separados por uma linha em branco. */
export interface CarSummary {
  text: string;
  ai: boolean; // gerado pelo Claude (false = escrito ou editado à mão)
  events: number;
  last_date: string | null;
}

export interface CarDetail extends CarCard {
  plate: string | null;
  chassis: string | null;
  notes: string | null;
  state_as_of: string | null;
  has_photo: boolean;
  aliases: string[];
  summary: CarSummary | null;
  timeline: TimelineEvent[];
  videos: { video: VideoRef; events: number }[];
}

export interface WarehouseSummary {
  id: number | null;
  name: string;
  notes: string | null;
  cars: CarCard[];
}

export interface WarehouseDetail extends WarehouseSummary {
  arrivals: TimelineEvent[];
}

export interface PersonSummary {
  id: number;
  name: string;
  role: string | null;
  events: number;
}

export interface PersonDetail extends PersonSummary {
  notes: string | null;
  timeline: TimelineEvent[];
}

export class NotFoundError extends Error {}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`/api${path}`);
  if (res.status === 404) throw new NotFoundError(path);
  if (!res.ok) throw new Error(`Erro ${res.status} ao carregar ${path}`);
  return res.json() as Promise<T>;
}

export interface CarFilters {
  q?: string;
  status?: string;
  make?: string;
  warehouse?: string;
  year?: string; // "none" = sem ano
}

function query(params: object): string {
  const entries = Object.entries(params).filter(([, v]) => v);
  return entries.length ? `?${new URLSearchParams(entries as [string, string][])}` : "";
}

export const useMeta = () => useQuery({ queryKey: ["meta"], queryFn: () => get<Meta>("/meta"), staleTime: 5 * 60_000 });

export const useCars = (filters: CarFilters = {}) =>
  useQuery({ queryKey: ["cars", filters], queryFn: () => get<CarCard[]>(`/cars${query(filters)}`), placeholderData: (prev) => prev });

export const useCar = (id: number) => useQuery({ queryKey: ["car", id], queryFn: () => get<CarDetail>(`/cars/${id}`) });

export const useUpdates = (limit = 12) =>
  useQuery({ queryKey: ["updates", limit], queryFn: () => get<TimelineEvent[]>(`/updates?limit=${limit}`) });

export const useWarehouses = () => useQuery({ queryKey: ["warehouses"], queryFn: () => get<WarehouseSummary[]>("/warehouses") });

export const useWarehouse = (id: number) =>
  useQuery({ queryKey: ["warehouse", id], queryFn: () => get<WarehouseDetail>(`/warehouses/${id}`) });

export const usePeople = () => useQuery({ queryKey: ["people"], queryFn: () => get<PersonSummary[]>("/people") });

export const usePerson = (id: number) => useQuery({ queryKey: ["person", id], queryFn: () => get<PersonDetail>(`/people/${id}`) });
