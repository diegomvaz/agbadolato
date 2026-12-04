import { useDeferredValue, useMemo, useState, type ReactNode } from "react";
import { inputClass } from "./ui";

/** Minúsculo e sem acento, um caractere por caractere (os índices continuam valendo no texto original). */
function fold(text: string): string {
  let out = "";
  for (const ch of text) {
    const f = ch.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
    out += f.length === 1 ? f : ch.length === 1 ? ch.toLowerCase().charAt(0) : " ";
  }
  return out;
}

function highlight(text: string, needle: string): { parts: ReactNode[]; hits: number } {
  if (!needle) return { parts: [text], hits: 0 };
  const hay = fold(text);
  const parts: ReactNode[] = [];
  let from = 0;
  let hits = 0;
  for (let i = hay.indexOf(needle); i !== -1; i = hay.indexOf(needle, i + needle.length)) {
    parts.push(text.slice(from, i), <mark key={i} className="rounded bg-brass-400/40 px-0.5">{text.slice(i, i + needle.length)}</mark>);
    from = i + needle.length;
    hits++;
  }
  parts.push(text.slice(from));
  return { parts, hits };
}

/** Transcrição com busca (sem diferenciar acentos) e filtro "só trechos com resultado". */
export function Transcript({ segments, url }: { segments: { start: number; text: string }[]; url: string }) {
  const [query, setQuery] = useState("");
  const [onlyMatches, setOnlyMatches] = useState(false);
  const deferred = useDeferredValue(query);
  const needle = fold(deferred.trim());

  const rows = useMemo(
    () => segments.map((s) => ({ ...s, ...highlight(s.text, needle) })),
    [segments, needle],
  );
  const total = rows.reduce((n, r) => n + r.hits, 0);
  const sep = url.includes("?") ? "&" : "?";

  return (
    <>
      <div className="sticky top-16 z-10 -mx-1 mb-3 flex flex-wrap items-center gap-3 bg-white px-1 py-2">
        <input type="search" className={`${inputClass} max-w-xs`} placeholder="Buscar na transcrição…" value={query} onChange={(e) => setQuery(e.target.value)} />
        <label className="inline-flex items-center gap-1 text-sm text-stone-600">
          <input type="checkbox" className="accent-brass-600" checked={onlyMatches} onChange={(e) => setOnlyMatches(e.target.checked)} /> Só trechos com
          resultado
        </label>
        {needle && <span className="text-sm text-stone-500">{total} resultado(s)</span>}
      </div>
      <ol className="space-y-1 text-[15px] leading-relaxed">
        {rows.map((r, i) =>
          onlyMatches && needle && !r.hits ? null : (
            <li key={i} className="flex gap-3">
              <a
                href={`${url}${sep}t=${Math.floor(r.start)}s`}
                target="_blank"
                rel="noopener"
                className="w-14 shrink-0 pt-1 text-right font-mono text-xs text-brass-600 hover:underline"
              >
                {fmt(r.start)}
              </a>
              <span>{r.parts}</span>
            </li>
          ),
        )}
      </ol>
    </>
  );
}

function fmt(seconds: number): string {
  const s = Math.floor(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}
