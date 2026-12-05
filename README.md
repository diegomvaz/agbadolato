# Catálogo da Coleção AG Badolato

Sistema local para organizar o catálogo da coleção de carros antigos de **Alexandre Badolato**,
a partir dos vídeos do canal **[youtube.com/agbadolato](https://www.youtube.com/agbadolato)**.

![logo](logo.png)

## O que é

Nos vlogs, o Alexandre mostra o dia a dia da coleção: mecânica, restauração, manutenção, documentação,
funcionários e galpões. Cada vídeo traz atualizações de vários carros. Este sistema:

1. lista os vídeos do canal e permite **selecionar** quais analisar;
2. **baixa** os vídeos e **transcreve** o áudio localmente (Whisper na GPU);
3. *(Fase 2)* usa IA para identificar os carros citados e montar um **catálogo** com a ficha de cada carro e a
   **linha do tempo** das atualizações, com link para o momento exato do vídeo.

## Roadmap

- [x] **Fase 1 — Coleta e transcrição** ([especificação](docs/SPEC-FASE1.md))
  - [x] Sincronizar a lista de vídeos do canal
  - [x] Tela de seleção de vídeos
  - [x] Download (yt-dlp) e extração de áudio (ffmpeg)
  - [x] Transcrição com faster-whisper (pt, com timestamps)
  - [x] Visualização da transcrição
- [x] **Fase 2 — Catálogo com IA** ([especificação](docs/SPEC-FASE2.md))
  - [x] Extração de carros e eventos com o Claude
  - [x] Fila de revisão (aprovar / editar / mesclar)
  - [x] Galeria, tabela e ficha do carro com linha do tempo
  - [x] Galpões e funcionários
  - [x] Foto principal a partir de frames do vídeo
  - [x] Resumo de cada carro escrito pelo Claude

## Stack

Python 3.12 · uv · FastAPI · React + Vite + TypeScript (admin e público) · PostgreSQL/SQLModel · Docker Compose · Coolify · yt-dlp · ffmpeg · faster-whisper (CUDA) · API do Claude

## Dois apps, um banco

| | Onde roda | O que faz |
|---|---|---|
| **Admin** | no PC, com `uv run` (precisa da GPU, do ffmpeg e dos vídeos); telas em React (`frontend/src/admin`) | tudo: sincronizar, baixar, transcrever, analisar, revisar, editar, escolher fotos |
| **Público** | VPS (Coolify): `frontend` (React + nginx) e `api` (FastAPI, `PUBLIC_MODE=true`) | só consulta: início, carros, ficha com linha do tempo, locais e pessoas |

Os dois usam o mesmo PostgreSQL, que fica na VPS (o PC chega nele pelo Tailscale). A API pública conecta com o
usuário `catalog_reader`, que só lê as tabelas do catálogo. A foto principal de cada carro fica no banco
(`CarPhoto`), porque o app público não tem os vídeos.

## Frontend (React)

```bash
cd frontend
npm install
npm run dev          # site público em http://localhost:5173 — /api vai para o admin em 127.0.0.1:8000
npm run dev:admin    # painel admin em http://localhost:5174, com recarga automática (mesmo proxy de /api)
npm run build        # checagem de tipos + build do site público em dist/ (é o que vai para o nginx)
npm run build:admin  # checagem de tipos + build do admin em dist-admin/ (servido pelo FastAPI do admin)
```

O mesmo projeto tem dois apps: `index.html` → `src/main.tsx` (público) e `admin.html` → `src/admin/main.tsx` (admin).
O admin reaproveita os tipos, os componentes e o tema do público; o build público não inclui o código do admin.

Para usar outro backend no dev: `API_URL=http://127.0.0.1:8001 npm run dev`.

## Pré-requisitos (Windows)

- [uv](https://docs.astral.sh/uv/): `winget install astral-sh.uv` (o uv instala o Python 3.12 sozinho)
- ffmpeg no PATH: `winget install Gyan.FFmpeg`
- GPU NVIDIA com driver que suporte **CUDA 12** (versão 525 ou mais nova). As DLLs do cuBLAS e do cuDNN vêm pelo `uv sync`.
  Sem GPU, use `WHISPER_DEVICE=cpu` e `WHISPER_COMPUTE_TYPE=int8` (fica bem mais lento).
- *(Fase 2)* chave da API da Anthropic
- Docker Desktop (backend WSL2), para o PostgreSQL e o app público

## Configuração

Crie um `.env` a partir do `.env.example`. A variável principal é `MEDIA_DIR`, a pasta onde ficam vídeos, áudios e transcrições (em `<MEDIA_DIR>\videos\<youtube_id>\`).

> ⚠️ Não use uma pasta sincronizada pelo OneDrive para `MEDIA_DIR`: os vídeos ocupam muitos GB.

O banco é o `DATABASE_URL` (use `127.0.0.1`, não `localhost`: no Windows, `localhost` tenta IPv6 antes e a conexão
demora uns 2 minutos). `POSTGRES_PASSWORD` e `CATALOG_READER_PASSWORD` são lidas pelo `docker compose`.
Sem `DATABASE_URL`, o app usa o SQLite antigo de `DB_PATH`.

## Banco e app público (Docker, local)

```bash
docker compose up -d db                                     # PostgreSQL em 127.0.0.1:5432
uv run python -m app.cli migrate-to-postgres                # só uma vez: copia data/app.db e as fotos de cars/
uv run python -m app.cli create-readonly-user               # usuário catalog_reader do app público
docker compose up -d --build                                # api + frontend em http://127.0.0.1:8080
```

Em produção, o Coolify usa o `docker-compose.coolify.yml` (db, api e frontend); o domínio público
é o do serviço `frontend`.

A migração só lê o `data/app.db`, confere as chaves estrangeiras e mostra a contagem por tabela. Se o PostgreSQL
já tiver dados, ela para; `--force` apaga tudo no PostgreSQL e migra de novo.

### Backup e restauração

Não há backup automático. No admin, o menu **Backup** gera um arquivo `agbadolato-AAAA-MM-DD_HHMMSS.db` (SQLite com
todas as tabelas, inclusive as fotos) na pasta `backups/` do projeto, que fica fora do git.
Pelo terminal: `uv run python -m app.cli backup` (ou `-o <pasta>` para gravar em outro lugar).

Para restaurar (apaga tudo no PostgreSQL do `DATABASE_URL` e recria a partir do arquivo; pare o worker antes):

```bash
uv run python -m app.cli restore-backup backups/agbadolato-AAAA-MM-DD_HHMMSS.db
```

A restauração confere as contagens de cada tabela e refaz as permissões do `catalog_reader`.

## Uso (admin)

```bash
uv sync                             # instala também o grupo "admin" (yt-dlp, faster-whisper, anthropic)
uv run python -m app.cli doctor     # confere ffmpeg, yt-dlp, MEDIA_DIR, banco e GPU
```

Abra **dois terminais** na pasta do projeto:

```bash
# uma vez, e de novo depois de mudar o código do frontend: compila o painel admin
cd frontend && npm install && npm run build:admin && cd ..

# terminal 1 — painel admin (http://127.0.0.1:8000)
uv run fastapi dev app/main.py --host 127.0.0.1

# terminal 2 — worker: pista de mídia (baixa e transcreve) e pista de IA (analisa), em paralelo
uv run python -m app.cli worker
```

Na interface, use **Sincronizar canal** para listar os vídeos, marque os que quer analisar e clique em
**Processar selecionados**. Cada vídeo é baixado, transcrito e analisado pelo Claude em seguida
(a análise automática pode ser desligada com `ANALYZE_AFTER_TRANSCRIBE=false`). Para vídeos já transcritos,
use **Analisar selecionados**, que mostra a estimativa de custo antes. Acompanhe o andamento na tela **Fila**.

As sugestões do Claude só entram no catálogo depois de aprovadas na tela **Revisão**, um vídeo por vez.

Cada carro tem também um **resumo** (uma crônica curta escrita pelo Claude a partir das atualizações aprovadas), que
aparece no site com o selo "gerado por IA". Depois de revisar vídeos, a tela **Carros** mostra quantos resumos ficaram
desatualizados e o botão **Atualizar resumos**; na página de cada carro dá para gerar de novo ou editar o texto à mão.

### CLI (sem a fila, para depuração)

```bash
uv run python -m app.cli sync
uv run python -m app.cli download <youtube_id> [--force]
uv run python -m app.cli transcribe <youtube_id> [--force]
uv run python -m app.cli analyze <youtube_id> [--force]      # chama a API do Claude
uv run python -m app.cli apply-corrections                    # reaplica corrections.txt às transcrições
uv run python -m app.cli summarize [--car <id>] [--dry-run]   # gera os resumos dos carros que faltam ou estão desatualizados
uv run python -m app.cli merge-warehouses <fica> <some>...     # une locais duplicados
uv run python -m app.cli release-media                        # guarda os frames e apaga vídeo/áudio dos já revisados
```

Sem `--force`, um passo cujo arquivo já existe é pulado.

Ao aprovar a revisão de um vídeo, os frames dos eventos são guardados e o `video.mp4` e o `audio.m4a` são apagados.
Para transcrever de novo um vídeo revisado, é preciso baixá-lo outra vez.

### Testes

Os testes cobrem a API do admin e só rodam contra um PostgreSQL **descartável**. Eles são pulados se a URL for a do `.env`
ou não for local:

```bash
docker run -d --rm --name agb-test -e POSTGRES_DB=agbadolato -e POSTGRES_USER=agbadolato \
    -e POSTGRES_PASSWORD=teste -p 127.0.0.1:5433:5432 postgres:17
TEST_DATABASE_URL=postgresql+psycopg://agbadolato:teste@127.0.0.1:5433/agbadolato uv run pytest
```

## Aviso

Os vídeos são baixados apenas para uso pessoal e de análise. O catálogo não republica o conteúdo e sempre aponta para o vídeo original no YouTube.

Veja o [CLAUDE.md](CLAUDE.md) para a arquitetura, o modelo de dados e as regras do projeto.
