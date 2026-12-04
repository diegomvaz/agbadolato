import { Link } from "react-router";
import type { CarCard as Car } from "../api";
import { formatDate, plural } from "../format";
import { useLinks } from "../links";
import { CarImage, StatusBadge } from "./ui";

/** Título do carro sem o ano e a cor (que aparecem à parte no cartão). */
export function carTitle(car: Pick<Car, "make" | "model" | "version" | "nickname" | "name">): string {
  return [car.make, car.model, car.version].filter(Boolean).join(" ") || car.nickname || car.name;
}

export function CarCard({ car }: { car: Car }) {
  const links = useLinks();
  return (
    <Link
      to={links.car(car.id)}
      className="group flex flex-col overflow-hidden rounded-2xl bg-white shadow-sm ring-1 ring-stone-200 transition hover:-translate-y-0.5 hover:shadow-lg hover:ring-brass-400"
    >
      <div className="relative aspect-[4/3] overflow-hidden">
        <CarImage src={car.image} caption alt={car.name} className="h-full w-full transition duration-500 group-hover:scale-105" />
        <div className="absolute left-3 top-3">
          <StatusBadge status={car.status} />
        </div>
        {car.year && (
          <span className="absolute bottom-3 right-3 rounded-md bg-ink/80 px-2 py-0.5 font-display text-sm font-semibold text-white">
            {car.year}
          </span>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-1 p-4">
        <h3 className="text-lg font-semibold leading-snug group-hover:text-brass-600">{carTitle(car)}</h3>
        {car.nickname && carTitle(car) !== car.nickname && <p className="text-sm italic text-stone-500">“{car.nickname}”</p>}
        <div className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-1 pt-2 text-xs text-stone-500">
          {car.color && <span>🎨 {car.color}</span>}
          {car.warehouse && <span>📍 {car.warehouse.name}</span>}
          <span>
            {plural(car.events, "atualização", "atualizações")}
            {car.last_date && ` · ${formatDate(car.last_date)}`}
          </span>
        </div>
      </div>
    </Link>
  );
}

export function CarGridSkeleton({ n = 8 }: { n?: number }) {
  return (
    <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="overflow-hidden rounded-2xl bg-white ring-1 ring-stone-200">
          <div className="skeleton aspect-[4/3] rounded-none" />
          <div className="space-y-2 p-4">
            <div className="skeleton h-5 w-3/4" />
            <div className="skeleton h-3 w-1/2" />
          </div>
        </div>
      ))}
    </div>
  );
}

/** Miniatura compacta (listas de locais e pessoas). */
export function CarChip({ car }: { car: Car }) {
  const links = useLinks();
  return (
    <Link
      to={links.car(car.id)}
      className="group flex items-center gap-3 rounded-xl bg-white p-2 pr-3 ring-1 ring-stone-200 transition hover:ring-brass-400"
    >
      <CarImage src={car.image} alt="" className="h-12 w-16 shrink-0 rounded-lg" />
      <div className="min-w-0">
        <div className="truncate text-sm font-medium group-hover:text-brass-600">{car.name}</div>
        <StatusBadge status={car.status} />
      </div>
    </Link>
  );
}
