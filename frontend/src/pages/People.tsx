import { Link, useParams } from "react-router";
import { usePeople, usePerson } from "../api";
import { Timeline } from "../components/Timeline";
import { PageHeader, QueryState } from "../components/ui";
import { plural, useTitle } from "../format";

function initials(name: string) {
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
}

export function People() {
  useTitle("Pessoas");
  const people = usePeople();
  return (
    <>
      <PageHeader title="Pessoas" subtitle="Quem aparece cuidando dos carros nos vídeos: mecânicos, funileiros, despachantes e a equipe da coleção." />
      <div className="container-page">
        {people.error ? (
          <QueryState error={people.error} retry={() => people.refetch()} />
        ) : people.isPending ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 9 }, (_, i) => (
              <div key={i} className="skeleton h-20" />
            ))}
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {people.data.map((p) => (
              <Link
                key={p.id}
                to={`/pessoas/${p.id}`}
                className="group flex items-center gap-4 rounded-2xl bg-white p-4 shadow-sm ring-1 ring-stone-200 transition hover:ring-brass-400"
              >
                <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-ink font-display font-semibold text-brass-400">
                  {initials(p.name)}
                </span>
                <div className="min-w-0">
                  <div className="truncate font-semibold group-hover:text-brass-600">{p.name}</div>
                  <div className="truncate text-sm text-stone-500">
                    {p.role ? `${p.role} · ` : ""}
                    {plural(p.events, "atualização", "atualizações")}
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </>
  );
}

export function Person() {
  const id = Number(useParams().id);
  const person = usePerson(id);
  useTitle(person.data?.name);
  if (person.error) return <QueryState error={person.error} retry={() => person.refetch()} />;
  return (
    <>
      <PageHeader title={person.data?.name ?? "Carregando…"} subtitle={person.data?.role ?? undefined}>
        <Link to="/pessoas" className="mt-3 inline-block text-sm text-stone-500 hover:text-brass-600">
          ← Todas as pessoas
        </Link>
        {person.data?.notes && <p className="mt-3 max-w-2xl whitespace-pre-line text-stone-700">{person.data.notes}</p>}
      </PageHeader>
      <div className="container-page max-w-3xl">
        {person.isPending ? (
          <div className="skeleton h-60" />
        ) : (
          <>
            <h2 className="mb-6 text-2xl font-bold">{plural(person.data.events, "atualização", "atualizações")}</h2>
            <Timeline events={person.data.timeline} showCar />
          </>
        )}
      </div>
    </>
  );
}
