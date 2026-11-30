import { Link } from "react-router";
import type { TimelineEvent } from "../api";
import { EVENT, formatDate, formatTime } from "../format";
import { CarImage, PlaceBadge, StatusBadge } from "./ui";

/** Linha do tempo vertical. Com `showCar`, cada item mostra de qual carro é (locais, pessoas, início). */
export function Timeline({ events, showCar = false }: { events: TimelineEvent[]; showCar?: boolean }) {
  if (!events.length) return <p className="text-sm text-stone-500">Nenhuma atualização registrada.</p>;
  return (
    <ol className="relative space-y-6 border-l-2 border-stone-200 pl-6 sm:pl-8">
      {events.map((e) => (
        <TimelineItem key={e.id} event={e} showCar={showCar} />
      ))}
    </ol>
  );
}

function TimelineItem({ event: e, showCar }: { event: TimelineEvent; showCar: boolean }) {
  const kind = EVENT[e.type];
  return (
    <li className="relative">
      <span className="absolute -left-[39px] top-0 flex h-8 w-8 items-center justify-center rounded-full bg-white text-sm shadow ring-2 ring-stone-200 sm:-left-[47px]">
        {kind.icon}
      </span>
      <div className="rounded-2xl bg-white p-4 shadow-sm ring-1 ring-stone-200 sm:p-5">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <time className="font-semibold">{formatDate(e.date)}</time>
          <span className="text-stone-300">•</span>
          <span className="font-medium text-stone-600">{kind.label}</span>
          {e.new_status && <StatusBadge status={e.new_status} />}
          {e.warehouse && <PlaceBadge {...e.warehouse} />}
        </div>

        {showCar && e.car && (
          <Link to={`/carros/${e.car.id}`} className="mt-3 flex items-center gap-3 hover:text-brass-600">
            <CarImage src={e.car_image} alt="" className="h-10 w-14 shrink-0 rounded-md" />
            <span className="font-display text-lg font-semibold leading-tight">{e.car.name}</span>
          </Link>
        )}

        <p className="mt-2 text-stone-800">{e.description}</p>
        <blockquote className="mt-3 border-l-4 border-brass-400 bg-paper/70 py-2 pl-4 pr-2 font-display text-[15px] italic text-stone-700">
          “{e.quote}”
        </blockquote>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <a
            href={e.link}
            target="_blank"
            rel="noopener"
            className="group inline-flex items-center gap-2 rounded-full bg-stone-900 py-1 pl-1 pr-3 text-xs font-medium text-white hover:bg-red-600"
            title={e.video.title}
          >
            {e.video.thumbnail && <img src={e.video.thumbnail} alt="" className="h-6 w-10 rounded-full object-cover" />}
            ▶ Assistir em {formatTime(e.timestamp_s)}
          </a>
          <span className="line-clamp-1 text-xs text-stone-500">{e.video.title}</span>
        </div>

        {e.people.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {e.people.map((p) => (
              <Link key={p.id} to={`/pessoas/${p.id}`} className="rounded-full bg-sky-50 px-2 py-0.5 text-xs font-medium text-sky-800 hover:bg-sky-100">
                👤 {p.name}
              </Link>
            ))}
          </div>
        )}
      </div>
    </li>
  );
}
