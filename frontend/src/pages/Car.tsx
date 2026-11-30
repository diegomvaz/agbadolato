import { Link, useParams } from "react-router";
import { useCar } from "../api";
import { carTitle } from "../components/CarCard";
import { Timeline } from "../components/Timeline";
import { CarImage, PlaceBadge, QueryState, StatusBadge } from "../components/ui";
import { formatDate, plural, useTitle } from "../format";

const FIELDS = [
  ["make", "Marca"],
  ["model", "Modelo"],
  ["version", "Versão"],
  ["year", "Ano"],
  ["color", "Cor"],
  ["nickname", "Apelido"],
  ["plate", "Placa"],
  ["chassis", "Chassi"],
] as const;

export function Car() {
  const id = Number(useParams().id);
  const car = useCar(id);
  useTitle(car.data?.name);

  if (car.error) return <QueryState error={car.error} retry={() => car.refetch()} />;
  if (car.isPending) {
    return (
      <div className="container-page grid gap-8 py-10 lg:grid-cols-2">
        <div className="skeleton aspect-[4/3]" />
        <div className="space-y-4">
          <div className="skeleton h-10 w-3/4" />
          <div className="skeleton h-6 w-1/3" />
          <div className="skeleton h-40" />
        </div>
      </div>
    );
  }

  const c = car.data;
  const specs = FIELDS.filter(([k]) => c[k] !== null && c[k] !== "");

  return (
    <>
      <section className="relative overflow-hidden bg-ink text-white">
        {c.image && <img src={c.image} alt="" aria-hidden className="absolute inset-0 h-full w-full scale-110 object-cover opacity-30 blur-2xl" />}
        <div className="container-page relative grid items-center gap-8 py-10 lg:grid-cols-[1.2fr_1fr] lg:py-14">
          <CarImage src={c.image} caption alt={c.name} className="aspect-video w-full rounded-2xl shadow-2xl ring-1 ring-white/10" />
          <div>
            <Link to="/carros" className="text-sm text-stone-400 hover:text-white">
              ← Todos os carros
            </Link>
            {/* a marca em destaque só quando o título não é só ela (ex.: "Buick" sem modelo) */}
            {c.make && carTitle(c) !== c.make && <p className="mt-4 text-sm font-medium uppercase tracking-[0.2em] text-brass-400">{c.make}</p>}
            <h1 className="mt-1 text-4xl font-bold leading-tight sm:text-5xl">{carTitle(c)}</h1>
            {c.nickname && <p className="mt-2 font-display text-xl italic text-stone-300">“{c.nickname}”</p>}
            <div className="mt-5 flex flex-wrap items-center gap-2">
              <StatusBadge status={c.status} size="md" />
              {c.warehouse && <PlaceBadge {...c.warehouse} />}
              {c.year && <span className="rounded-full bg-white/10 px-3 py-1 text-sm font-medium">{c.year}</span>}
            </div>
            {c.state_as_of && <p className="mt-3 text-sm text-stone-400">Situação segundo o vídeo de {formatDate(c.state_as_of)}.</p>}
            <p className="mt-6 text-stone-300">
              {plural(c.events, "atualização", "atualizações")} em {plural(c.videos.length, "vídeo", "vídeos")}
              {c.last_date && ` · a mais recente em ${formatDate(c.last_date)}`}
            </p>
          </div>
        </div>
      </section>

      <div className="container-page mt-10 grid gap-10 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <section>
          <h2 className="mb-6 text-2xl font-bold sm:text-3xl">Linha do tempo</h2>
          <Timeline events={c.timeline} />
        </section>

        <aside className="space-y-5">
          <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-stone-200">
            <h2 className="text-xl font-semibold">Ficha</h2>
            <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
              {specs.map(([k, label]) => (
                <div key={k}>
                  <dt className="text-xs uppercase tracking-wide text-stone-400">{label}</dt>
                  <dd className="font-medium">{c[k]}</dd>
                </div>
              ))}
            </dl>
            {c.notes && <p className="mt-4 whitespace-pre-line border-t border-stone-100 pt-4 text-sm text-stone-700">{c.notes}</p>}
          </div>

          {c.aliases.length > 0 && (
            <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-stone-200">
              <h2 className="text-xl font-semibold">Também chamado de</h2>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {c.aliases.map((a) => (
                  <span key={a} className="rounded-full bg-paper px-3 py-1 text-sm italic text-stone-700">
                    {a}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-stone-200">
            <h2 className="text-xl font-semibold">Aparece nos vídeos</h2>
            <ul className="mt-3 space-y-3">
              {c.videos.map(({ video, events }) => (
                <li key={video.youtube_id}>
                  <a href={video.url} target="_blank" rel="noopener" className="group flex gap-3">
                    {video.thumbnail && <img src={video.thumbnail} alt="" loading="lazy" className="aspect-video w-24 shrink-0 rounded-md object-cover" />}
                    <div className="min-w-0 text-sm">
                      <div className="line-clamp-2 font-medium group-hover:text-red-600">{video.title}</div>
                      <div className="text-xs text-stone-500">
                        {formatDate(video.published_at)} · {plural(events, "atualização", "atualizações")}
                      </div>
                    </div>
                  </a>
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </div>
    </>
  );
}
