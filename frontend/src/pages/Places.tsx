import { Link, useParams } from "react-router";
import { useWarehouse, useWarehouses } from "../api";
import { CarCard, CarChip, CarGridSkeleton } from "../components/CarCard";
import { Timeline } from "../components/Timeline";
import { CarImage, PageHeader, QueryState } from "../components/ui";
import { plural, useTitle } from "../format";

export function Places() {
  useTitle("Locais");
  const places = useWarehouses();
  return (
    <>
      <PageHeader title="Locais" subtitle="Onde cada carro está hoje: galpões, o museu, garagens e oficinas, pelo vídeo mais recente que fala dele." />
      <div className="container-page">
        {places.error ? (
          <QueryState error={places.error} retry={() => places.refetch()} />
        ) : places.isPending ? (
          <div className="grid gap-5 md:grid-cols-2">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="skeleton h-44" />
            ))}
          </div>
        ) : (
          <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
            {/* só os locais com algum carro hoje (os vazios continuam acessíveis pelo link direto e pela linha do tempo) */}
            {places.data.filter((w) => w.cars.length > 0).map((w) => {
              const inner = (
                <>
                  <div className="flex h-28 gap-0.5 overflow-hidden rounded-t-2xl bg-stone-200">
                    {w.cars.slice(0, 4).map((c) => (
                      <CarImage key={c.id} src={c.image} alt="" className="h-full min-w-0 flex-1" />
                    ))}
                  </div>
                  <div className="p-4">
                    <h2 className="text-xl font-semibold group-hover:text-brass-600">📍 {w.name}</h2>
                    <p className="text-sm text-stone-500">{plural(w.cars.length, "carro", "carros")}</p>
                  </div>
                </>
              );
              const cls = "group block rounded-2xl bg-white shadow-sm ring-1 ring-stone-200 transition hover:ring-brass-400";
              return w.id ? (
                <Link key={w.id} to={`/locais/${w.id}`} className={cls}>
                  {inner}
                </Link>
              ) : (
                <details key="none" className={cls}>
                  <summary className="cursor-pointer list-none">{inner}</summary>
                  <div className="grid gap-2 p-4 pt-0">
                    {w.cars.map((c) => (
                      <CarChip key={c.id} car={c} />
                    ))}
                  </div>
                </details>
              );
            })}
          </div>
        )}
      </div>
    </>
  );
}

export function Place() {
  const id = Number(useParams().id);
  const place = useWarehouse(id);
  useTitle(place.data?.name);
  if (place.error) return <QueryState error={place.error} retry={() => place.refetch()} />;
  return (
    <>
      <PageHeader
        title={place.data ? `📍 ${place.data.name}` : "Carregando…"}
        subtitle={place.data && `${plural(place.data.cars.length, "carro está aqui", "carros estão aqui")} hoje.`}
      >
        <Link to="/locais" className="mt-3 inline-block text-sm text-stone-500 hover:text-brass-600">
          ← Todos os locais
        </Link>
        {place.data?.notes && <p className="mt-3 max-w-2xl whitespace-pre-line text-stone-700">{place.data.notes}</p>}
      </PageHeader>
      <div className="container-page space-y-14">
        {place.isPending ? (
          <CarGridSkeleton n={4} />
        ) : (
          <>
            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {place.data.cars.map((c) => (
                <CarCard key={c.id} car={c} />
              ))}
            </div>
            <section className="max-w-3xl">
              <h2 className="mb-6 text-2xl font-bold">Chegadas registradas</h2>
              <Timeline events={place.data.arrivals} showCar />
            </section>
          </>
        )}
      </div>
    </>
  );
}
