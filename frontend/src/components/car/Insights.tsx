import { Link } from "react-router";
import type { EventType, Ref } from "../../api";
import type { JourneyStep, TypeCount } from "../../carStats";
import { STATUS, formatDate, plural } from "../../format";

/** "O que foi feito": barras horizontais por tipo, numa cor só, da mais frequente para a menos. */
export function TypeBreakdown({ types, onSelect }: { types: TypeCount[]; onSelect: (type: EventType) => void }) {
  const max = Math.max(1, ...types.map((t) => t.count));
  return (
    <ul className="space-y-1.5">
      {types.map((t) => (
        <li key={t.type}>
          <button
            type="button"
            onClick={() => onSelect(t.type)}
            className="group grid w-full grid-cols-[1.5rem_1fr_auto] items-center gap-2 rounded-lg px-1 py-1 text-left text-sm hover:bg-paper"
            aria-label={`${t.label}: ${t.count}`}
          >
            <span className="text-center">{t.icon}</span>
            <span className="min-w-0">
              <span className="block truncate text-stone-700 group-hover:text-ink">{t.label}</span>
              <span className="mt-1 block h-1.5 rounded-full bg-stone-100">
                <span className="block h-full rounded-full bg-stone-600" style={{ width: `${(t.count / max) * 100}%` }} />
              </span>
            </span>
            <span className="tabular-nums font-medium text-stone-700">{t.count}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Faixa de números da ficha. */
export function StatsStrip({ items }: { items: { label: string; value: string; hint?: string }[] }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl bg-stone-200 ring-1 ring-stone-200 sm:grid-cols-3 lg:grid-cols-5 [&>div:last-child:nth-child(odd)]:col-span-2 lg:[&>div:last-child:nth-child(odd)]:col-span-1">
      {items.map((it) => (
        <div key={it.label} className="flex flex-col justify-center bg-white px-4 py-2.5">
          <dt className="text-[10px] uppercase tracking-wide text-stone-400">{it.label}</dt>
          <dd className="mt-0.5 text-[15px] font-semibold leading-snug text-stone-800">{it.value}</dd>
          {it.hint && <dd className="truncate text-[11px] text-stone-500">{it.hint}</dd>}
        </div>
      ))}
    </dl>
  );
}

/** Sequência de passos (status ou locais) com a data em que cada um começou; o último é o atual. */
export function JourneyRow({ title, steps, empty }: { title: string; steps: JourneyStep[]; empty: string }) {
  return (
    <div>
      <h3 className="text-sm font-semibold uppercase tracking-wide text-stone-500">{title}</h3>
      {steps.length === 0 ? (
        <p className="mt-2 text-sm text-stone-500">{empty}</p>
      ) : (
        <ol className="mt-3 space-y-0">
          {steps.map((s, i) => {
            const last = i === steps.length - 1;
            const dot = s.status ? STATUS[s.status].dot : "bg-stone-400";
            const label = s.place ? (
              <Link to={`/locais/${s.place.id}`} className="hover:text-brass-600">
                {s.label}
              </Link>
            ) : (
              s.label
            );
            return (
              <li key={`${s.label}-${s.date}`} className="relative flex gap-3 pb-3 last:pb-0">
                {!last && <span className="absolute left-[5px] top-4 h-full w-0.5 bg-stone-200" aria-hidden />}
                <span className={`relative mt-1.5 h-3 w-3 shrink-0 rounded-full ring-2 ring-white ${dot} ${last ? "" : "opacity-60"}`} />
                <div className="min-w-0">
                  <div className={`text-sm ${last ? "font-semibold text-ink" : "text-stone-600"}`}>
                    {label}
                    {last && <span className="ml-2 rounded-full bg-ink px-1.5 py-0.5 align-middle text-[10px] font-medium uppercase tracking-wide text-white">atual</span>}
                  </div>
                  <div className="text-xs text-stone-400">desde {formatDate(s.date)}</div>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

export function PeopleList({ people }: { people: (Ref & { count: number })[] }) {
  return (
    <ul className="flex flex-wrap gap-1.5">
      {people.map((p) => (
        <li key={p.id}>
          <Link to={`/pessoas/${p.id}`} className="inline-flex items-center gap-1.5 rounded-full bg-sky-50 py-1 pl-2.5 pr-1 text-sm font-medium text-sky-900 hover:bg-sky-100">
            {p.name}
            <span className="rounded-full bg-white px-1.5 text-xs tabular-nums text-sky-700">{p.count}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function mentionsLabel(n: number) {
  return plural(n, "citação", "citações");
}
