import { useState } from "react";
import type { Bucket } from "../../carStats";
import { capitalize, plural } from "../../format";

/**
 * Atividade ao longo do tempo: uma barra por mês (ou por ano, em históricos longos), numa cor só.
 * O detalhe por tipo fica no balão de cada barra (9 tipos em cores seriam indistinguíveis).
 * Clicar numa barra chama `onSelect` com os meses dela.
 */
export function ActivityChart({ buckets, onSelect }: { buckets: Bucket[]; onSelect: (months: string[]) => void }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...buckets.map((b) => b.events.length));
  const monthly = buckets[0]?.key.length === 7;
  const many = buckets.length > 14; // muitos rótulos: mostra só o primeiro mês de cada ano e alguns pontos

  return (
    <figure>
      <div className="relative">
        {/* linha-guia do valor máximo e linha de base */}
        <div className="pointer-events-none absolute inset-x-0 top-0 border-t border-dashed border-stone-200" aria-hidden />
        <span className="pointer-events-none absolute -top-2.5 right-0 bg-white pl-1 text-[11px] tabular-nums text-stone-400" aria-hidden>
          {max}
        </span>
        <div className="flex h-56 items-end gap-0.5 border-b border-stone-300" role="list" aria-label="Atualizações por período">
          {buckets.map((b, i) => {
            const n = b.events.length;
            return (
              <button
                key={b.key}
                role="listitem"
                type="button"
                disabled={n === 0}
                onClick={() => onSelect(b.months)}
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(i)}
                onBlur={() => setHover(null)}
                aria-label={`${b.long}: ${plural(n, "atualização", "atualizações")}`}
                className="group relative flex h-full min-w-0 flex-1 items-end justify-center outline-none disabled:cursor-default"
              >
                <span
                  className={`w-full max-w-10 rounded-t-[4px] transition-colors ${
                    hover === i ? "bg-brass-600" : "bg-brass-500"
                  } group-focus-visible:ring-2 group-focus-visible:ring-ink`}
                  style={{ height: n ? `${Math.max(4, (n / max) * 100)}%` : 0 }}
                />
                {hover === i && n > 0 && <Tooltip bucket={b} align={i < buckets.length / 2 ? "left" : "right"} />}
              </button>
            );
          })}
        </div>
      </div>
      {/* eixo do tempo */}
      <div className="mt-1.5 flex gap-0.5 text-[11px] text-stone-500" aria-hidden>
        {buckets.map((b, i) => {
          const newYear = monthly && (i === 0 || b.year !== buckets[i - 1].year);
          const show = !many || newYear || i === buckets.length - 1 || (monthly && i % 3 === 0);
          return (
            <span key={b.key} className="min-w-0 flex-1 text-center leading-tight">
              {show && (
                <>
                  <span className="block truncate">{b.label}</span>
                  {newYear && <span className="block font-medium text-stone-700">{b.year}</span>}
                </>
              )}
            </span>
          );
        })}
      </div>
    </figure>
  );
}

function Tooltip({ bucket: b, align }: { bucket: Bucket; align: "left" | "right" }) {
  return (
    <span
      className={`pointer-events-none absolute top-0 z-20 w-56 rounded-xl bg-ink p-3 text-left text-xs text-stone-200 shadow-xl ${
        align === "left" ? "left-full ml-2" : "right-full mr-2"
      }`}
    >
      <span className="block font-semibold text-white">{capitalize(b.long)}</span>
      <span className="mb-2 block text-stone-400">{plural(b.events.length, "atualização", "atualizações")}</span>
      {b.types.map((t) => (
        <span key={t.type} className="flex items-center gap-2 py-0.5">
          <span>{t.icon}</span>
          <span className="flex-1">{t.label}</span>
          <span className="tabular-nums text-white">{t.count}</span>
        </span>
      ))}
      <span className="mt-2 block text-stone-500">Clique para ver as atualizações</span>
    </span>
  );
}
