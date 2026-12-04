import { useNavigate } from "react-router";
import { useTitle } from "../../format";
import { api, type CarFields } from "../api";
import { CarForm } from "../components/CarForm";
import { AdminHeader, Card } from "../components/ui";
import { useAction } from "../feedback";

export function CarNew() {
  useTitle("Novo carro");
  const navigate = useNavigate();
  const create = useAction((f: CarFields) => api.post<{ id: number; message: string }>("/cars", f), {
    invalidate: [["admin", "cars"], ["meta"], ["cars"]],
    onSuccess: (r) => navigate(`/cars/${r.id}`),
  });
  return (
    <div className="max-w-xl">
      <AdminHeader title="Novo carro" back={{ to: "/cars", label: "Carros" }} />
      <Card className="p-5">
        <p className="mb-4 text-sm text-stone-600">
          Normalmente os carros entram pela revisão dos vídeos. Use isto só para um carro que ainda não apareceu em nenhum vídeo analisado.
        </p>
        <CarForm initial={{}} submitLabel="Criar carro" busy={create.pending} onSubmit={(f) => create.run(f)} />
      </Card>
    </div>
  );
}
