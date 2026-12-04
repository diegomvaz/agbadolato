import { createContext, useCallback, useContext, useRef, type MouseEvent, type ReactNode, type RefObject } from "react";
import { duration } from "../labels";

/**
 * Player do YouTube fixo na página (revisão). Os horários [mm:ss] levam o player até o trecho
 * pela API de iframe (postMessage), sem recarregar; Ctrl/⌘/Shift+clique abre no YouTube.
 * `SeekProvider` envolve a página; `PlayerFrame` fica onde o player deve aparecer.
 */

interface SeekApi {
  frame: RefObject<HTMLIFrameElement | null>;
  seek: (seconds: number) => void;
}
const SeekContext = createContext<SeekApi | null>(null);

export function SeekProvider({ children }: { children: ReactNode }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const seek = useCallback((seconds: number) => {
    const win = frame.current?.contentWindow;
    if (!win) return;
    const send = (func: string, args: unknown[] = []) => win.postMessage(JSON.stringify({ event: "command", func, args }), "*");
    send("seekTo", [seconds, true]);
    send("playVideo");
    frame.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, []);
  return <SeekContext.Provider value={{ frame, seek }}>{children}</SeekContext.Provider>;
}

export function PlayerFrame({ youtubeId, title }: { youtubeId: string; title: string }) {
  const ctx = useContext(SeekContext);
  return (
    <div className="overflow-hidden rounded-2xl bg-black shadow-sm ring-1 ring-stone-200">
      <iframe
        ref={ctx?.frame}
        className="aspect-video w-full"
        src={`https://www.youtube.com/embed/${youtubeId}?enablejsapi=1&rel=0`}
        title={title}
        allow="autoplay; encrypted-media; picture-in-picture"
        allowFullScreen
      />
    </div>
  );
}

/** Link "[mm:ss]" que leva o player até o segundo. */
export function SeekLink({ seconds, url, title }: { seconds: number; url: string; title?: string }) {
  const ctx = useContext(SeekContext);
  const onClick = (e: MouseEvent) => {
    if (!ctx || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    ctx.seek(seconds);
  };
  return (
    <a
      href={`${url}${url.includes("?") ? "&" : "?"}t=${seconds}s`}
      target="_blank"
      rel="noopener"
      onClick={onClick}
      title={title}
      className="font-mono text-xs text-brass-600 hover:underline"
    >
      [{duration(seconds)}]
    </a>
  );
}
