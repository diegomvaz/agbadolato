import { Link } from "react-router";
import { useCars, useMeta, useUpdates } from "../api";
import { CarCard, CarGridSkeleton } from "../components/CarCard";
import { Timeline } from "../components/Timeline";
import { STATUS, plural, useTitle } from "../format";

export function Home() {
  useTitle(undefined);
  const meta = useMeta();
  const cars = useCars();
  const updates = useUpdates(8);

  // destaque: carros com foto escolhida e mais atualizações
  const featured = (cars.data ?? [])
    .filter((c) => c.image?.startsWith("/api/"))
    .sort((a, b) => b.events - a.events)
    .slice(0, 4);
  // fundo do topo: só as fotos escolhidas (as miniaturas do YouTube têm texto e rostos demais)
  const mosaic = (cars.data ?? []).filter((c) => c.image?.startsWith("/api/")).slice(0, 18);

  return (
    <>
      <section className="relative overflow-hidden bg-ink text-white">
        <div className="absolute inset-0 grid grid-cols-3 grid-rows-3 opacity-30 sm:grid-cols-6" aria-hidden>
          {mosaic.map((c) => (
            <img key={c.id} src={c.image ?? ""} alt="" className="h-full w-full object-cover" />
          ))}
        </div>
        <div className="absolute inset-0 bg-gradient-to-t from-ink via-ink/80 to-ink/40" aria-hidden />
        <div className="container-page relative py-20 sm:py-28">
          <p className="text-sm font-medium uppercase tracking-[0.2em] text-brass-400">Carros antigos · restauração · história</p>
          <h1 className="mt-3 max-w-3xl text-4xl font-bold leading-tight sm:text-6xl">
            A coleção do <span className="text-brass-400">AG Badolato</span>, carro por carro.
          </h1>
          <p className="mt-5 max-w-2xl text-lg text-stone-300">
            Cada vídeo do canal traz novidades de vários carros: restaurações, problemas, peças trocadas, documentação e
            mudanças de galpão. Aqui está tudo organizado, com o link para o momento exato do vídeo.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/carros" className="rounded-full bg-brass-500 px-6 py-3 font-semibold text-ink hover:bg-brass-400">
              Ver a coleção
            </Link>
            <a
              href={meta.data?.channel_url ?? "https://www.youtube.com/agbadolato"}
              target="_blank"
              rel="noopener"
              className="rounded-full px-6 py-3 font-semibold ring-1 ring-white/30 hover:bg-white/10"
            >
              ▶ Assistir no YouTube
            </a>
          </div>
          {meta.data && (
            <dl className="mt-12 grid max-w-2xl grid-cols-3 gap-6 border-t border-white/10 pt-8">
              {[
                ["carros", meta.data.total_cars],
                ["atualizações", meta.data.total_events],
                ["vídeos analisados", meta.data.total_videos],
              ].map(([label, n]) => (
                <div key={label}>
                  <dt className="text-sm text-stone-400">{label}</dt>
                  <dd className="font-display text-3xl font-bold sm:text-4xl">{Number(n).toLocaleString("pt-BR")}</dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      </section>

      {meta.data && (
        <section className="container-page -mt-6 relative">
          <div className="flex flex-wrap gap-1 rounded-2xl bg-white p-3 shadow-lg ring-1 ring-stone-200">
            {meta.data.statuses
              .filter((s) => s.count)
              .map((s) => (
                <Link
                  key={s.status}
                  to={`/carros?status=${s.status}`}
                  className="flex shrink-0 items-center gap-2 rounded-xl px-3 py-2 text-sm hover:bg-stone-50"
                >
                  <span className={`h-2.5 w-2.5 rounded-full ${STATUS[s.status].dot}`} />
                  <span className="font-medium">{s.label}</span>
                  <span className="text-stone-400">{s.count}</span>
                </Link>
              ))}
          </div>
        </section>
      )}

      <section className="container-page mt-14">
        <div className="mb-5 flex items-end justify-between gap-4">
          <h2 className="text-2xl font-bold sm:text-3xl">Em destaque</h2>
          <Link to="/carros" className="text-sm font-medium text-brass-600 hover:underline">
            Todos os {meta.data ? plural(meta.data.total_cars, "carro", "carros") : "carros"} →
          </Link>
        </div>
        {cars.isPending ? (
          <CarGridSkeleton n={4} />
        ) : (
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {featured.map((c) => (
              <CarCard key={c.id} car={c} />
            ))}
          </div>
        )}
      </section>

      <section className="container-page mt-16 grid gap-10 lg:grid-cols-[1fr_20rem]">
        <div>
          <h2 className="mb-6 text-2xl font-bold sm:text-3xl">Últimas atualizações</h2>
          {updates.isPending ? (
            <div className="space-y-4">
              {[1, 2, 3].map((i) => (
                <div key={i} className="skeleton h-40" />
              ))}
            </div>
          ) : (
            <Timeline events={updates.data ?? []} showCar />
          )}
        </div>
        <aside className="space-y-4 lg:pt-14">
          <div className="rounded-2xl bg-ink p-6 text-stone-300">
            <h3 className="text-xl font-semibold text-white">Como funciona</h3>
            <p className="mt-2 text-sm leading-relaxed">
              Os vídeos são transcritos e lidos por IA, que aponta o que foi dito sobre cada carro. Tudo é revisado antes
              de entrar aqui, e cada atualização guarda a frase original e o segundo do vídeo em que ela aparece.
            </p>
          </div>
          <Link to="/locais" className="block rounded-2xl bg-white p-6 ring-1 ring-stone-200 hover:ring-brass-400">
            <h3 className="text-xl font-semibold">📍 Onde estão os carros</h3>
            <p className="mt-1 text-sm text-stone-600">Galpões, museu e oficinas, com os carros de cada um.</p>
          </Link>
          <Link to="/pessoas" className="block rounded-2xl bg-white p-6 ring-1 ring-stone-200 hover:ring-brass-400">
            <h3 className="text-xl font-semibold">👤 Quem cuida</h3>
            <p className="mt-1 text-sm text-stone-600">Mecânicos, funileiros, despachantes e a equipe da coleção.</p>
          </Link>
        </aside>
      </section>
    </>
  );
}
