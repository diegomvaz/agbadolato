# Especificação — Fase 1: Coleta e transcrição

Este documento detalha o que precisa ser implementado na Fase 1 do Catálogo da Coleção AG Badolato.
A intenção do projeto, a stack e as convenções estão no [CLAUDE.md](../CLAUDE.md), e este documento parte delas.

---

## 1. Escopo

**O que entra na Fase 1**
- Sincronizar a lista de vídeos do canal, só com metadados, sem baixar nada.
- Selecionar na interface os vídeos que serão processados.
- Baixar o vídeo (até 720p) e extrair o áudio.
- Transcrever o áudio em português, com timestamps, usando `faster-whisper` na GPU.
- Visualizar a transcrição com timestamps clicáveis que abrem o YouTube no segundo certo.
- Uma fila de jobs em background, com progresso, cancelamento e "tentar de novo".
- Uma CLI que roda cada passo sem depender da web.

**O que fica de fora**
- A IA e o catálogo de carros (Fase 2).
- Autenticação: o app é local e escuta só em `127.0.0.1`.
- Busca dentro de várias transcrições ao mesmo tempo (Fase 2, provavelmente com SQLite FTS5).
- Shorts: desligados por padrão, mas podem ser ligados em `CHANNEL_TABS`.

---

## 2. Configuração

As configurações são lidas do `.env` por `app/config.py`, que usa `pydantic-settings`. O `.env.example` fica no git.

| Variável | Padrão | Descrição |
|---|---|---|
| `MEDIA_DIR` | **obrigatório** | Raiz da mídia. Precisa existir ou poder ser criado, e **não pode estar dentro do OneDrive**: a validação recusa caminhos que contenham `OneDrive`. |
| `CHANNEL_URL` | `https://www.youtube.com/agbadolato` | URL do canal. |
| `CHANNEL_TABS` | `videos,streams` | Abas do canal que entram na sincronização (`videos`, `streams`, `shorts`). |
| `VIDEO_MAX_HEIGHT` | `720` | Altura máxima do vídeo baixado. |
| `YTDLP_COOKIES_BROWSER` | *(vazio)* | Navegador usado em `--cookies-from-browser` (ex.: `firefox`). Só é usado se estiver preenchido. |
| `WHISPER_MODEL` | `large-v3` | Modelo do faster-whisper. |
| `WHISPER_DEVICE` | `cuda` | `cuda` ou `cpu`. |
| `WHISPER_COMPUTE_TYPE` | `float16` | `float16` (GPU) ou `int8` (CPU). |
| `WHISPER_INITIAL_PROMPT` | ver abaixo | Vocabulário que ajuda na grafia dos nomes. |
| `DB_PATH` | `data/app.db` | Caminho do SQLite, relativo à raiz do projeto. |

Padrão sugerido para `WHISPER_INITIAL_PROMPT`:
> "Vlog do Alexandre Badolato sobre carros antigos: Opala, Galaxie, Landau, Maverick, Dodge Dart, Charger, Fusca, Kombi, Chevette, Puma, Rural, Willys, galpão, funilaria, tapeçaria, despachante, documentação, restauração."

Se o `MEDIA_DIR` for inválido, tanto o app quanto o worker param ao iniciar e mostram uma mensagem clara.

---

## 3. Armazenamento em disco

```
<MEDIA_DIR>/videos/<youtube_id>/
  metadata.json     # info completa do yt-dlp (extract_info)
  video.mp4         # até VIDEO_MAX_HEIGHT
  audio.m4a         # trilha de áudio extraída do mp4 (sem reencode)
  transcript.json   # ver formato abaixo
  transcript.txt    # um segmento por linha: "[hh:mm:ss] texto"
  transcript.srt    # legenda SRT padrão
```

Formato do `transcript.json`:

```json
{
  "youtube_id": "abc123",
  "model": "large-v3",
  "language": "pt",
  "language_probability": 0.99,
  "duration": 1834.2,
  "created_at": "2026-10-29T14:03:00",
  "segments": [
    {"start": 0.0, "end": 4.32, "text": "Fala, pessoal, tudo bem?"}
  ]
}
```

**Regras**
- Todo caminho é montado em `app/services/paths.py` com `pathlib`.
- A escrita é atômica: o conteúdo vai primeiro para `<arquivo>.tmp` e depois é renomeado com `Path.replace()`.
- O passo é pulado se o arquivo final já existir, a menos que `force=True` seja usado.

---

## 4. Banco de dados

SQLite com SQLModel, em `DB_PATH`. Ao conectar, ativar `PRAGMA journal_mode=WAL` e `busy_timeout=5000`, porque o app web e o worker escrevem no mesmo banco. As tabelas são criadas por `SQLModel.metadata.create_all`; não há migrações na Fase 1.

### Video
| Campo | Tipo | Observação |
|---|---|---|
| `id` | int PK | |
| `youtube_id` | str, único, indexado | |
| `title` | str | |
| `published_at` | datetime? | Aproximada na sincronização, exata depois do download (vem do `metadata.json`). |
| `published_at_exact` | bool | `false` enquanto a data for aproximada. |
| `duration_s` | int? | |
| `thumbnail_url` | str? | |
| `url` | str | `https://www.youtube.com/watch?v=<id>` |
| `source_tab` | str | `videos` / `streams` / `shorts` |
| `status` | `VideoStatus` | ver 4.1 |
| `error` | str? | Última mensagem de erro. |
| `created_at`, `updated_at` | datetime | |

### Transcript (1:1 com Video)
`id`, `video_id` (FK, único), `model`, `language`, `language_probability`, `compute_type`, `audio_duration_s`, `processing_s`, `json_path`, `txt_path`, `srt_path`, `text` (texto completo), `created_at`.

### TranscriptSegment
`id`, `transcript_id` (FK, indexado), `idx`, `start` (float, em segundos), `end`, `text`.
Guardar os segmentos no banco deixa o visualizador simples e prepara a Fase 2. Num reprocessamento, os segmentos antigos são apagados na mesma transação.

### Job
| Campo | Tipo | Observação |
|---|---|---|
| `id` | int PK | |
| `type` | `JobType` | `sync`, `download`, `transcribe` (`analyze` fica reservado para a Fase 2) |
| `video_id` | int? FK | Nulo no `sync`. |
| `status` | `JobStatus` | `queued`, `running`, `done`, `failed`, `canceled` |
| `force` | bool | Reprocessar mesmo que os arquivos já existam. |
| `progress` | float | De 0 a 1. |
| `message` | str? | Texto curto para a interface ("Baixando 42% — 3,1 MB/s"). |
| `error` | str? | Mensagem amigável; o traceback completo vai para o log. |
| `cancel_requested` | bool | |
| `created_at`, `started_at`, `finished_at` | datetime | |

### WorkerHeartbeat (linha única, `id=1`)
`last_seen` (datetime), `current_job_id` (int?), `pid` (int).
Se `now - last_seen` passar de 15 s, a interface mostra o worker como parado.

### 4.1 Status do vídeo

```
discovered ──selecionar──▶ selected ──job download──▶ downloading ──▶ downloaded
                                                                          │
                                                       job transcribe     ▼
                                     transcribed ◀── transcribing ◀───────┘
qualquer passo ──falha──▶ error  (guarda o erro; "tentar de novo" reenfileira)
```

| Evento | Status do vídeo |
|---|---|
| A sincronização encontrou um vídeo novo | `discovered` |
| "Processar" na interface | `selected`, e um job `download` entra na fila |
| O job `download` começou / terminou | `downloading` / `downloaded`, e um job `transcribe` entra na fila |
| O job `transcribe` começou / terminou | `transcribing` / `transcribed` |
| Um job falhou | `error`, com `Video.error` preenchido |
| Um job foi cancelado | volta ao status anterior ao job (`selected` ou `downloaded`) |

A sincronização **nunca** altera o status de um vídeo que já existe. Ela atualiza só o título, a thumbnail e a duração.

---

## 5. Serviços (`app/services/`)

Os serviços não importam nada de FastAPI. Cada um recebe, opcionalmente, um callback `on_progress(fraction: float, message: str)` e um `should_cancel() -> bool`. Quando o cancelamento é pedido, o serviço lança `JobCanceled`.

### 5.1 `youtube.py`
`sync_channel(on_progress=None) -> SyncResult(new: int, updated: int, total: int)`
- Para cada aba de `CHANNEL_TABS`, chama `yt_dlp.YoutubeDL({"extract_flat": "in_playlist", "extractor_args": {"youtubetab": {"approximate_date": [""]}}, ...}).extract_info(f"{CHANNEL_URL}/{tab}", download=False)`.
- De cada entrada, aproveita `id`, `title`, `duration`, `timestamp` (aproximado) e a maior thumbnail.
- Faz upsert por `youtube_id` seguindo a regra de 4.1.
- Usa `cookiesfrombrowser` quando `YTDLP_COOKIES_BROWSER` estiver preenchido. A mesma regra vale para o download.

### 5.2 `downloader.py`
`download(youtube_id, force=False, on_progress=None, should_cancel=None) -> Path`
1. Se `video.mp4` e `audio.m4a` já existirem e `force` for falso, encerra sem fazer nada.
2. Chama o yt-dlp com:
   - `format`: `bv*[height<={H}][ext=mp4]+ba[ext=m4a]/b[height<={H}][ext=mp4]/b[height<={H}]`
   - `merge_output_format`: `mp4`
   - `outtmpl`: `<dir>/video.%(ext)s`
   - `progress_hooks`: converte `downloaded_bytes/total_bytes` em progresso de 0 a 0,9 e lança `JobCanceled` se `should_cancel()` retornar verdadeiro.
3. Grava `metadata.json` com o resultado de `extract_info`, sanitizado com `ydl.sanitize_info`, e atualiza `published_at` (a partir de `upload_date`/`timestamp`) e `published_at_exact=True`.
4. Extrai o áudio: `ffmpeg -y -i video.mp4 -vn -c:a copy audio.m4a.tmp` e renomeia. Se o codec não for AAC, faz fallback para `-c:a aac -b:a 128k`. Progresso de 0,9 a 1.
5. Se cancelar ou falhar, apaga `*.part`, `*.tmp` e `*.ytdl` da pasta.

### 5.3 `transcriber.py`
`transcribe(youtube_id, force=False, on_progress=None, should_cancel=None) -> Transcript`
1. Exige `audio.m4a`. Se o `transcript.json` existir e `force` for falso, garante que o banco está populado a partir do JSON e encerra.
2. `get_model()`: um `WhisperModel(WHISPER_MODEL, device=..., compute_type=...)` em cache no nível do módulo, carregado uma vez por processo.
3. `model.transcribe(audio, language="pt", vad_filter=True, beam_size=5, condition_on_previous_text=False, initial_prompt=WHISPER_INITIAL_PROMPT)`.
   O `condition_on_previous_text=False` evita trechos repetidos em loop, problema comum em áudio longo de vlog.
4. Percorre o gerador de segmentos. A cada segmento, informa o progresso `segment.end / info.duration` e verifica `should_cancel()`.
5. Grava os 3 arquivos de forma atômica e, numa única transação, faz o upsert de `Transcript` e regrava os `TranscriptSegment`.
6. Registra `processing_s` (tempo de parede) e `audio_duration_s`.

### 5.4 `paths.py`
`video_dir(yid)`, `video_path(yid)`, `audio_path(yid)`, `metadata_path(yid)`, `transcript_paths(yid) -> (json, txt, srt)`, e `atomic_write_text(path, content)`.

### 5.5 `checks.py`
`doctor() -> list[CheckResult(name, ok, detail)]`:
- `ffmpeg` no PATH (`shutil.which` e a versão);
- versão do `yt-dlp` (avisa se tiver mais de 60 dias);
- `MEDIA_DIR` existe, aceita escrita e está fora do OneDrive;
- CUDA: carrega o modelo `tiny` com `device="cuda"` e transcreve 1 s de silêncio, o que detecta a falta de cuDNN/cuBLAS;
- o banco abre e está em modo WAL.

---

## 6. Worker e fila (`app/worker.py`)

O worker roda em **um processo separado**, iniciado com `uv run python -m app.cli worker`.
Isso evita que o reload do `fastapi dev` mate uma transcrição longa, e o modelo ocupa a GPU só nesse processo.

### Loop
```
ao iniciar:
    jobs com status running → queued (recuperação de falha)
    vídeos em downloading/transcribing sem job ativo → voltam ao status anterior
loop:
    atualiza o heartbeat (a cada 5 s)
    job = o queued mais antigo (ORDER BY created_at), marcado como running na mesma transação
    sem job → espera 2 s e repete
    executa o handler do tipo do job com on_progress e should_cancel
        on_progress grava no banco no máximo 1×/s
        should_cancel relê job.cancel_requested no máximo 1×/s
    sucesso   → done, progress=1, e enfileira o próximo passo do pipeline
    JobCanceled → canceled, e o vídeo volta ao status anterior
    exceção   → failed, job.error = mensagem amigável, vídeo → error
```

### Regras
- **Um job por vez.** Não há concorrência no worker.
- **Pipeline:** um `download` concluído enfileira o `transcribe` do mesmo vídeo, que herda o `force`.
- **Sem duplicatas:** `enqueue(type, video_id)` não cria um job novo se já houver um do mesmo tipo e vídeo em `queued` ou `running`. Nesse caso, devolve o existente.
- **Cancelar:** um job `queued` vira `canceled` na hora. Um `running` recebe `cancel_requested=True`, e o worker o encerra de forma cooperativa.
- **Tentar de novo:** cria um job novo, do mesmo tipo e com o mesmo vídeo e `force`. O job antigo fica no histórico.
- **Erros amigáveis:** padrões conhecidos do yt-dlp e do CUDA viram mensagens em pt-BR (ver seção 9).

A função `enqueue()` fica em `app/jobs.py`, para que a web e a CLI a compartilhem.

---

## 7. Telas

Jinja2, HTMX e Tailwind via CDN, sem build. Todos os textos ficam em pt-BR, e as datas no formato `dd/mm/aaaa`.

### Layout (`base.html`)
- Topo com o logo (`static/logo.png`) e o título "Coleção AG Badolato".
- Menu: **Vídeos** · **Fila**.
- Indicador do worker à direita (`/partials/worker-status`, polling a cada 3 s):
  - 🟢 "Worker ativo — Transcrevendo *Título…* 37%"
  - 🟢 "Worker ocioso — 0 na fila"
  - 🔴 "Worker parado — rode `uv run python -m app.cli worker`"

### 7.1 Vídeos (`/`)
- **Barra de ações:** botão "Sincronizar canal", que enfileira um job `sync` e exibe um aviso "Sincronização na fila", e a data da última sincronização concluída.
- **Filtros** (formulário HTMX que atualiza `/partials/videos`): status (múltiplo), busca no título, período (de/até) e aba.
- **Contadores por status** acima da tabela, que também servem de filtro rápido.
- **Tabela:**
  | ☐ | Thumbnail | Título (link para a página do vídeo) | Publicado | Duração | Status (badge colorido) | Ações |
  - Ações por linha: "Processar" (quando `discovered`/`error`) e "Ver" (sempre).
- **Lote:** "Selecionar todos da página", "Processar selecionados (N)" e "Limpar seleção".
- Ordenação padrão por `published_at` decrescente, paginação de 50 em 50.
- Enquanto houver jobs ativos, a tabela se atualiza a cada 5 s (`hx-trigger="every 5s"` condicional).

### 7.2 Vídeo (`/videos/{youtube_id}`)
- **Cabeçalho:** thumbnail grande, título, data, duração, badge de status, botão "Abrir no YouTube" e, se houver erro, um alerta com `Video.error`.
- **Ações** conforme o estado:
  - `discovered`/`selected`/`error`: "Baixar e transcrever"
  - `downloaded`: "Transcrever"
  - `transcribed`: "Retranscrever" e "Baixar de novo" (ambos com `force`, depois de um `confirm()`)
- **Jobs deste vídeo:** lista curta com tipo, status, duração e erro.
- **Transcrição**, se existir:
  - Uma linha com o modelo, o tempo de processamento, a duração do áudio e links para baixar `.txt`, `.srt` e `.json`.
  - Um campo de busca, filtrado no cliente com JS puro, que destaca os resultados e mostra a contagem.
  - A lista de segmentos, um por linha:
    `[12:34]` (link `https://www.youtube.com/watch?v=<id>&t=754s`, `target="_blank"`) seguido do texto.
  - O formato do timestamp é `mm:ss`, ou `h:mm:ss` em vídeos com mais de 1 h.

### 7.3 Fila (`/jobs`)
Atualizada por `/partials/jobs` a cada 2 s.
- **Em execução:** tipo, vídeo, barra de progresso, `message`, tempo decorrido e o botão "Cancelar".
- **Na fila:** lista em ordem de execução, cada item com "Cancelar".
- **Recentes:** os últimos 50 jobs `done`/`failed`/`canceled`, com o erro expansível e "Tentar de novo" nos que falharam.

---

## 8. Endpoints

Os POSTs vêm de formulários HTMX e respondem com o parcial atualizado ou com `HX-Redirect`.

| Método | Rota | Descrição |
|---|---|---|
| GET | `/` | Página de vídeos. |
| GET | `/partials/videos` | Tabela, com os filtros na query string (`status`, `q`, `from`, `to`, `tab`, `page`). |
| POST | `/sync` | Enfileira o `sync`. |
| POST | `/videos/process` | Form com `ids` (lista de `youtube_id`): marca como `selected` e enfileira os `download`. |
| POST | `/videos/{yid}/download` | Form com `force`: enfileira o `download`. |
| POST | `/videos/{yid}/transcribe` | Form com `force`: enfileira o `transcribe`. Responde 409 se não houver áudio. |
| GET | `/videos/{yid}` | Página do vídeo com a transcrição. |
| GET | `/videos/{yid}/transcript.{fmt}` | `fmt` ∈ `txt`, `srt`, `json`. Serve o arquivo com `FileResponse`. |
| GET | `/jobs` | Página da fila. |
| GET | `/partials/jobs` | Parcial da fila. |
| POST | `/jobs/{id}/cancel` | Cancela o job. |
| POST | `/jobs/{id}/retry` | Cria um job novo com os mesmos parâmetros. |
| GET | `/partials/worker-status` | Indicador do worker. |
| GET | `/static/...` | CSS/JS/logos. |

Um `youtube_id` inexistente devolve 404 com uma página amigável.

---

## 9. Erros e mensagens

| Situação | Detecção | Mensagem na interface |
|---|---|---|
| Vídeo privado, removido ou só para membros | `DownloadError` com "Private video" / "unavailable" / "members-only" | "Vídeo indisponível no YouTube (privado, removido ou só para membros)." |
| Bloqueio do YouTube | "Sign in to confirm" / HTTP 403 | "O YouTube bloqueou o download. Configure `YTDLP_COOKIES_BROWSER` no .env e atualize o yt-dlp (`uv lock --upgrade-package yt-dlp`)." |
| ffmpeg ausente | `shutil.which("ffmpeg")` é `None` | "ffmpeg não encontrado no PATH. Instale com `winget install ffmpeg`." |
| CUDA/cuDNN ausente | erro do ctranslate2 com "cudnn" / "cublas" / "CUDA" | "Falha ao usar a GPU. Rode `uv run python -m app.cli doctor`." |
| Disco cheio | `OSError` com errno `ENOSPC` | "Sem espaço em disco em MEDIA_DIR." |
| Outro erro | qualquer exceção | A mensagem da exceção; o traceback vai para `data/worker.log`. |

O worker grava o log em `data/worker.log` (com rotação de 5 MB × 3) e também no console.

---

## 10. CLI (`app/cli.py`, Typer)

```
uv run python -m app.cli init-db
uv run python -m app.cli doctor
uv run python -m app.cli sync
uv run python -m app.cli download <youtube_id> [--force]
uv run python -m app.cli transcribe <youtube_id> [--force]
uv run python -m app.cli worker
```

Os comandos `sync`, `download` e `transcribe` chamam os serviços **direto**, sem passar pela fila, e mostram o progresso no terminal. Eles atualizam o status do vídeo no banco da mesma forma que o worker.

---

## 11. Estrutura de arquivos

```
agbadolato/
  pyproject.toml          # fastapi[standard], sqlmodel, pydantic-settings, yt-dlp, faster-whisper, typer
  .env.example
  .gitignore              # .env, data/, .venv/, __pycache__/, *.mp4, *.m4a
  docs/SPEC-FASE1.md
  app/
    __init__.py
    main.py               # FastAPI: rotas e templates
    config.py             # Settings (pydantic-settings) + validação do MEDIA_DIR
    db.py                 # engine, WAL, get_session
    models.py             # Video, Transcript, TranscriptSegment, Job, WorkerHeartbeat + enums
    jobs.py               # enqueue, cancel, retry (compartilhado por web/CLI/worker)
    worker.py             # loop do worker
    cli.py                # Typer
    services/
      __init__.py
      paths.py
      youtube.py
      downloader.py
      transcriber.py
      checks.py
    templates/
      base.html, videos.html, video.html, jobs.html, 404.html
      partials/videos_table.html, jobs_list.html, worker_status.html
    static/
      logo.png, app.js    # busca da transcrição, seleção em lote
  data/                   # app.db, worker.log (fora do git)
```

O web app sobe com `uv run fastapi dev app/main.py --host 127.0.0.1`.

---

## 12. Marcos de implementação

1. **Base:** `pyproject.toml`, `.env.example`, `.gitignore`, `config.py`, `db.py`, `models.py`, CLI `init-db` e `doctor`.
2. **Sincronização:** `youtube.py`, CLI `sync`, tela de vídeos com tabela e filtros.
3. **Download:** `paths.py`, `downloader.py`, CLI `download`.
4. **Fila:** `jobs.py`, `worker.py`, tela de fila, indicador do worker, ações "Processar" na tela de vídeos.
5. **Transcrição:** `transcriber.py`, CLI `transcribe`, pipeline download → transcribe, página do vídeo com o visualizador.
6. **Acabamento:** cancelar, tentar de novo, recuperação de falhas, mensagens de erro amigáveis, atualização do README.

Cada marco termina com o fluxo daquele marco funcionando de ponta a ponta.

---

## 13. Critérios de aceite

- [ ] `doctor` mostra tudo OK numa máquina configurada e aponta com clareza o que falta numa máquina sem ffmpeg ou cuDNN.
- [ ] Sincronizar duas vezes seguidas não cria duplicatas nem altera o status de vídeos já processados.
- [ ] Selecionar 3 vídeos e clicar em "Processar selecionados" leva cada um de `selected` a `transcribed` sem intervenção, executando um job por vez.
- [ ] Os 6 arquivos previstos existem em `<MEDIA_DIR>/videos/<id>/` e nada é gravado dentro do OneDrive.
- [ ] Rodar `download`/`transcribe` de novo sem `--force` não refaz nada. Com `--force`, refaz.
- [ ] Fechar o worker (Ctrl+C) no meio de uma transcrição e abri-lo de novo retoma o job, sem deixar um vídeo preso em `transcribing`.
- [ ] Cancelar um download em andamento apaga os arquivos parciais e devolve o vídeo a `selected`.
- [ ] Clicar em um timestamp abre o YouTube no segundo certo (erro de até ±1 s).
- [ ] A busca na transcrição destaca os resultados e mostra a contagem.
- [ ] Um vídeo indisponível termina em `error` com a mensagem em pt-BR, e "Tentar de novo" o recoloca na fila.

---

## 14. Decisões da implementação

O que mudou em relação ao texto acima durante a implementação (29/10/2026):

- **Modelo:** `large-v3-turbo` com `int8_float16`, porque a GPU é uma GTX 1650 de 4 GB e o `large-v3` em `float16` não cabe nela. Os padrões em `config.py` e no `.env.example` seguem essa escolha.
- **Trechos curtos:** o turbo devolve segmentos de quase 1 minuto. A transcrição usa `word_timestamps=True` e quebra os segmentos (`transcriber.split_segment`) no fim de frase ou vírgula depois de 5 s, sempre aos 12 s e em pausas maiores que 1,5 s.
- **Áudio:** é decodificado com o `ffmpeg` para PCM 16 kHz e entregue como array ao Whisper, porque o faster-whisper 1.2 é incompatível com o PyAV 15+.
- **Idioma do YouTube:** `extractor_args youtube:lang=pt` e `Accept-Language: pt-BR`. Sem isso, os títulos vêm traduzidos para o inglês.
- **CUDA no Windows:** as DLLs vêm dos pacotes `nvidia-cublas-cu12` e `nvidia-cudnn-cu12` (via `uv sync`). O driver da NVIDIA precisa suportar CUDA 12.
- **Datas:** horário local, sem fuso (`NaiveDatetime` no SQLModel).
- **Cancelamento na transcrição:** é verificado a cada janela de ~30 s de áudio. Na CPU, isso pode levar uns 20 s para ter efeito.

### 14.1 Mudanças posteriores

Depois da Fase 1, o banco e a interface mudaram. As seções 4, 7, 8 e 11 descrevem o desenho original:

- **Banco:** o SQLite em `DB_PATH` foi substituído pelo PostgreSQL de `DATABASE_URL`. Sem `DATABASE_URL`, o app ainda usa o SQLite.
- **Interface:** o Jinja2, o HTMX e o `static/` foram substituídos por um painel em React (`frontend/src/admin`),
  que usa a API JSON `/api/admin` (`app/routes/admin/`). As URLs das telas continuam as mesmas.
- **Mídia:** o `video.mp4` e o `audio.m4a` são apagados quando a revisão do vídeo é aprovada (Fase 2). Para transcrever de novo, é preciso baixar o vídeo outra vez.
- **Download:** os vídeos exclusivos para membros são marcados (`Video.members_only`), e o download tenta de novo quando a conexão com o YouTube falha.

Veja o [CLAUDE.md](../CLAUDE.md) e a seção 13.1 da [SPEC-FASE2.md](SPEC-FASE2.md).
