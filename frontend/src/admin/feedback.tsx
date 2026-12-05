import { useMutation, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { Message } from "./api";

/**
 * Avisos (toasts) e confirmações do admin, no lugar do #flash e do hx-confirm do HTMX.
 * `useAction` junta os dois com o React Query: roda a chamada, mostra a mensagem e recarrega as consultas.
 */

type Kind = "ok" | "error";
interface Toast {
  id: number;
  kind: Kind;
  text: string;
}
interface ConfirmRequest {
  text: string;
  confirmLabel: string;
  danger: boolean;
  resolve: (ok: boolean) => void;
}

interface FeedbackApi {
  toast: (text: string, kind?: Kind) => void;
  confirm: (text: string, opts?: { confirmLabel?: string; danger?: boolean }) => Promise<boolean>;
}

const FeedbackContext = createContext<FeedbackApi | null>(null);

export function useFeedback(): FeedbackApi {
  const ctx = useContext(FeedbackContext);
  if (!ctx) throw new Error("useFeedback fora do FeedbackProvider");
  return ctx;
}

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [pending, setPending] = useState<ConfirmRequest | null>(null);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => setToasts((ts) => ts.filter((t) => t.id !== id)), []);
  const toast = useCallback(
    (text: string, kind: Kind = "ok") => {
      const id = nextId.current++;
      setToasts((ts) => [...ts.slice(-3), { id, kind, text }]);
      setTimeout(() => dismiss(id), kind === "error" ? 10000 : 6000);
    },
    [dismiss],
  );
  const confirm = useCallback(
    (text: string, opts: { confirmLabel?: string; danger?: boolean } = {}) =>
      new Promise<boolean>((resolve) =>
        setPending({ text, confirmLabel: opts.confirmLabel ?? "Confirmar", danger: opts.danger ?? false, resolve }),
      ),
    [],
  );
  const answer = useCallback(
    (ok: boolean) => {
      pending?.resolve(ok);
      setPending(null);
    },
    [pending],
  );
  useEffect(() => {
    if (!pending) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && answer(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [pending, answer]);

  return (
    <FeedbackContext.Provider value={{ toast, confirm }}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[min(28rem,calc(100vw-2rem))] flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`pointer-events-auto flex items-start gap-3 rounded-xl px-4 py-3 text-sm shadow-lg ring-1 ${
              t.kind === "error" ? "bg-red-50 text-red-900 ring-red-200" : "bg-ink text-stone-100 ring-white/10"
            }`}
          >
            <span className="flex-1 whitespace-pre-line">{t.text}</span>
            <button onClick={() => dismiss(t.id)} className="opacity-60 hover:opacity-100" aria-label="Fechar">
              ✕
            </button>
          </div>
        ))}
      </div>
      {pending && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/60 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" onClick={() => answer(false)}>
          <div className="w-full max-w-md rounded-2xl bg-white p-5 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <p className="whitespace-pre-line text-stone-800">{pending.text}</p>
            <div className="mt-5 flex justify-end gap-2">
              <button onClick={() => answer(false)} className="rounded-full px-4 py-2 text-sm font-medium text-stone-700 ring-1 ring-stone-300 hover:bg-stone-50">
                Cancelar
              </button>
              <button
                autoFocus
                onClick={() => answer(true)}
                className={`rounded-full px-4 py-2 text-sm font-medium text-white ${pending.danger ? "bg-red-600 hover:bg-red-500" : "bg-ink hover:bg-stone-700"}`}
              >
                {pending.confirmLabel}
              </button>
            </div>
          </div>
        </div>
      )}
    </FeedbackContext.Provider>
  );
}

interface ActionOptions<R> {
  /** Consultas recarregadas depois do sucesso (prefixos de queryKey). */
  invalidate?: QueryKey[];
  /** Mostrar a `message` da resposta (padrão: sim). */
  toast?: boolean;
  /** Esperar as consultas recarregarem antes do aviso e do onSuccess (padrão: sim). Com false, a recarga
   *  fica em segundo plano: útil quando o onSuccess sai da página (ex.: aprovar e ir para o próximo vídeo). */
  waitRefresh?: boolean;
  /** Pergunta antes de rodar. */
  confirm?: string | { text: string; confirmLabel?: string; danger?: boolean };
  onSuccess?: (result: R) => void;
}

/** Ação de escrita: confirmação opcional, chamada, aviso de sucesso/erro e recarga das consultas. */
export function useAction<V = void, R = Message>(fn: (vars: V) => Promise<R>, opts: ActionOptions<R> = {}) {
  const qc = useQueryClient();
  const { toast, confirm } = useFeedback();
  const mutation = useMutation({
    mutationFn: fn,
    onSuccess: async (result) => {
      const refresh = Promise.all((opts.invalidate ?? []).map((queryKey) => qc.invalidateQueries({ queryKey })));
      if (opts.waitRefresh !== false) await refresh;
      const message = (result as Partial<Message> | undefined)?.message;
      if (opts.toast !== false && message) toast(message);
      opts.onSuccess?.(result);
    },
    onError: (e) => toast(e instanceof Error ? e.message : String(e), "error"),
  });
  const run = async (vars: V) => {
    if (opts.confirm) {
      const c = typeof opts.confirm === "string" ? { text: opts.confirm } : opts.confirm;
      if (!(await confirm(c.text, c))) return;
    }
    mutation.mutate(vars);
  };
  return { run, pending: mutation.isPending };
}
