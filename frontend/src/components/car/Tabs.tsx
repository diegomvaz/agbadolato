import { useEffect, useRef, useState } from "react";
import type { EventType, TimelineEvent } from "../../api";
import { monthGroups, typeCounts, videoGroups } from "../../carStats";
import { EVENT, capitalize, formatDate, formatTime, plural } from "../../format";
import { playFromEvent, usePlayer } from "../Player";
import { PlayButton, Timeline } from "../Timeline";
import { PlaceBadge, StatusBadge } from "../ui";

// ---------- Linha do tempo por mês ----------

/** Meses recolhíveis (mais novo primeiro), com seletor para pular para um mês. `open` controla quais estão abertos. */
export function MonthsTab({
  events,
  open,
  onToggle,
  onSetOpen,
  focus,
}: {
  events: TimelineEvent[];
  open: Set<string>;
  onToggle: (month: string) => void;
  onSetOpen: (months: string[]) => void;
  focus: string | null; // mês para rolar até ele (vindo do gráfico ou do seletor)
}) {
  const groups = monthGroups(events);
  const refs = useRef(new Map<string, HTMLElement>());

  useEffect(() => {
    if (focus) refs.current.get(focus)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [focus]);

  return (
    <div>
      <ExpandControls onExpand={() => onSetOpen(groups.map((g) => g.key))} onCollapse={() => onSetOpen([])}>
        <select
          className="rounded-full border border-stone-300 bg-white px-3 py-1.5 text-sm outline-none focus:border-brass-500"
          value=""
          onChange={(e) => e.target.value && onSetOpen([e.target.value])}
          aria-label="Ir para o mês"
        >
          <option value="">Ir para o mês…</option>
          {groups.map((g) => (
            <option key={g.key} value={g.key}>
              {g.long} ({g.events.length})
            </option>
          ))}
        </select>
      </ExpandControls>

      <div className="space-y-3">
        {groups.map((g) => {
          const isOpen = open.has(g.key);
          const types = typeCounts(g.events);
          return (
            <section
              key={g.key}
              ref={(el) => {
                if (el) refs.current.set(g.key, el);
              }}
              className="scroll-mt-24 rounded-2xl bg-white/60 ring-1 ring-stone-200"
            >
              <button
                type="button"
                onClick={() => onToggle(g.key)}
                aria-expanded={isOpen}
                className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl px-4 py-3 text-left hover:bg-white"
              >
                <span className={`text-stone-400 transition-transform ${isOpen ? "rotate-90" : ""}`}>▶</span>
                <span className="font-display text-lg font-semibold">{capitalize(g.long)}</span>
                <span className="text-sm text-stone-500">{plural(g.events.length, "atualização", "atualizações")}</span>
                <span className="ml-auto flex gap-1 text-sm" title={types.map((t) => `${t.label}: ${t.count}`).join(" · ")}>
                  {types.map((t) => (
                    <span key={t.type} className="rounded-full bg-white px-1.5 ring-1 ring-stone-200">
                      {t.icon}
                      {t.count > 1 && <span className="ml-0.5 text-xs tabular-nums text-stone-500">{t.count}</span>}
                    </span>
                  ))}
                </span>
              </button>
              {isOpen && (
                <div className="px-4 pb-5 pt-2">
                  <Timeline events={g.events} />
                </div>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}

// ---------- Por tipo ----------

/** Tipos recolhíveis (recolhidos por padrão); o tipo escolhido num chip ou no gráfico abre sozinho. */
export function TypesTab({ events, selected, onSelect }: { events: TimelineEvent[]; selected: EventType | null; onSelect: (t: EventType | null) => void }) {
  const types = typeCounts(events);
  const shown = selected ? types.filter((t) => t.type === selected) : types;
  const [open, setOpen] = useState<Set<EventType>>(() => new Set(selected ? [selected] : []));
  useEffect(() => {
    if (selected) setOpen((prev) => new Set(prev).add(selected));
  }, [selected]);
  const toggle = (t: EventType) =>
    setOpen((prev) => {
      const next = new Set(prev);
      next.has(t) ? next.delete(t) : next.add(t);
      return next;
    });
  return (
    <div>
      <div className="mb-4 flex flex-wrap gap-1.5">
        <Chip active={!selected} onClick={() => onSelect(null)}>
          Todos <span className="opacity-60">{events.length}</span>
        </Chip>
        {types.map((t) => (
          <Chip key={t.type} active={selected === t.type} onClick={() => onSelect(selected === t.type ? null : t.type)}>
            {t.icon} {t.label} <span className="opacity-60">{t.count}</span>
          </Chip>
        ))}
      </div>
      <ExpandControls onExpand={() => setOpen(new Set(shown.map((t) => t.type)))} onCollapse={() => setOpen(new Set())} />
      <div className="space-y-3">
        {shown.map((t) => {
          const isOpen = open.has(t.type);
          return (
            <section key={t.type} className="rounded-2xl bg-white/60 ring-1 ring-stone-200">
              <button
                type="button"
                onClick={() => toggle(t.type)}
                aria-expanded={isOpen}
                className="flex w-full items-center gap-3 rounded-2xl px-4 py-3 text-left hover:bg-white"
              >
                <span className={`text-stone-400 transition-transform ${isOpen ? "rotate-90" : ""}`}>▶</span>
                <span className="text-lg">{t.icon}</span>
                <span className="font-display text-lg font-semibold">{t.label}</span>
                <span className="text-sm text-stone-500">{plural(t.count, "atualização", "atualizações")}</span>
              </button>
              {isOpen && (
                <div className="px-4 pb-5 pt-2">
                  <Timeline events={events.filter((e) => e.type === t.type)} />
                </div>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium ring-1 transition ${
        active ? "bg-ink text-white ring-ink" : "bg-white text-stone-700 ring-stone-300 hover:ring-stone-400"
      }`}
    >
      {children}
    </button>
  );
}

/** "Expandir todos" / "Recolher todos", acima das listas recolhíveis. */
function ExpandControls({ onExpand, onCollapse, children }: { onExpand: () => void; onCollapse: () => void; children?: React.ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2">
      {children}
      <button type="button" onClick={onExpand} className="rounded-full px-3 py-1.5 text-sm font-medium text-stone-600 hover:bg-white">
        Expandir todos
      </button>
      <button type="button" onClick={onCollapse} className="rounded-full px-3 py-1.5 text-sm font-medium text-stone-600 hover:bg-white">
        Recolher todos
      </button>
    </div>
  );
}

// ---------- Por vídeo ----------

/** Um cartão por vídeo (mais novo primeiro): miniatura, título e os momentos em que o carro é citado.
 *  As atualizações de cada vídeo ficam recolhidas; clicar num momento toca o vídeo ali. */
export function VideosTab({ events }: { events: TimelineEvent[] }) {
  const player = usePlayer();
  const groups = videoGroups(events);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (yid: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      next.has(yid) ? next.delete(yid) : next.add(yid);
      return next;
    });
  return (
    <div>
      <ExpandControls onExpand={() => setOpen(new Set(groups.map((g) => g.video.youtube_id)))} onCollapse={() => setOpen(new Set())} />
      <div className="space-y-4">
        {groups.map(({ video, events: evs }) => {
          const isOpen = open.has(video.youtube_id);
          return (
            <article key={video.youtube_id} className="overflow-hidden rounded-2xl bg-white shadow-sm ring-1 ring-stone-200">
              <div className="flex flex-col gap-4 p-4 sm:flex-row">
                <a
                  href={evs[0].link}
                  target="_blank"
                  rel="noopener"
                  onClick={player.onLinkClick(playFromEvent(evs[0]))}
                  className="group relative block shrink-0 overflow-hidden rounded-xl sm:w-48"
                  title="Assistir a partir da primeira citação"
                >
                  {video.thumbnail ? (
                    <img src={video.thumbnail} alt="" loading="lazy" className="aspect-video w-full object-cover transition group-hover:scale-105" />
                  ) : (
                    <span className="block aspect-video w-full bg-stone-200" />
                  )}
                  <span className="absolute inset-0 flex items-center justify-center bg-ink/0 transition group-hover:bg-ink/30">
                    <span className="rounded-full bg-red-600 px-3 py-1 text-sm font-semibold text-white opacity-90 shadow">▶ {formatTime(evs[0].timestamp_s)}</span>
                  </span>
                </a>
                <div className="min-w-0 flex-1">
                  <h3 className="font-display text-lg font-semibold leading-snug">{video.title}</h3>
                  <p className="mt-1 text-sm text-stone-500">
                    {formatDate(video.published_at)}
                    {video.duration_s ? ` · ${formatTime(video.duration_s)} de vídeo` : ""}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-1.5" aria-label="Momentos em que o carro é citado">
                    {evs.map((e) => (
                      <button
                        key={e.id}
                        type="button"
                        onClick={() => player.open(playFromEvent(e))}
                        title={`${EVENT[e.type].label}: ${e.description}`}
                        className="inline-flex items-center gap-1 rounded-full bg-paper px-2.5 py-1 text-sm tabular-nums text-stone-700 ring-1 ring-stone-200 transition hover:bg-red-600 hover:text-white hover:ring-red-600"
                      >
                        <span aria-hidden>{EVENT[e.type].icon}</span>
                        {formatTime(e.timestamp_s)}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={() => toggle(video.youtube_id)}
                    aria-expanded={isOpen}
                    className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium text-brass-600 hover:text-ink"
                  >
                    <span className={`text-xs transition-transform ${isOpen ? "rotate-90" : ""}`}>▶</span>
                    {isOpen ? "Esconder as atualizações" : `Ver ${evs.length === 1 ? "a atualização" : `as ${evs.length} atualizações`}`}
                  </button>
                </div>
              </div>
              {isOpen && (
                <ol className="divide-y divide-stone-100 border-t border-stone-100">
                  {evs.map((e) => (
                    <li key={e.id} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start sm:gap-4 sm:px-5">
                      <PlayButton event={e} label={formatTime(e.timestamp_s)} />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2 text-sm">
                          <span className="font-medium text-stone-700">
                            {EVENT[e.type].icon} {EVENT[e.type].label}
                          </span>
                          {e.new_status && <StatusBadge status={e.new_status} />}
                          {e.warehouse && <PlaceBadge {...e.warehouse} />}
                        </div>
                        <p className="mt-1 text-stone-800">{e.description}</p>
                        <p className="mt-1 font-display text-sm italic text-stone-500">“{e.quote}”</p>
                      </div>
                    </li>
                  ))}
                </ol>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
