import { Link, useNavigate } from "react-router";
import { useTitle } from "../../format";
import { api, useReviewQueue } from "../api";
import { ErrorState } from "../components/States";
import { AdminHeader, Button, Card, Chip, PageSkeleton, buttonClass } from "../components/ui";
import { useAction } from "../feedback";
import { dateBR, usd } from "../labels";

export function ReviewList() {
  useTitle("Revisão");
  const navigate = useNavigate();
  const { data, error, refetch } = useReviewQueue();
  const next = useAction(() => api.get<{ youtube_id: string | null }>("/review/next"), {
    toast: false,
    onSuccess: (r) => navigate(r.youtube_id ? `/review/${r.youtube_id}` : "/review"),
  });
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return (
    <div>
      <AdminHeader title="Revisão">
        <span className="text-sm text-stone-500">
          {data.videos.length} vídeo(s) aguardando revisão · {data.n_analyses} análise(s) feitas · total gasto {usd(data.total_cost)}
          {data.n_analyses > 0 && ` (média ${usd(data.total_cost / data.n_analyses)} por vídeo)`}
        </span>
        {data.videos.length > 0 && (
          <Button variant="primary" className="ml-auto" busy={next.pending} onClick={() => next.run()}>
            Revisar o próximo →
          </Button>
        )}
      </AdminHeader>

      <p className="mb-4 text-sm text-stone-600">
        Nada entra no catálogo sem passar por aqui. Abra um vídeo, corrija o que estiver errado e clique em <strong>Aprovar vídeo</strong>. A fila vai do
        vídeo mais antigo ao mais novo.
      </p>

      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-stone-50 text-left text-xs uppercase text-stone-500">
            <tr>
              <th className="w-32 p-3" />
              <th className="p-3">Vídeo</th>
              <th className="whitespace-nowrap p-3">Publicado</th>
              <th className="p-3">Carros</th>
              <th className="p-3">Eventos</th>
              <th className="p-3">Custo</th>
              <th className="p-3" />
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {data.videos.map(({ video: v, cars, new: novos, low, events, cost_usd }) => (
              <tr key={v.youtube_id} className="hover:bg-brass-400/5">
                <td className="p-3">{v.thumbnail_url && <img src={v.thumbnail_url} alt="" loading="lazy" className="aspect-video w-28 rounded-md object-cover" />}</td>
                <td className="p-3">
                  <Link to={`/review/${v.youtube_id}`} className="font-medium hover:text-brass-600">
                    {v.title}
                  </Link>
                </td>
                <td className="whitespace-nowrap p-3">{dateBR(v.published_at)}</td>
                <td className="whitespace-nowrap p-3">
                  {cars}{" "}
                  {novos > 0 && <Chip className="bg-sky-100 text-sky-800">{novos} novo(s)</Chip>}{" "}
                  {low > 0 && <Chip className="bg-amber-100 text-amber-800">{low} duvidoso(s)</Chip>}
                </td>
                <td className="p-3">{events}</td>
                <td className="whitespace-nowrap p-3">{cost_usd !== null && usd(cost_usd)}</td>
                <td className="p-3 text-right">
                  <Link to={`/review/${v.youtube_id}`} className={buttonClass("secondary", "sm")}>
                    Revisar
                  </Link>
                </td>
              </tr>
            ))}
            {!data.videos.length && (
              <tr>
                <td colSpan={7} className="p-8 text-center text-stone-500">
                  Nenhum vídeo aguardando revisão.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
