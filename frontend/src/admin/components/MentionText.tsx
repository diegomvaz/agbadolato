import { Fragment, type ReactNode } from "react";
import { CarImage } from "../../components/ui";
import { STATUS } from "../../format";
import type { Mention } from "../api";
import { dateBR } from "../labels";

// o Claude cita os carros pelo código do catálogo; os parênteses em volta também somem ("… (car:62)")
const TOKEN = /\(?\b(car|pending):(\d+)\b\)?/g;

/**
 * Texto da análise com os códigos "car:N" / "pending:N" trocados por etiquetas com o nome do carro
 * (miniatura, status e local), com link para a ficha. Com `onLink`, um carro diferente do vinculado
 * ganha o botão "vincular a este".
 */
export function MentionText({
  text,
  mentions,
  linkedKey,
  onLink,
}: {
  text: string;
  mentions: Record<string, Mention>;
  linkedKey?: string | null;
  onLink?: (key: string) => void;
}) {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(TOKEN)) {
    const key = `${m[1]}:${m[2]}`;
    const mention = mentions[key];
    if (!mention) continue; // código desconhecido: fica como está
    const start = m.index ?? 0;
    parts.push(text.slice(last, start));
    parts.push(<MentionChip key={`${key}-${start}`} m={mention} linked={key === linkedKey} onLink={onLink && (() => onLink(key))} />);
    last = start + m[0].length;
  }
  parts.push(text.slice(last));
  return (
    <>
      {parts.map((p, i) => (
        <Fragment key={i}>{p}</Fragment>
      ))}
    </>
  );
}

function MentionChip({ m, linked, onLink }: { m: Mention; linked: boolean; onLink?: () => void }) {
  const base = "mx-0.5 inline-flex max-w-full items-center gap-1.5 rounded-full py-0.5 pl-0.5 pr-2 align-middle text-[11px] font-medium not-italic ring-1";
  if (m.kind === "pending") {
    const when = m.video_date ? ` · proposto no vídeo de ${dateBR(m.video_date)}` : "";
    return (
      <span className={`${base} bg-sky-50 pl-2 text-sky-900 ring-sky-200`} title={m.video_title ? `Carro novo proposto em “${m.video_title}”` : "Carro novo ainda não revisado"}>
        <span className="rounded-full bg-sky-200/70 px-1 text-[10px] font-semibold uppercase">novo</span>
        <span className="truncate">{m.name}</span>
        <span className="hidden font-normal text-sky-700 sm:inline">{when}</span>
        {onLink && !linked && <LinkButton onClick={onLink} />}
      </span>
    );
  }
  const status = m.status ? STATUS[m.status] : null;
  const details = [status && m.status !== "unknown" ? status.label : null, m.warehouse].filter(Boolean).join(" · ");
  return (
    <span className={`${base} ${linked ? "bg-teal-50 text-teal-900 ring-teal-300" : "bg-white text-stone-800 ring-stone-300"}`} title={details || undefined}>
      <CarImage src={m.image} alt="" className="h-4 w-6 shrink-0 rounded-full" />
      <a href={`/cars/${m.id}`} target="_blank" rel="noopener" className="truncate hover:text-brass-600 hover:underline">
        {m.name}
      </a>
      {details && <span className="hidden font-normal text-stone-500 sm:inline">· {details}</span>}
      {linked ? <span className="text-[10px] font-semibold uppercase text-teal-700">vinculado</span> : onLink && <LinkButton onClick={onLink} />}
    </span>
  );
}

function LinkButton({ onClick }: { onClick: () => void }) {
  return (
    <button onClick={onClick} className="rounded-full bg-ink px-1.5 text-[10px] font-semibold text-white hover:bg-brass-600" title="Trocar o vínculo deste carro para este">
      vincular a este
    </button>
  );
}
