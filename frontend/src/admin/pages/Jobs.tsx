import { Link } from "react-router";
import { useTitle } from "../../format";
import { api, useJobs, type Job } from "../api";
import { ErrorState } from "../components/States";
import { AdminHeader, Button, Card, Empty, JobStatusChip, PageSkeleton, ProgressBar } from "../components/ui";
import { useAction } from "../feedback";
import { JOB_TYPE, dateTimeBR, elapsed, plain } from "../labels";

/** Ações de um job (usadas na fila e na página do vídeo). */
export function useJobActions() {
  const invalidate = [["admin"]];
  const cancel = useAction((id: number) => api.post(`/jobs/${id}/cancel`), { invalidate });
  const retry = useAction((id: number) => api.post(`/jobs/${id}/retry`), { invalidate });
  return { cancel, retry };
}

function JobTitle({ job }: { job: Job }) {
  return (
    <span className="font-medium">
      {JOB_TYPE[job.type]}
      {job.force && <span className="ml-1 text-xs font-normal text-stone-500">(forçado)</span>}
      {job.video && (
        <>
          {" — "}
          <Link to={`/videos/${job.video.youtube_id}`} className="hover:text-brass-600 hover:underline">
            {job.video.title}
          </Link>
        </>
      )}
    </span>
  );
}

export function Jobs() {
  useTitle("Fila");
  const { data, error, refetch } = useJobs();
  const { cancel, retry } = useJobActions();
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return (
    <div className="space-y-8">
      <AdminHeader title="Fila de jobs" />

      <section>
        <h2 className="mb-3 text-lg font-semibold">Em execução</h2>
        {data.running.length ? (
          <div className="space-y-2">
            {data.running.map((j) => (
              <Card key={j.id} className="p-4">
                <div className="mb-2 flex flex-wrap items-center gap-3">
                  <JobTitle job={j} />
                  <span className="text-xs text-stone-500">há {elapsed(j.started_at)}</span>
                  <Button variant="danger" size="sm" className="ml-auto" disabled={j.cancel_requested} onClick={() => cancel.run(j.id)}>
                    {j.cancel_requested ? "Cancelando…" : "Cancelar"}
                  </Button>
                </div>
                <ProgressBar value={j.progress} />
                <p className="mt-1 text-sm text-stone-600">
                  {Math.round(j.progress * 100)}% — {j.message || "Iniciando…"}
                </p>
              </Card>
            ))}
          </div>
        ) : (
          <p className="text-sm text-stone-500">Nenhum job em execução.</p>
        )}
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold">Na fila ({data.queued.length})</h2>
        {data.queued.length ? (
          <Card>
            <ol className="divide-y divide-stone-100">
              {data.queued.map((j, i) => (
                <li key={j.id} className="flex items-center gap-3 p-3 text-sm">
                  <span className="w-6 text-right font-mono text-stone-400">{i + 1}</span>
                  <JobTitle job={j} />
                  <Button size="sm" className="ml-auto" onClick={() => cancel.run(j.id)}>
                    Cancelar
                  </Button>
                </li>
              ))}
            </ol>
          </Card>
        ) : (
          <p className="text-sm text-stone-500">A fila está vazia.</p>
        )}
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold">Recentes</h2>
        {data.recent.length ? (
          <Card>
            <div className="divide-y divide-stone-100">
              {data.recent.map((j) => (
                <div key={j.id} className="p-3 text-sm">
                  <div className="flex flex-wrap items-center gap-3">
                    <JobStatusChip status={j.status} />
                    <JobTitle job={j} />
                    <span className="ml-auto whitespace-nowrap text-xs text-stone-500">
                      {dateTimeBR(j.finished_at)}
                      {j.started_at && ` · ${elapsed(j.started_at, j.finished_at)}`}
                    </span>
                    {(j.status === "failed" || j.status === "canceled") && (
                      <Button size="sm" onClick={() => retry.run(j.id)}>
                        Tentar de novo
                      </Button>
                    )}
                  </div>
                  {j.error ? (
                    <details className="mt-1">
                      <summary className="cursor-pointer truncate text-red-700">{plain(j.error)}</summary>
                      <pre className="mt-1 whitespace-pre-wrap rounded-lg bg-red-50 p-2 text-xs text-red-800">{plain(j.error)}</pre>
                    </details>
                  ) : (
                    j.message && <p className="mt-1 text-stone-500">{j.message}</p>
                  )}
                </div>
              ))}
            </div>
          </Card>
        ) : (
          <Empty>Nenhum job concluído ainda.</Empty>
        )}
      </section>
    </div>
  );
}
