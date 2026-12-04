import { useState, type FormEvent } from "react";
import type { CarFields } from "../api";
import { Button, Field, inputClass } from "./ui";

export const CAR_FORM_FIELDS = [
  ["make", "Marca"],
  ["model", "Modelo"],
  ["version", "Versão"],
  ["year", "Ano"],
  ["color", "Cor"],
  ["nickname", "Apelido"],
  ["plate", "Placa"],
  ["chassis", "Chassi"],
] as const;

type Values = Record<(typeof CAR_FORM_FIELDS)[number][0] | "notes", string>;

function toValues(initial: CarFields): Values {
  const v = {} as Values;
  for (const [k] of CAR_FORM_FIELDS) v[k] = initial[k] === null || initial[k] === undefined ? "" : String(initial[k]);
  v.notes = (initial.notes as string | null) ?? "";
  return v;
}

/** Formulário da ficha (novo carro e edição). O ano vazio ou inválido vira null. */
export function CarForm({ initial, submitLabel, busy, onSubmit }: { initial: CarFields; submitLabel: string; busy: boolean; onSubmit: (f: CarFields) => void }) {
  const [values, setValues] = useState<Values>(() => toValues(initial));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const out: CarFields = {};
    for (const [k, v] of Object.entries(values)) {
      const t = v.trim();
      out[k as keyof CarFields] = k === "year" ? (/^\d+$/.test(t) ? Number(t) : null) : t || null;
    }
    onSubmit(out);
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid grid-cols-2 gap-2">
        {CAR_FORM_FIELDS.map(([k, label]) => (
          <Field key={k} label={label}>
            <input className={inputClass} value={values[k]} inputMode={k === "year" ? "numeric" : undefined} onChange={(e) => setValues({ ...values, [k]: e.target.value })} />
          </Field>
        ))}
      </div>
      <Field label="Observações">
        <textarea className={inputClass} rows={3} value={values.notes} onChange={(e) => setValues({ ...values, notes: e.target.value })} />
      </Field>
      <Button type="submit" variant="primary" busy={busy}>
        {submitLabel}
      </Button>
    </form>
  );
}
