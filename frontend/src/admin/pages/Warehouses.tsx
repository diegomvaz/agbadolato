import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { useWarehouse, useWarehouses, type WarehouseDetail } from "../../api";
import { CarChip } from "../../components/CarCard";
import { Timeline } from "../../components/Timeline";
import { plural, useTitle } from "../../format";
import { api } from "../api";
import { ErrorState } from "../components/States";
import { AdminHeader, Button, Card, Field, PageSkeleton, inputClass } from "../components/ui";
import { useAction, useFeedback } from "../feedback";

const placeKeys = [["warehouses"], ["warehouse"], ["meta"], ["admin", "cars"], ["admin", "car"], ["car"], ["cars"]];

export function Warehouses() {
  useTitle("Locais");
  const { data, error, refetch } = useWarehouses();
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return (
    <div>
      <AdminHeader title="Locais">
        <span className="text-sm text-stone-500">Galpões, o museu, oficinas… onde cada carro está hoje (pelo evento mais recente).</span>
      </AdminHeader>
      <div className="grid gap-4 md:grid-cols-2">
        {data.map((w) => (
          <Card key={w.id ?? "none"} className="p-4">
            <div className="mb-3 flex items-baseline gap-2">
              {w.id ? (
                <Link to={`/warehouses/${w.id}`} className="text-lg font-semibold hover:text-brass-600">
                  📍 {w.name}
                </Link>
              ) : (
                <span className="text-lg font-semibold text-stone-500">{w.name}</span>
              )}
              <span className="text-sm text-stone-500">{plural(w.cars.length, "carro", "carros")}</span>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {w.cars.slice(0, 8).map((c) => (
                <CarChip key={c.id} car={c} />
              ))}
            </div>
            {w.cars.length > 8 && (
              <p className="mt-2 text-xs text-stone-500">
                e mais {w.cars.length - 8}…{" "}
                {w.id && (
                  <Link to={`/warehouses/${w.id}`} className="text-brass-600 hover:underline">
                    ver todos
                  </Link>
                )}
              </p>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}

export function Warehouse() {
  const id = Number(useParams().id);
  const { data, error, refetch } = useWarehouse(id);
  useTitle(data?.name);
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return <WarehousePage key={id} w={data} />;
}

function WarehousePage({ w }: { w: WarehouseDetail }) {
  const [name, setName] = useState(w.name);
  const [notes, setNotes] = useState(w.notes ?? "");
  const save = useAction(() => api.post(`/warehouses/${w.id}`, { name, notes }), { invalidate: placeKeys });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.run();
  };
  return (
    <div>
      <AdminHeader title={`📍 ${w.name}`} back={{ to: "/warehouses", label: "Locais" }} />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section className="space-y-6">
          <Card className="p-4">
            <h2 className="mb-3 font-semibold">Carros aqui hoje ({w.cars.length})</h2>
            {w.cars.length ? (
              <div className="grid gap-2 sm:grid-cols-2">
                {w.cars.map((c) => (
                  <CarChip key={c.id} car={c} />
                ))}
              </div>
            ) : (
              <p className="text-sm text-stone-500">Nenhum.</p>
            )}
          </Card>
          <div>
            <h2 className="mb-3 text-lg font-semibold">Entradas registradas</h2>
            <Timeline events={w.arrivals} showCar />
          </div>
        </section>
        <aside className="space-y-4">
          <Card className="p-4">
            <form className="space-y-3" onSubmit={submit}>
              <h2 className="font-semibold">Dados do local</h2>
              <Field label="Nome">
                <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} required />
              </Field>
              <Field label="Observações">
                <textarea className={inputClass} rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
              </Field>
              <Button type="submit" variant="primary" busy={save.pending}>
                Salvar
              </Button>
            </form>
          </Card>
          <MergeWarehouse keep={w} />
        </aside>
      </div>
    </div>
  );
}

function MergeWarehouse({ keep }: { keep: WarehouseDetail }) {
  const { data } = useWarehouses();
  const others = (data ?? []).filter((o) => o.id !== null && o.id !== keep.id);
  const [otherId, setOtherId] = useState("");
  const { confirm } = useFeedback();
  const merge = useAction((id: number) => api.post(`/warehouses/${keep.id}/merge`, { other_id: id }), {
    invalidate: placeKeys,
    onSuccess: () => setOtherId(""),
  });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const other = others.find((o) => String(o.id) === otherId);
    if (!other?.id) return;
    const ok = await confirm(`Unir “${other.name}” a “${keep.name}”? O local “${other.name}” será excluído e os carros e eventos dele passam para cá.`, {
      danger: true,
      confirmLabel: "Unir",
    });
    if (ok) merge.run(other.id);
  };
  return (
    <details className="rounded-2xl bg-white p-4 shadow-sm ring-1 ring-stone-200">
      <summary className="cursor-pointer font-semibold">Unir com outro local…</summary>
      <p className="mt-2 text-xs text-stone-500">
        Use quando o mesmo lugar foi cadastrado com nomes diferentes. O local escolhido é excluído, e os carros e eventos dele passam para{" "}
        <strong>{keep.name}</strong>. O local atual de cada carro é recalculado.
      </p>
      <form className="mt-3 flex flex-col gap-2" onSubmit={submit}>
        <select className={inputClass} value={otherId} onChange={(e) => setOtherId(e.target.value)} required>
          <option value="">Escolha o local duplicado…</option>
          {others.map((o) => (
            <option key={o.id} value={o.id!}>
              {o.name} ({plural(o.cars.length, "carro", "carros")})
            </option>
          ))}
        </select>
        <Button type="submit" variant="danger" className="self-start" busy={merge.pending}>
          Unir a este local
        </Button>
      </form>
    </details>
  );
}
