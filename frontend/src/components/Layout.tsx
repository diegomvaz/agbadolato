import { useState } from "react";
import { NavLink, Outlet, ScrollRestoration } from "react-router";

const NAV = [
  { to: "/", label: "Início", end: true },
  { to: "/carros", label: "Carros" },
  { to: "/locais", label: "Locais" },
  { to: "/pessoas", label: "Pessoas" },
  { to: "/sobre", label: "Sobre" },
];

const CHANNEL = "https://www.youtube.com/agbadolato";
export const AUTHOR_SITE = "https://diegovaz.tech";

function navClass({ isActive }: { isActive: boolean }) {
  return `rounded-full px-3 py-1.5 text-sm font-medium transition ${
    isActive ? "bg-white/10 text-brass-400" : "text-stone-300 hover:text-white"
  }`;
}

export function Layout() {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b border-white/5 bg-ink/95 text-stone-100 backdrop-blur">
        <div className="container-page flex h-16 items-center gap-6">
          <NavLink to="/" className="flex items-center gap-3" onClick={() => setOpen(false)}>
            <img src="/logo.png" alt="" className="h-9 w-9 rounded-full ring-1 ring-white/20" />
            <span className="font-display text-lg font-semibold leading-none">
              Coleção <span className="text-brass-400">AG Badolato</span>
            </span>
          </NavLink>
          <nav className="ml-auto hidden items-center gap-1 md:flex">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.end} className={navClass}>
                {n.label}
              </NavLink>
            ))}
            <a href={CHANNEL} target="_blank" rel="noopener" className="ml-3 rounded-full bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-500">
              ▶ Canal
            </a>
          </nav>
          <button
            className="ml-auto rounded-md p-2 text-stone-300 hover:bg-white/10 md:hidden"
            aria-label="Menu"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              {open ? <path d="M6 6l12 12M18 6L6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
            </svg>
          </button>
        </div>
        {open && (
          <nav className="container-page flex flex-col gap-1 pb-4 md:hidden">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.end} className={navClass} onClick={() => setOpen(false)}>
                {n.label}
              </NavLink>
            ))}
            <a href={CHANNEL} target="_blank" rel="noopener" className="px-3 py-1.5 text-sm text-red-400">
              ▶ Canal no YouTube
            </a>
          </nav>
        )}
      </header>

      <main className="flex-1">
        <Outlet />
      </main>

      <footer className="mt-16 border-t border-stone-200 bg-white/50">
        <div className="container-page grid gap-4 py-8 text-sm text-stone-500 md:grid-cols-[1fr_auto] md:items-center">
          <div className="space-y-1">
            <p>
              Catálogo montado a partir dos vídeos do canal{" "}
              <a href={CHANNEL} target="_blank" rel="noopener" className="font-medium text-stone-700 hover:text-brass-600">
                youtube.com/agbadolato
              </a>
              . Cada atualização leva ao momento exato em que foi dita no vídeo.
            </p>
            <p>
              Projeto pessoal de estudo, feito por hobby e sem fins lucrativos.{" "}
              <NavLink to="/sobre" className="font-medium text-stone-700 hover:text-brass-600">
                Saiba mais
              </NavLink>
              .
            </p>
          </div>
          <a
            href={AUTHOR_SITE}
            target="_blank"
            rel="noopener"
            className="group inline-flex items-center gap-2 justify-self-start rounded-full bg-ink px-4 py-2 text-stone-200 hover:bg-stone-700 md:justify-self-end"
          >
            <span className="text-stone-400">feito por</span>
            <span className="font-semibold text-white group-hover:text-brass-400">diegovaz.tech</span>
          </a>
        </div>
      </footer>
      <ScrollRestoration />
    </div>
  );
}
