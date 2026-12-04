import { Link, useParams } from "react-router";
import { useTitle } from "../../format";
import { api, useVideo, type Job, type VideoDetail } from "../api";
import { ErrorState } from "../components/States";
import { Transcript } from "../components/TranscriptSearch";
import { AdminHeader, Button, Card, Chip, JobStatusChip, PageSkeleton, ProgressBar, VideoStatusChip, buttonClass } from "../components/ui";
import { useAction } from "../feedback";
import { JOB_TYPE, TAB_LABELS, dateBR, dateTimeBR, duration, elapsed, plain } from "../labels";
import { useJobActions } from "./Jobs";

export function Video() {
  const { yid = "" } = useParams();
  const { data, error, refetch } = useVideo(yid);
  useTitle(data?.video.title);
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return <VideoPage data={data} />;
}

function VideoPage({ data }: { data: VideoDetail }) {
  const { video, transcript, segments, jobs } = data;
  const yid = video.youtube_id;
  // enquanto há job ativo, useVideo recarrega o vídeo a cada 3 s (progresso, e a transcrição quando acabar)
  const job = video.job;
  const status = video.status;
  const errorText = plain(video.error);

  const invalidate = [["admin"]];
  const step = (path: "download" | "transcribe" | "analyze", force = false) =>
    api.post(`/videos/${yid}/${path}`, { force });
  const download = useAction((force: boolean) => step("download", force), { invalidate });
  const downloadAgain = useAction(() => step("download", true), {
    invalidate,
    confirm: "Baixar o vídeo de novo e retranscrever? Os arquivos atuais serão substituídos.",
  });
  const transcribe = useAction(() => step("transcribe"), { invalidate });
  const retranscribe = useAction(() => step("transcribe", true), {
    invalidate,
    confirm: "Transcrever de novo? A transcrição atual será substituída.",
  });
  const analyze = useAction(() => step("analyze"), { invalidate });
  const reanalyze = useAction(() => step("analyze", true), {
    invalidate,
    confirm: "Analisar de novo? As sugestões ainda não revisadas deste vídeo serão substituídas (a API será cobrada).",
  });
  const { cancel } = useJobActions();

  const blocked = video.members_only && !data.members_ok;
  return (
    <div>
      <AdminHeader title={video.title} back={{ to: "/", label: "Vídeos" }} />

      <Card className="flex flex-col gap-5 p-4 md:flex-row">
        <a href={video.url} target="_blank" rel="noopener" className="shrink-0">
          {video.thumbnail_url && <img src={video.thumbnail_url} alt="" className="aspect-video w-full rounded-lg object-cover md:w-80" />}
        </a>
        <div className="min-w-0 flex-1">
          <dl className="mb-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm text-stone-600">
            <dt>Publicado</dt>
            <dd>
              {video.published_at && !video.published_at_exact && "≈ "}
              {dateBR(video.published_at)}
            </dd>
            <dt>Duração</dt>
            <dd>{duration(video.duration_s)}</dd>
            <dt>Aba</dt>
            <dd>{TAB_LABELS[video.source_tab] ?? video.source_tab}</dd>
            <dt>ID</dt>
            <dd className="font-mono">{yid}</dd>
            {video.members_only && (
              <>
                <dt>Acesso</dt>
                <dd>
                  <Chip className="bg-purple-100 text-purple-800">Só para membros</Chip>
                </dd>
              </>
            )}
          </dl>

          <VideoStatusChip status={status} />
          {status === "error" && errorText && <div className="mt-2 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800 ring-1 ring-red-200">{errorText}</div>}
          {job && <CurrentJob job={job} onCancel={() => cancel.run(job.id)} />}

          <div className="mt-3 flex flex-wrap gap-2">
            <a href={video.url} target="_blank" rel="noopener" className={buttonClass()}>
              ▶ Abrir no YouTube
            </a>
            {(status === "analyzed" || status === "reviewed") && (
              <Link to={`/review/${yid}`} className={buttonClass("primary")}>
                {status === "analyzed" ? "Revisar sugestões" : "Ver revisão"}
              </Link>
            )}
            {!job && (
              <>
                {["discovered", "selected", "error"].includes(status) &&
                  (blocked ? (
                    <span className="self-center text-sm text-stone-500">Exclusivo para membros: para baixar, configure YTDLP_COOKIES_BROWSER no .env.</span>
                  ) : (
                    <Button variant="primary" busy={download.pending} onClick={() => download.run(false)}>
                      Baixar e transcrever
                    </Button>
                  ))}
                {data.has_audio && status !== "transcribed" && (
                  <Button variant="primary" busy={transcribe.pending} onClick={() => transcribe.run()}>
                    Transcrever
                  </Button>
                )}
                {transcript && (status === "transcribed" || status === "error") ? (
                  <Button variant="primary" busy={analyze.pending} onClick={() => analyze.run()}>
                    Analisar com o Claude
                  </Button>
                ) : (
                  status === "analyzed" && (
                    <Button busy={reanalyze.pending} onClick={() => reanalyze.run()}>
                      Reanalisar
                    </Button>
                  )
                )}
                {status === "transcribed" && (
                  <>
                    <Button busy={retranscribe.pending} onClick={() => retranscribe.run()}>
                      Retranscrever
                    </Button>
                    <Button busy={downloadAgain.pending} onClick={() => downloadAgain.run()}>
                      Baixar de novo
                    </Button>
                  </>
                )}
              </>
            )}
          </div>
        </div>
      </Card>

      {jobs.length > 0 && <VideoJobs jobs={jobs} />}

      <Card className="mt-4 p-4">
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <h2 className="text-lg font-semibold">Transcrição</h2>
          {transcript && (
            <>
              <span className="text-xs text-stone-500">
                {transcript.model} · {segments.length} trechos · áudio {duration(transcript.audio_duration_s)}
                {transcript.processing_s ? ` · processado em ${duration(transcript.processing_s)}` : ""}
              </span>
              <span className="ml-auto flex gap-2 text-sm">
                Baixar:
                {(["txt", "srt", "json"] as const).map((fmt) => (
                  <a key={fmt} className="text-brass-600 hover:underline" href={`/api/admin/videos/${yid}/transcript.${fmt}`}>
                    .{fmt}
                  </a>
                ))}
              </span>
            </>
          )}
        </div>
        {transcript ? <Transcript segments={segments} url={video.url} /> : <p className="text-sm text-stone-500">Este vídeo ainda não foi transcrito.</p>}
      </Card>
    </div>
  );
}

function CurrentJob({ job, onCancel }: { job: Job; onCancel: () => void }) {
  return (
    <div className="mt-3 rounded-xl bg-stone-50 p-3 ring-1 ring-stone-200">
      <div className="mb-1 flex items-center justify-between gap-2 text-sm">
        <span>
          {JOB_TYPE[job.type]} — {job.status === "running" ? job.message || "Iniciando…" : "na fila"}
        </span>
        <Button variant="danger" size="sm" disabled={job.cancel_requested} onClick={onCancel}>
          {job.cancel_requested ? "Cancelando…" : "Cancelar"}
        </Button>
      </div>
      <ProgressBar value={job.progress} />
    </div>
  );
}

function VideoJobs({ jobs }: { jobs: Job[] }) {
  return (
    <Card className="mt-4 p-4">
      <details>
        <summary className="cursor-pointer font-medium">Jobs deste vídeo ({jobs.length})</summary>
        <table className="mt-3 w-full text-sm">
          <thead className="text-left text-xs uppercase text-stone-500">
            <tr>
              <th className="py-1">Tipo</th>
              <th>Status</th>
              <th>Criado</th>
              <th>Duração</th>
              <th>Mensagem</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {jobs.map((j) => (
              <tr key={j.id}>
                <td className="py-1.5">
                  {JOB_TYPE[j.type]}
                  {j.force && <span className="ml-1 text-xs text-stone-500">(forçado)</span>}
                </td>
                <td>
                  <JobStatusChip status={j.status} />
                </td>
                <td className="whitespace-nowrap">{dateTimeBR(j.created_at)}</td>
                <td className="font-mono text-xs">{j.started_at ? elapsed(j.started_at, j.finished_at) : "—"}</td>
                <td className={j.error ? "text-red-700" : "text-stone-600"}>{plain(j.error) || j.message || ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </Card>
  );
}
