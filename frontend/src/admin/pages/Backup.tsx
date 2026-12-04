import { useState } from "react";
import { api, useBackups, type BackupList } from "../api";
import { AdminHeader, Button, Card, PageSkeleton } from "../components/ui";
import { ErrorState } from "../components/States";
import { useAction } from "../feedback";
import { dateTimeBR } from "../labels";
import { useTitle } from "../../format";

export function Backup() {
  useTitle("Backup");
  const { data, error, refetch } = useBackups();
  const [created, setCreated] = useState<string | null>(null);
  const create = useAction(() => api.post<{ created: string; message: string }>("/backup"), {
    invalidate: [["admin", "backups"]],
    onSuccess: (r) => setCreated(r.created),
  });
  const openFolder = useAction(() => api.post("/backup/open-folder"), { toast: false });

  if (error) return <ErrorState error={error} retry={refetch} />;
  if (!data) return <PageSkeleton />;
  return (
    <div className="max-w-3xl space-y-5">
      <AdminHeader title="Backup do banco" />
      <Card className="space-y-4 p-5">
        <p className="text-sm text-stone-700">
          Gera uma cópia completa do banco (vídeos, transcrições, análises, sugestões, catálogo e fotos) num único arquivo{" "}
          <code>.db</code> (SQLite), gravado na pasta <code className="break-all">{data.folder}</code> (fora do git).
        </p>
        <p className="text-xs text-stone-500">
          Banco: <code className="break-all">{data.database}</code>
        </p>
        {data.is_postgres ? (
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" busy={create.pending} onClick={() => create.run()}>
              {create.pending ? "Gerando…" : "Gerar backup"}
            </Button>
            <Button onClick={() => openFolder.run()}>Abrir a pasta</Button>
            {create.pending && <span className="text-sm text-stone-500">Pode levar alguns segundos (o banco é lido pelo Tailscale).</span>}
          </div>
        ) : (
          <p className="text-sm text-red-700">O backup só funciona com o PostgreSQL (DATABASE_URL no .env).</p>
        )}
        <BackupFiles files={data.backups} created={created} />
      </Card>

      <Card className="space-y-2 p-5">
        <h2 className="text-lg font-semibold">Restaurar a partir de um backup</h2>
        <p className="text-sm text-stone-700">
          A restauração <strong>apaga tudo</strong> no PostgreSQL do <code>DATABASE_URL</code> e recria a partir do arquivo. Por isso ela não
          tem botão: pare o worker e rode no terminal, na pasta do projeto:
        </p>
        <pre className="overflow-x-auto rounded-lg bg-ink p-3 text-sm text-stone-100">
          uv run python -m app.cli restore-backup backups\agbadolato-AAAA-MM-DD_HHMMSS.db
        </pre>
        <p className="text-xs text-stone-500">
          O comando pede confirmação, confere as contagens de cada tabela e refaz as permissões do usuário <code>catalog_reader</code> (app
          público).
        </p>
      </Card>
    </div>
  );
}

function BackupFiles({ files, created }: { files: BackupList["backups"]; created: string | null }) {
  if (!files.length) return <p className="text-sm text-stone-500">Nenhum backup na pasta ainda.</p>;
  return (
    <table className="w-full text-sm">
      <thead className="text-left text-xs text-stone-500">
        <tr>
          <th className="py-1 font-medium">Arquivo</th>
          <th className="py-1 font-medium">Gerado em</th>
          <th className="py-1 text-right font-medium">Tamanho</th>
        </tr>
      </thead>
      <tbody>
        {files.map((b) => (
          <tr key={b.name} className={`border-t border-stone-200 ${b.name === created ? "bg-emerald-50 font-medium" : ""}`}>
            <td className="py-1.5">
              <code>{b.name}</code>
            </td>
            <td className="py-1.5">{dateTimeBR(b.modified)}</td>
            <td className="py-1.5 text-right">{b.size_mb.toFixed(1)} MB</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
