import { useEffect, useState } from "react";
import type { CarCard } from "../../api";
import { CarImage, StatusBadge } from "../../components/ui";
import { plural } from "../../format";
import { useAdminCars } from "../api";
import { Button, inputClass } from "./ui";

/** Diálogo para escolher outro carro (mover evento ou alias). Busca por marca, modelo, apelido ou alias. */
export function CarPicker({
  title,
  description,
  excludeId,
  onPick,
  onClose,
}: {
  title: string;
  description?: string;
  excludeId: number;
  onPick: (car: CarCard) => void;
  onClose: () => void;
}) {
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 300);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  const { data, isFetching } = useAdminCars({ q: debounced });
  const cars = (data ?? []).filter((c) => c.id !== excludeId).slice(0, 30);

  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center bg-ink/60 p-4 pt-[10vh] backdrop-blur-sm" role="dialog" aria-modal="true" onClick={onClose}>
      <div className="flex max-h-[75vh] w-full max-w-lg flex-col rounded-2xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="space-y-2 border-b border-stone-200 p-4">
          <h2 className="text-lg font-semibold">{title}</h2>
          {description && <p className="line-clamp-3 text-sm text-stone-600">{description}</p>}
          <input autoFocus type="search" className={inputClass} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar o carro de destino (marca, modelo, cor, alias…)" />
        </div>
        <ul className={`flex-1 divide-y divide-stone-100 overflow-y-auto ${isFetching ? "opacity-70" : ""}`}>
          {cars.map((c) => (
            <li key={c.id}>
              <button onClick={() => onPick(c)} className="flex w-full items-center gap-3 px-4 py-2 text-left hover:bg-brass-400/10">
                <CarImage src={c.image} alt="" className="aspect-video w-16 shrink-0 rounded" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">
                    {c.name} <span className="font-normal text-stone-400">#{c.id}</span>
                  </span>
                  <span className="flex flex-wrap items-center gap-2 text-xs text-stone-500">
                    <StatusBadge status={c.status} />
                    {c.warehouse && <span>📍 {c.warehouse.name}</span>}
                    {plural(c.events, "evento", "eventos")}
                  </span>
                </span>
              </button>
            </li>
          ))}
          {data && !cars.length && <li className="p-4 text-center text-sm text-stone-500">Nenhum carro encontrado.</li>}
        </ul>
        <div className="flex justify-end border-t border-stone-200 p-3">
          <Button onClick={onClose}>Cancelar</Button>
        </div>
      </div>
    </div>
  );
}
