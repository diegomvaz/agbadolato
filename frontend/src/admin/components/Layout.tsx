import { NavLink, Outlet, ScrollRestoration, Link } from "react-router";
import { useStatus } from "../api";
import { JOB_TYPE } from "../labels";

function navClass({ isActive }: { isActive: boolean }) {
  return `inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium transition ${
    isActive ? "bg-white/10 text-brass-400" : "text-stone-300 hover:text-white"
  }`;
}

/** Indicador do worker no topo (substitui o polling de /partials/worker-status). */
function WorkerStatus() {
  const { data } = useStatus();
  if (!data) return null;
  const { alive, running, queued } = data.worker;
  if (!alive) {
    return (
      <span className="inline-flex items-center gap-2 text-xs text-stone-300" title="Abra um terminal e rode: uv run python -m app.cli worker">
        <span className="h-2.5 w-2.5 rounded-full bg-red-500" />
        Worker parado — rode <code className="rounded bg-white/10 px-1">uv run python -m app.cli worker</code>
      </span>
    );
  }
  if (!running.length) {
    return (
      <span className="inline-flex items-center gap-2 text-xs text-stone-300">
        <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
        Worker ocioso{queued ? ` · ${queued} na fila` : ""}
      </span>
    );
  }
  return (
    <span className="flex flex-col items-end gap-0.5 text-xs text-stone-300">
      {running.map((j, i) => (
        <Link key={j.id} to={j.video ? `/videos/${j.video.youtube_id}` : "/jobs"} className="inline-flex items-center gap-2 hover:text-brass-400">
          <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-emerald-400" />
          {JOB_TYPE[j.type]}
          {j.video && <span className="max-w-[14rem] truncate">: {j.video.title}</span>}
          <span className="font-mono">{Math.round(j.progress * 100)}%</span>
          {i === running.length - 1 && queued > 0 && <span className="text-stone-500">· {queued} na fila</span>}
        </Link>
      ))}
    </span>
  );
}

export function AdminLayout() {
  const { data } = useStatus();
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b border-white/5 bg-ink/95 text-stone-100 backdrop-blur">
        <div className="container-page flex min-h-16 flex-wrap items-center gap-x-6 gap-y-2 py-2">
          <NavLink to="/" className="flex items-center gap-3">
            <img src="/logo.png" alt="" className="h-9 w-9 rounded-full ring-1 ring-white/20" />
            <span className="font-display text-lg font-semibold leading-none">
              Coleção <span className="text-brass-400">AG Badolato</span>
              <span className="ml-2 rounded-full bg-brass-500/20 px-2 py-0.5 align-middle font-sans text-[11px] font-semibold uppercase tracking-wide text-brass-400">
                admin
              </span>
            </span>
          </NavLink>
          <nav className="flex flex-wrap items-center gap-1">
            <NavLink to="/" end className={navClass}>
              Vídeos
            </NavLink>
            <NavLink to="/jobs" className={navClass}>
              Fila
            </NavLink>
            <NavLink to="/review" className={navClass}>
              Revisão
              {!!data?.review_count && <span className="rounded-full bg-violet-500 px-1.5 text-[11px] font-semibold text-white">{data.review_count}</span>}
            </NavLink>
            <NavLink to="/backup" className={navClass}>
              Backup
            </NavLink>
            <span className="mx-1 text-stone-600">|</span>
            <NavLink to="/cars" className={navClass}>
              Carros
            </NavLink>
            <NavLink to="/warehouses" className={navClass}>
              Locais
            </NavLink>
            <NavLink to="/people" className={navClass}>
              Pessoas
            </NavLink>
          </nav>
          <div className="ml-auto">
            <WorkerStatus />
          </div>
        </div>
      </header>
      <main className="container-page flex-1 py-6">
        <Outlet />
      </main>
      <ScrollRestoration />
    </div>
  );
}
