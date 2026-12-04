import { Link } from "react-router";
import { NotFoundError } from "../../api";
import { buttonClass } from "./ui";

export function AdminNotFound() {
  return (
    <div className="py-20 text-center">
      <p className="text-6xl">🛞</p>
      <h1 className="mt-4 text-3xl font-bold">Nada por aqui</h1>
      <p className="mt-2 text-stone-600">Esta página não existe ou o item foi removido.</p>
      <Link to="/" className={`${buttonClass("primary")} mt-6`}>
        Voltar aos vídeos
      </Link>
    </div>
  );
}

/** Erro de carregamento (404 vira "Nada por aqui"). */
export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  if (error instanceof NotFoundError) return <AdminNotFound />;
  return (
    <div className="py-16 text-center">
      <p className="text-lg font-medium">Não foi possível carregar.</p>
      <p className="mt-1 text-sm text-stone-500">{error instanceof Error ? error.message : String(error)}</p>
      {retry && (
        <button onClick={retry} className={`${buttonClass("primary")} mt-4`}>
          Tentar de novo
        </button>
      )}
    </div>
  );
}
