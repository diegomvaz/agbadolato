import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { NotFoundError, type CarStatus } from "../api";
import { STATUS, largeImage } from "../format";

/** Selo de status. "Sem status" (unknown) não informa nada, então não aparece. */
export function StatusBadge({ status, size = "sm" }: { status: CarStatus; size?: "sm" | "md" }) {
  if (status === "unknown") return null;
  const s = STATUS[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-medium ring-1 ring-inset ${s.chip} ${
        size === "md" ? "px-3 py-1 text-sm" : "px-2 py-0.5 text-xs"
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${s.dot}`} />
      {s.label}
    </span>
  );
}

export function PlaceBadge({ id, name }: { id: number; name: string }) {
  return (
    <Link
      to={`/locais/${id}`}
      className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-stone-100 px-2 py-0.5 text-xs font-medium text-stone-700 hover:bg-stone-200"
    >
      📍 {name}
    </Link>
  );
}

/** Foto do carro. Com `large`, pede a miniatura do YouTube em alta e volta para a original se não existir. */
export function CarImage({ src, alt, className = "", large = false }: { src: string | null; alt: string; className?: string; large?: boolean }) {
  const [failed, setFailed] = useState(false);
  const wanted = large && !failed ? largeImage(src) : src;
  if (!wanted) {
    return (
      <div className={`flex items-center justify-center bg-gradient-to-br from-stone-200 to-stone-300 text-5xl ${className}`}>
        <span className="opacity-40">🚗</span>
      </div>
    );
  }
  return (
    <img
      src={wanted}
      alt={alt}
      loading="lazy"
      className={`object-cover ${className}`}
      onError={() => wanted !== src && setFailed(true)}
    />
  );
}

export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: ReactNode; children?: ReactNode }) {
  return (
    <div className="container-page pb-6 pt-10">
      <h1 className="text-3xl font-bold sm:text-4xl">{title}</h1>
      {subtitle && <p className="mt-2 max-w-2xl text-stone-600">{subtitle}</p>}
      {children}
    </div>
  );
}

export function QueryState({ error, retry }: { error: unknown; retry?: () => void }) {
  if (error instanceof NotFoundError) return <NotFound />;
  return (
    <div className="container-page py-20 text-center">
      <p className="text-lg font-medium">Não foi possível carregar.</p>
      <p className="mt-1 text-sm text-stone-500">{error instanceof Error ? error.message : String(error)}</p>
      {retry && (
        <button onClick={retry} className="mt-4 rounded-full bg-ink px-4 py-2 text-sm font-medium text-white">
          Tentar de novo
        </button>
      )}
    </div>
  );
}

export function NotFound() {
  return (
    <div className="container-page py-24 text-center">
      <p className="text-6xl">🛞</p>
      <h1 className="mt-4 text-3xl font-bold">Nada por aqui</h1>
      <p className="mt-2 text-stone-600">Esta página não existe ou o carro saiu do catálogo.</p>
      <Link to="/carros" className="mt-6 inline-block rounded-full bg-ink px-5 py-2.5 text-sm font-medium text-white hover:bg-stone-700">
        Ver todos os carros
      </Link>
    </div>
  );
}
