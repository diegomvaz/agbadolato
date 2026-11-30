import { createContext, useCallback, useContext, useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { formatTime } from "../format";

/**
 * Player do YouTube embutido (youtube-nocookie, sem cookies até o vídeo tocar), aberto sobre a página.
 * Qualquer link "Assistir" usa `usePlayer().open(...)`; Ctrl/⌘+clique ou botão do meio abrem no YouTube.
 */

export interface PlayRequest {
  youtubeId: string;
  title: string;
  start: number; // segundos
  url: string; // link do YouTube, para "abrir no YouTube"
}

interface PlayerApi {
  open: (req: PlayRequest) => void;
  /** onClick para um <a href={youtube}>: toca aqui, mas deixa Ctrl/⌘/Shift/botão do meio abrirem o link */
  onLinkClick: (req: PlayRequest) => (e: MouseEvent) => void;
}

const PlayerContext = createContext<PlayerApi | null>(null);

export function usePlayer(): PlayerApi {
  const ctx = useContext(PlayerContext);
  if (!ctx) throw new Error("usePlayer fora do PlayerProvider");
  return ctx;
}

export function PlayerProvider({ children }: { children: ReactNode }) {
  const [current, setCurrent] = useState<PlayRequest | null>(null);
  const open = useCallback((req: PlayRequest) => setCurrent(req), []);
  const onLinkClick = useCallback(
    (req: PlayRequest) => (e: MouseEvent) => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
      e.preventDefault();
      setCurrent(req);
    },
    [],
  );

  useEffect(() => {
    if (!current) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setCurrent(null);
    document.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
    };
  }, [current]);

  return (
    <PlayerContext.Provider value={{ open, onLinkClick }}>
      {children}
      {current && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-ink/80 p-3 backdrop-blur-sm sm:p-8"
          onClick={() => setCurrent(null)}
          role="dialog"
          aria-modal="true"
          aria-label={`Vídeo: ${current.title}`}
        >
          <div className="w-full max-w-5xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-2 flex items-start gap-3 text-white">
              <div className="min-w-0 flex-1">
                <p className="line-clamp-1 font-medium">{current.title}</p>
                <p className="text-sm text-stone-400">a partir de {formatTime(current.start)}</p>
              </div>
              <a href={current.url} target="_blank" rel="noopener" className="shrink-0 rounded-full px-3 py-1.5 text-sm text-stone-300 ring-1 ring-white/20 hover:bg-white/10">
                Abrir no YouTube ↗
              </a>
              <button
                onClick={() => setCurrent(null)}
                className="shrink-0 rounded-full bg-white/10 px-3 py-1.5 text-sm font-medium hover:bg-white/20"
                aria-label="Fechar o vídeo"
                autoFocus
              >
                ✕ Fechar
              </button>
            </div>
            <div className="aspect-video overflow-hidden rounded-xl bg-black shadow-2xl">
              <iframe
                key={`${current.youtubeId}-${current.start}`}
                src={`https://www.youtube-nocookie.com/embed/${current.youtubeId}?start=${current.start}&autoplay=1&rel=0`}
                title={current.title}
                className="h-full w-full"
                allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
                allowFullScreen
              />
            </div>
          </div>
        </div>
      )}
    </PlayerContext.Provider>
  );
}

/** Pedido de reprodução a partir de um evento da linha do tempo. */
export function playFromEvent(e: { link: string; timestamp_s: number; video: { youtube_id: string; title: string } }): PlayRequest {
  return { youtubeId: e.video.youtube_id, title: e.video.title, start: e.timestamp_s, url: e.link };
}
