// Agregações da linha do tempo de um carro (ficha): meses, tipos, jornada, pessoas e vídeos.
// Tudo calculado no navegador a partir de CarDetail.timeline (que vem do mais novo para o mais antigo).
import type { CarStatus, EventType, Ref, TimelineEvent, VideoRef } from "./api";
import { EVENT, STATUS } from "./format";

const MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
const MONTHS_SHORT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

/** Agrupa preservando a ordem (no lugar do Map.groupBy, que falha em Safari < 17.4). */
function groupBy<T, K>(items: T[], key: (item: T) => K): Map<K, T[]> {
  const map = new Map<K, T[]>();
  for (const item of items) {
    const k = key(item);
    const list = map.get(k);
    if (list) list.push(item);
    else map.set(k, [item]);
  }
  return map;
}

/** "2026-10-29" -> "2026-10" */
export const monthKey = (iso: string) => iso.slice(0, 7);

/** "2026-10" -> "outubro de 2026" */
export function monthLong(key: string): string {
  const [y, m] = key.split("-").map(Number);
  return `${MONTHS[m - 1]} de ${y}`;
}

/** "2026-10" -> "out" (e o ano à parte, para o eixo do gráfico) */
export function monthShort(key: string): string {
  return MONTHS_SHORT[Number(key.slice(5, 7)) - 1];
}

export type TypeCount = { type: EventType; label: string; icon: string; count: number };

export function typeCounts(events: TimelineEvent[]): TypeCount[] {
  const counts = new Map<EventType, number>();
  for (const e of events) counts.set(e.type, (counts.get(e.type) ?? 0) + 1);
  return [...counts]
    .map(([type, count]) => ({ type, count, ...EVENT[type] }))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label, "pt-BR"));
}

/** Um período do gráfico de atividade: um mês ou, em históricos longos, um ano. */
export interface Bucket {
  key: string; // "2026-10" ou "2024"
  label: string; // "out" ou "2024"
  year: string;
  long: string; // "outubro de 2026" ou "2024"
  months: string[]; // meses que ele cobre (para abrir na aba "Linha do tempo")
  events: TimelineEvent[];
  types: TypeCount[];
}

const MAX_MONTH_BARS = 36;

/** Períodos contínuos (inclusive os sem atualização) do primeiro ao último evento, em ordem cronológica. */
export function activityBuckets(events: TimelineEvent[]): Bucket[] {
  if (!events.length) return [];
  const keys = events.map((e) => monthKey(e.date)).sort();
  const [y0, m0] = keys[0].split("-").map(Number);
  const [y1, m1] = keys[keys.length - 1].split("-").map(Number);
  const span = (y1 - y0) * 12 + (m1 - m0) + 1;
  const byMonth = groupBy(events, (e) => monthKey(e.date));

  if (span <= MAX_MONTH_BARS) {
    return Array.from({ length: span }, (_, i) => {
      const y = y0 + Math.floor((m0 - 1 + i) / 12);
      const m = ((m0 - 1 + i) % 12) + 1;
      const key = `${y}-${String(m).padStart(2, "0")}`;
      const evs = byMonth.get(key) ?? [];
      return { key, label: monthShort(key), year: String(y), long: monthLong(key), months: [key], events: evs, types: typeCounts(evs) };
    });
  }
  // histórico longo: uma barra por ano
  return Array.from({ length: y1 - y0 + 1 }, (_, i) => {
    const year = String(y0 + i);
    const months = [...byMonth.keys()].filter((k) => k.startsWith(year)).sort();
    const evs = months.flatMap((k) => byMonth.get(k) ?? []);
    return { key: year, label: year, year, long: year, months, events: evs, types: typeCounts(evs) };
  });
}

/** Meses com atualização, do mais novo para o mais antigo, com os eventos de cada um. */
export function monthGroups(events: TimelineEvent[]): { key: string; long: string; events: TimelineEvent[] }[] {
  const groups = groupBy(events, (e) => monthKey(e.date));
  return [...groups.keys()]
    .sort()
    .reverse()
    .map((key) => ({ key, long: monthLong(key), events: groups.get(key)! }));
}

export interface JourneyStep {
  label: string;
  date: string; // primeira vez que apareceu nesta sequência
  status?: CarStatus;
  place?: Ref;
}

/** Sequência de status e de locais ao longo do tempo (repetições seguidas viram um passo só). */
export function journey(events: TimelineEvent[]): { statuses: JourneyStep[]; places: JourneyStep[] } {
  const asc = [...events].sort((a, b) => a.date.localeCompare(b.date) || a.timestamp_s - b.timestamp_s);
  const statuses: JourneyStep[] = [];
  const places: JourneyStep[] = [];
  for (const e of asc) {
    if (e.new_status && e.new_status !== "unknown" && statuses.at(-1)?.status !== e.new_status) {
      statuses.push({ label: STATUS[e.new_status].label, date: e.date, status: e.new_status });
    }
    if (e.warehouse && places.at(-1)?.place?.id !== e.warehouse.id) {
      places.push({ label: e.warehouse.name, date: e.date, place: e.warehouse });
    }
  }
  return { statuses, places };
}

export function peopleCounts(events: TimelineEvent[]): (Ref & { count: number })[] {
  const counts = new Map<number, Ref & { count: number }>();
  for (const e of events) for (const p of e.people) counts.set(p.id, { ...p, count: (counts.get(p.id)?.count ?? 0) + 1 });
  return [...counts.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, "pt-BR"));
}

/** Vídeos em que o carro aparece (do mais novo ao mais antigo), com as citações em ordem no vídeo. */
export function videoGroups(events: TimelineEvent[]): { video: VideoRef; events: TimelineEvent[] }[] {
  const groups = groupBy(events, (e) => e.video.youtube_id);
  return [...groups.values()]
    .map((evs) => ({ video: evs[0].video, events: [...evs].sort((a, b) => a.timestamp_s - b.timestamp_s) }))
    .sort((a, b) => (b.video.published_at ?? "").localeCompare(a.video.published_at ?? ""));
}
