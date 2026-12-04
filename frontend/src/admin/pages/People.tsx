import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { usePeople, usePerson, type PersonDetail } from "../../api";
import { Timeline } from "../../components/Timeline";
import { useTitle } from "../../format";
import { api } from "../api";
import { ErrorState } from "../components/States";
import { AdminHeader, Button, Card, Empty, Field, PageSkeleton, inputClass } from "../components/ui";
import { useAction } from "../feedback";

export function People() {
  useTitle("Pessoas");
  const { data, error, refetch } = usePeople();
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return (
    <div>
      <AdminHeader title="Pessoas">
        <span className="text-sm text-stone-500">Mecânicos, funileiros, despachantes e funcionários citados nos vídeos.</span>
      </AdminHeader>
      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-stone-50 text-left text-xs uppercase text-stone-500">
            <tr>
              <th className="p-3">Nome</th>
              <th className="p-3">Papel</th>
              <th className="p-3 text-right">Eventos</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {data.map((p) => (
              <tr key={p.id} className="hover:bg-brass-400/5">
                <td className="p-3">
                  <Link to={`/people/${p.id}`} className="font-medium hover:text-brass-600">
                    {p.name}
                  </Link>
                </td>
                <td className="p-3 text-stone-600">{p.role ?? "—"}</td>
                <td className="p-3 text-right">{p.events}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!data.length && <Empty>Nenhuma pessoa ainda.</Empty>}
      </Card>
    </div>
  );
}

export function Person() {
  const id = Number(useParams().id);
  const { data, error, refetch } = usePerson(id);
  useTitle(data?.name);
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return <PersonPage key={id} p={data} />;
}

function PersonPage({ p }: { p: PersonDetail }) {
  const [form, setForm] = useState({ name: p.name, role: p.role ?? "", notes: p.notes ?? "" });
  const save = useAction(() => api.post(`/people/${p.id}`, form), { invalidate: [["people"], ["person", p.id], ["car"], ["warehouse"]] });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.run();
  };
  return (
    <div>
      <AdminHeader title={`👤 ${p.name}`} back={{ to: "/people", label: "Pessoas" }}>
        {p.role && <span className="text-stone-500">{p.role}</span>}
      </AdminHeader>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section>
          <h2 className="mb-3 text-lg font-semibold">Eventos com {p.name}</h2>
          <Timeline events={p.timeline} showCar />
        </section>
        <aside>
          <Card className="p-4">
            <form className="space-y-3" onSubmit={submit}>
              <h2 className="font-semibold">Dados da pessoa</h2>
              <Field label="Nome">
                <input className={inputClass} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
              </Field>
              <Field label="Papel">
                <input className={inputClass} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} placeholder="mecânico, despachante…" />
              </Field>
              <Field label="Observações">
                <textarea className={inputClass} rows={3} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
              </Field>
              <Button type="submit" variant="primary" busy={save.pending}>
                Salvar
              </Button>
            </form>
          </Card>
        </aside>
      </div>
    </div>
  );
}
