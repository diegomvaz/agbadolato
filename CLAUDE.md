# CLAUDE.md — Catálogo da Coleção AG Badolato

Este arquivo orienta o Claude (e qualquer desenvolvedor) sobre a intenção, a arquitetura e as regras do projeto.

## Intenção do projeto

**Alexandre Badolato** mantém o canal **https://www.youtube.com/agbadolato**, com vlogs sobre o dia a dia de colecionador de carros antigos:
mecânica, restauração, manutenção, documentação, funcionários e os galpões onde a coleção fica guardada.

A coleção é grande. Há carros restaurados, originais, em fila de restauração e parados aguardando documentação.
Cada vídeo comenta de 5 a 10 carros e traz a atualização de cada um. Com tantos carros, é difícil acompanhar a situação de cada um.

**Objetivo:** consolidar automaticamente tudo o que é dito nos vídeos em um **catálogo de carros**:
- uma **galeria/tabela** com todos os carros da coleção;
- uma **ficha por carro** com características básicas (marca, modelo, ano, cor, status, galpão…);
- uma **linha do tempo de atualizações** por carro (manutenções, problemas, trocas de peça, mudança de galpão, documentação), cada uma ligada ao vídeo e ao **momento exato** em que foi citada.

## Fases

### Fase 1 — Coleta e transcrição (concluída)
1. Ler o canal no YouTube e listar os vídeos (metadados, sem baixar).
2. Na interface, **selecionar** os vídeos que serão analisados.
3. **Baixar** o vídeo selecionado e salvar em disco.
4. **Transcrever** o áudio (português) com timestamps e salvar em disco e no banco.
5. Visualizar a transcrição com timestamps clicáveis (link para `youtube.com/watch?v=<id>&t=<s>`).

### Fase 2 — Catálogo com IA (concluída; ver [docs/SPEC-FASE2.md](docs/SPEC-FASE2.md))
1. Enviar cada transcrição ao Claude (`claude-opus-5-5`), junto com o **catálogo atual** (carros + aliases + carros novos ainda pendentes).
2. O Claude devolve um JSON estruturado com as menções: carro existente (por id) ou proposta de carro novo, eventos e mudanças de status/galpão.
3. As sugestões vão para uma **fila de revisão humana por vídeo** (aprovar / editar / vincular / mesclar) antes de entrar no catálogo.
4. Telas de galeria, tabela, ficha do carro com linha do tempo, galpões e pessoas.

**A data do vídeo define a história.** Cada evento recebe a data de publicação do vídeo (`event_date`), e os vídeos podem ser analisados em qualquer ordem.
O status e o galpão de um carro são **derivados** (`catalog.recompute_car_state`) do evento aprovado mais recente por `(event_date, timestamp_s)`, nunca da última análise.

## Stack

| Camada | Tecnologia |
|---|---|
| Linguagem / ambiente | Python 3.12 + `uv` |
| Web (admin) | API JSON `/api/admin` (FastAPI, `routes/admin/` + `admin_schemas.py`) + React em `frontend/src/admin` (mesmo projeto e tema do público), compilado com `npm run build:admin` e servido pelo próprio FastAPI |
| Web (público) | API JSON `/api` (FastAPI, `routes/api.py` + `schemas.py`) + frontend em `frontend/`: Vite 6 + React 19 + TypeScript, React Router 7, TanStack Query, Tailwind 4, servido por nginx |
| Banco | PostgreSQL 17 + SQLModel (`DATABASE_URL`). Produção: na VPS (Coolify), acessado do PC pelo Tailscale. Sem `DATABASE_URL`, cai no SQLite antigo (`data/app.db`) |
| Deploy | Coolify, `docker-compose.coolify.yml`: `db` + `api` + `frontend`. O admin roda nativo no PC com `uv run`. Backup manual pelo admin (menu Backup → arquivo `.db` SQLite em `backups/`, fora do git; `cli restore-backup` para restaurar) |
| YouTube | `yt-dlp` (listagem com `--flat-playlist` e download) |
| Áudio | `ffmpeg` |
| Transcrição | `faster-whisper` `large-v3-turbo` + `int8_float16` (GTX 1650, 4 GB), `device="cuda"`, `language="pt"`, VAD ligado, timestamps por palavra |
| IA (Fase 2) | API do Claude (SDK `anthropic`), `claude-opus-5-5`, effort `medium` (~US$ 0,29 por vídeo de 30 min), saída estruturada (JSON schema), prompt caching |

Jobs rodam em um **worker em background com fila**, com duas pistas de **um job por vez** cada: mídia (`sync`, `download`, `transcribe`, que usam a GPU única) e IA (`analyze` e `summarize`, que só chamam a API).

### Admin × público

O mesmo código roda de dois jeitos, sobre o **mesmo banco PostgreSQL**:
- **Admin** (PC, `PUBLIC_MODE=false`): tudo, inclusive worker, revisão, edição e escolha de fotos. Só ele grava no banco.
- **Público** = container `api` (`PUBLIC_MODE=true`, só a API JSON `/api`, somente leitura) + container `frontend`
  (nginx com o build do React, que encaminha `/api` para o `api`: mesma origem, sem CORS). A API não cria tabelas
  e conecta como `catalog_reader`, que só tem `SELECT` nas tabelas do catálogo (`migrate.PUBLIC_TABLES`). A imagem
  da API não instala o grupo `admin` do `pyproject.toml` (yt-dlp, faster-whisper, anthropic).
- As consultas de exibição (busca, cartões, linha do tempo) ficam em `services/catalog_views.py` e servem a API
  pública (`routes/api.py`), que o admin também usa para ler o catálogo. Os tipos em `frontend/src/api.ts` espelham `app/schemas.py`.
- O admin tem a própria API, `/api/admin` (`routes/admin/`: vídeos, fila, revisão, catálogo, backup), registrada **só com
  `PUBLIC_MODE=false`**: é ali que ficam todas as escritas. As consultas dela ficam em `services/admin_views.py` e
  `services/review_views.py`; os tipos em `frontend/src/admin/api.ts` espelham `app/admin_schemas.py`. Conflitos
  (`ReviewError`, vídeo de membros, sem áudio…) voltam como `409 {"detail": "<mensagem>"}`, mostrada num aviso na tela.
- O painel admin é React (`frontend/admin.html` → `src/admin/`), no mesmo projeto Vite do público: reaproveita tipos,
  `format.ts`, componentes (os links passam pelo `LinksProvider` de `src/links.tsx`) e o tema. O FastAPI do admin serve
  `frontend/dist-admin` (gerado por `npm run build:admin`) e devolve o `admin.html` para qualquer rota fora de `/api`.
  As URLs são as de antes: `/`, `/videos/<id>`, `/jobs`, `/review`, `/review/<id>`, `/cars`, `/warehouses`, `/people`, `/backup`.
- A foto principal fica no banco (`CarPhoto`, servida em `/api/cars/<id>/photo`), porque o app público não tem os vídeos.
  Caminhos de arquivos gravados no banco são **relativos a `MEDIA_DIR`** (`paths.relative_to_media` / `paths.from_media`).
- Frontend em dev: `cd frontend && npm run dev` (público, http://localhost:5173) ou `npm run dev:admin` (admin, http://localhost:5174),
  os dois com proxy de `/api` para o admin em `127.0.0.1:8000`. Depois de mudar o admin, `npm run build:admin` para o `uv run` servir a versão nova.

## Estrutura de pastas

```
agbadolato/
  CLAUDE.md, README.md, pyproject.toml, .env.example, .gitignore
  Dockerfile, .dockerignore                        # imagem da API pública
  docker-compose.yml                               # local: db + api + frontend (http://127.0.0.1:8080)
  docker-compose.coolify.yml                       # produção (Coolify): db + api + frontend
  frontend/             # React (Vite): público (index.html, src/pages/) e admin (admin.html, src/admin/); Dockerfile + nginx.conf só do público
  logo.png, logo2.jpg   # logos do canal (podem ir para assets/)
  app/
    main.py             # FastAPI: create_app() inclui os routers conforme PUBLIC_MODE
    routes/             # api.py (JSON público, somente leitura) e admin/ (JSON do admin: videos, jobs, review, catalog, backup)
    schemas.py          # modelos de resposta da API pública
    admin_schemas.py    # modelos de entrada e saída da API do admin
    labels.py           # rótulos pt-BR de status e tipos de evento (API pública)
    migrate.py          # SQLite -> PostgreSQL e usuário só de leitura
    backup.py           # backup do PostgreSQL num SQLite e restauração (reusa migrate)
    config.py           # settings lidas do .env
    db.py, models.py
    jobs.py             # enqueue / cancel / retry / pipeline / passos (run_step)
    services/           # paths, youtube, downloader, transcriber, checks, claude, extractor, catalog, catalog_views,
                        # admin_views, review_views, frames, summarizer
    worker.py           # fila de jobs (processo separado, pistas de mídia e de IA)
    cli.py              # Typer: init-db, doctor, sync, download, transcribe, analyze, summarize, apply-corrections, worker,
                        #        merge-warehouses, release-media, migrate-to-postgres, backup, restore-backup,
                        #        create-readonly-user
  tests/                # pytest da API do admin (só rodam com TEST_DATABASE_URL, num banco de teste)
  corrections.txt       # correções aplicadas às transcrições (Dato -> Dart…)
  data/app.db           # SQLite antigo, origem da migração (fora do git)
  docs/SPEC-FASE1.md, docs/SPEC-FASE2.md
```

### Armazenamento de mídia

A mídia fica em `MEDIA_DIR` (definido no `.env`). **Ele deve ficar fora do OneDrive**, porque os vídeos ocupam muitos GB.
Hoje `MEDIA_DIR` aponta para a própria pasta do projeto (`C:\Users\marti\Documents\agbadolato`), que não é sincronizada; as pastas `videos/` e `cars/` estão no `.gitignore`.

```
<MEDIA_DIR>/videos/<youtube_id>/
  metadata.json     # info do yt-dlp
  video.mp4         # até 720p — apagado ao aprovar a revisão
  audio.m4a         # apagado ao aprovar a revisão
  transcript.json   # [{start, end, text}, ...]
  transcript.txt
  transcript.srt
  analysis.json     # resposta do Claude + usage + custo (gravada assim que chega)
  frames/<youtube_id>_<t>.jpg   # frames dos eventos (candidatos à foto principal), guardados ao aprovar
<MEDIA_DIR>/cars/<car_id>/frames/<youtube_id>_<t>.jpg   # cache antigo de frames por carro (ainda lido)
```

**O vídeo só fica no disco até a revisão.** Ao aprovar um vídeo, `frames.release_video_media` (em segundo plano)
extrai os frames de todos os eventos (no momento da citação, +2 s e +5 s) e apaga `video.mp4` e `audio.m4a`; se algum
frame falhar, o vídeo é mantido. Para vídeos já revisados que ainda estejam no disco: `uv run python -m app.cli release-media`.
Retranscrever um vídeo revisado exige baixá-lo de novo.

## Modelo de dados

**Fase 1**
- `Video`: youtube_id, título, data de publicação, duração, thumbnail, url, **status**, erro, `members_only`
- `Transcript`: video_id, modelo, idioma, tempo de processamento, caminhos dos arquivos, texto
- `TranscriptSegment`: transcript_id, idx, start, end, text
- `Job`: tipo (`sync` | `download` | `transcribe` | `analyze`), video_id, status, progresso, erro, timestamps
- `WorkerHeartbeat`: último sinal do worker (para a interface saber se ele está rodando)

Status do vídeo: `discovered → selected → downloading → downloaded → transcribing → transcribed → analyzing → analyzed → reviewed`, além de `error`.

**Fase 2** (detalhes em [docs/SPEC-FASE2.md](docs/SPEC-FASE2.md), seção 3)
- `Car`: marca, modelo, versão, ano, cor, apelido, placa/chassi (se citados), foto principal; `status`, `warehouse_id` e `state_as_of` são **derivados** dos eventos
- `CarPhoto`: a foto principal escolhida (JPEG no banco, servida em `/api/cars/<id>/photo`); `Car.cover_photo` guarda só de qual frame ela veio
- `CarAlias`: formas como o Alexandre se refere ao carro ("o Opala preto", "o Galaxie do vovô")
- `Warehouse`: **local** onde o carro está — galpão, o sítio/museu da coleção (que tem galpões dentro), garagem, oficina própria ou de terceiros (na interface: "Locais")
- `Person`: funcionário, mecânico, despachante…
- `CarEvent`: car_id, video_id, **event_date (data do vídeo)**, timestamp (s), tipo, descrição, **citação literal**, confiança, novo status/galpão; `CarEventPerson` liga pessoas aos eventos
- `Analysis`: uma por execução do Claude (modelo, versão do prompt, tokens, custo)
- `Suggestion`: cada item proposto pela IA aguardando revisão; um carro novo pendente existe só aqui (`pending:N`) até ser aprovado
- `CarSummary`: o resumo do carro (uma crônica curta), escrito pelo Claude a partir dos eventos aprovados; detalhes em "Resumo do carro"
- As tabelas do catálogo guardam **só o que foi aprovado**

### Glossário

**Status do carro**
- `original`: original, sem restauração
- `restored`: restaurado
- `in_restoration`: em restauração
- `restoration_queue`: fila de restauração
- `awaiting_documents`: aguardando documentação
- `stopped`: parado
- `for_sale`: à venda
- `sold`: vendido
- `unknown`: desconhecido

**Tipo de evento**
- `maintenance`: manutenção
- `restoration`: restauração
- `problem`: problema/defeito
- `part_replacement`: troca de peça
- `warehouse_move`: mudança de galpão
- `documentation`: documentação
- `acquisition`: compra/chegada
- `sale`: venda/saída
- `note`: observação geral

### Resumo do carro

Cada carro tem um resumo (`CarSummary`, `services/summarizer.py`): uma crônica curta que conta a história do carro, com
curiosidades e como ele está hoje. Aparece no site público abaixo da ficha, com o selo "gerado por IA".
- **Sempre refeito do zero** com a ficha e todos os eventos aprovados, em ordem de data (os vídeos são revisados fora
  de ordem, então remendar o resumo anterior contaria a história errada). Usa o `claude-opus-5-5`, effort `low`, ~US$ 0,01 por carro.
- **Publicado direto**, sem fila de revisão: só usa dados que já foram aprovados.
- **Desatualizado** = o hash da entrada (ficha + eventos) mudou desde a geração (`CarSummary.source_hash`). Nada precisa
  marcar o resumo: aprovar um vídeo, mover ou apagar evento, mesclar carros ou editar a ficha já o deixa desatualizado.
  O título do vídeo fica fora do hash (o sync o atualiza quando muda no YouTube). Um carro que ficou sem eventos
  tem o resumo gerado removido no próximo lote.
- **Sob demanda**: a lista de carros do admin mostra os pendentes e o botão "Atualizar resumos" (job `summarize`, na
  pista de IA); a página do carro tem "Gerar de novo" e "Editar". Pela CLI: `summarize [--car N] [--dry-run]`.
- **Editado à mão** (`edited`): fica travado, a geração em lote não o sobrescreve (só "Gerar de novo" no carro).
- Mudou o prompt (`summarizer.SYSTEM_PROMPT`)? Aumente `PROMPT_VERSION`. Os resumos antigos não ficam desatualizados
  sozinhos; para refazê-los, use `--car` ou apague-os.

## Convenções

- **Código, nomes de tabelas, campos e enums em inglês**. **Interface e textos para o usuário em português (pt-BR).**
- Configuração via `.env`, com `.env.example` versionado. Nunca versionar mídia, `data/`, `.env` ou chaves de API.
- Caminhos sempre via `pathlib`, porque o ambiente é **Windows**.
- Os serviços (`services/`) não dependem da camada web e devem poder rodar via CLI para depuração.
- Todo processamento deve ser **idempotente**: se o arquivo já existe, o passo é pulado; reprocessar exige um pedido explícito.

## Regras para a IA (Fase 2)

1. **Nunca** gravar carro ou evento no catálogo sem passar pela fila de revisão.
2. Todo evento guarda **video_id + timestamp + citação literal** da transcrição. Sem citação não há evento.
3. Na dúvida entre "carro existente" e "carro novo", **sugerir vínculo com baixa confiança** em vez de criar uma duplicata.
4. Não inventar dados: um campo que não foi citado fica vazio (ano, cor, placa etc.).
5. Registrar o modelo usado, os tokens consumidos e o custo de cada análise.

## Pontos de atenção

- Os vídeos são baixados **apenas para uso pessoal e de análise**. O catálogo não republica conteúdo e sempre aponta para o vídeo original.
- O `yt-dlp` precisa ser mantido atualizado. Se o YouTube bloquear, pode ser necessário usar `--cookies-from-browser`.
- Parte dos vídeos é **exclusiva para membros** do canal (pago). O sync marca `Video.members_only` pela `availability`
  (`subscriber_only`) da listagem, e o download que falha com "Seja membro do canal" também marca e volta o vídeo a
  "descoberto". Esses vídeos não entram na fila, a menos que `YTDLP_COOKIES_BROWSER` aponte para uma conta de membro.
- O `faster-whisper` com CUDA exige cuDNN e cuBLAS compatíveis.
- O `ffmpeg` precisa estar no PATH.

## Próximo passo

A Fase 1 está implementada conforme [docs/SPEC-FASE1.md](docs/SPEC-FASE1.md) (veja a seção "Decisões da implementação" no fim da spec).
A Fase 2 está implementada conforme [docs/SPEC-FASE2.md](docs/SPEC-FASE2.md) (veja "Decisões da implementação" no fim da spec).
As specs registram o desenho original. O que mudou depois (PostgreSQL, app público, admin em React, vídeo apagado após a revisão)
está resumido na seção "Mudanças posteriores" de cada uma, e este arquivo descreve o estado atual.
Próximo passo: rodar em volume (processar e revisar lotes de vídeos, do mais antigo ao mais novo), acompanhar o custo médio
por vídeo na tela Revisão e ajustar o prompt (`extractor.SYSTEM_PROMPT`, aumentando `PROMPT_VERSION`) conforme os erros da revisão.

## Armadilhas conhecidas

- O YouTube traduz os títulos automaticamente para o inglês; o yt-dlp roda com `extractor_args youtube:lang=pt`.
  Só que o `approximate_date` (data na listagem) só entende inglês ("2 days ago"); por isso o sync lê cada aba
  duas vezes: em português pelos títulos e em inglês pelas datas (`youtube.fetch_channel_entries`).
- O faster-whisper 1.2 não funciona com o PyAV 15+ (`metadata_errors`); por isso o áudio é decodificado com o `ffmpeg` e entregue como array (`transcriber.load_audio`).
- O Whisper erra nomes de carros ("Dato" em vez de "Dart"). Há duas defesas: o `WHISPER_INITIAL_PROMPT` no `.env` e o `corrections.txt` (linhas `errado -> certo`, aplicadas a cada trecho).
- O SQLModel exige `NaiveDatetime` para datas sem fuso; todas as datas são em horário local.
- As DLLs do CUDA vêm dos pacotes `nvidia-cublas-cu12`/`nvidia-cudnn-cu12` e são registradas em `transcriber._add_cuda_dll_dirs()`.
- No Windows, `DATABASE_URL` com `localhost` demora ~130 s para conectar (tenta IPv6 `::1` antes); use `127.0.0.1`.
- Sem Alembic: `init_db()` (`create_all`) só cria tabelas novas. Uma coluna nova numa tabela existente exige `ALTER TABLE` à mão no PostgreSQL.
  Um valor novo num enum (os enums são tipos nativos do PostgreSQL) é acrescentado pelo próprio `init_db()` (`db._add_enum_values`).
- Tabela nova lida pelo app público: incluir em `migrate.PUBLIC_TABLES` e rodar `cli create-readonly-user` no banco de
  produção, **antes** de publicar a API nova (sem o `GRANT`, a consulta falha e a página quebra).
- O admin em `fastapi dev` recarrega a cada arquivo salvo e roda o `init_db()`: um modelo salvo pela metade pode criar
  uma tabela incompleta no banco de produção.
- `Suggestion.target_suggestion_id` pode apontar para ids maiores; por isso a migração desliga as FKs (`session_replication_role = replica`) e confere a integridade no fim.
