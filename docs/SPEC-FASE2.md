# Especificação — Fase 2: Catálogo com IA

Este documento detalha o que precisa ser implementado na Fase 2 do Catálogo da Coleção AG Badolato.
Ele parte da Fase 1, já implementada ([SPEC-FASE1.md](SPEC-FASE1.md)), e das regras para a IA definidas no [CLAUDE.md](../CLAUDE.md).

---

## 1. Objetivo e decisões

A Fase 1 baixa e transcreve os vídeos do canal: são 2.250 vídeos na aba "videos", com 31 min em média e uns 7 mil tokens de transcrição cada.
A Fase 2 transforma essas transcrições num **catálogo de carros**:
- uma ficha por carro;
- galpões e pessoas (funcionários, mecânicos, despachantes…);
- uma **linha do tempo** por carro, em que cada evento fica ligado ao vídeo e ao segundo exato em que foi citado.

| Decisão | Escolha |
|---|---|
| Ponto de partida | O catálogo começa **vazio**. O Claude propõe cada carro a partir dos vídeos. Uma importação de planilha pode entrar depois. |
| Modelo | **Claude Opus 5.5** (`claude-opus-5-5`), configurável no `.env`. A estimativa é de US$ 0,15 a 0,25 por vídeo. |
| Ordem da história | **A data de publicação do vídeo define a história.** A análise pode rodar em qualquer ordem. Cada evento recebe a data do vídeo, e o estado atual do carro é derivado do evento mais recente pela data (seção 4). |
| Revisão humana | **Por vídeo**: uma tela com todas as sugestões daquele vídeo. Você edita ou rejeita o que estiver errado e aprova o resto com um clique. |

**O que fica de fora:**
- importação de planilha;
- busca de texto livre em todas as transcrições;
- publicação externa do catálogo, que é só local.

---

## 2. Fluxo

```
… → transcribed ──job analyze──▶ analyzing ──▶ analyzed ──revisão humana──▶ reviewed
                                     │
                                     └──falha──▶ error (com "tentar de novo")
```

- O pipeline da Fase 1 ganha um passo: **download → transcrição → análise**. O encadeamento automático depende de `ANALYZE_AFTER_TRANSCRIBE`, que vem ligado por padrão.
- Na tela de vídeos:
  - O botão **"Analisar selecionados"** enfileira a análise de vídeos já transcritos.
  - Antes de enfileirar, aparece a **estimativa de custo**: número de vídeos × custo médio das análises já feitas, ou US$ 0,20 enquanto não houver histórico.
- **Analisar não grava nada no catálogo.** A análise só gera sugestões, que só entram no catálogo pela revisão (regra 1).

---

## 3. Banco de dados

As tabelas novas usam SQLModel, como na Fase 1, com `NaiveDatetime` no horário local. **As tabelas do catálogo guardam só o que já foi aprovado.** Um carro proposto e ainda não revisado existe apenas como `Suggestion`.

### 3.1 Catálogo

**Car**

| Campo | Tipo | Observação |
|---|---|---|
| `id` | int PK | |
| `make`, `model`, `version` | str? | Marca, modelo e versão ("Dodge", "Dart", "Coupé"). |
| `year` | int? | Ano do modelo. Só é preenchido se for citado. |
| `color`, `nickname`, `plate`, `chassis` | str? | Só são preenchidos se forem citados (regra 4). |
| `notes` | str? | Observações livres do revisor. |
| `cover_photo` | str? | Caminho do frame escolhido (seção 7.4). |
| `status` | `CarStatus` | **Derivado** (seção 4). Começa como `unknown`. |
| `warehouse_id` | int? FK | **Derivado** (seção 4). |
| `state_as_of` | date? | Data do vídeo que definiu o estado atual. |
| `created_at`, `updated_at` | datetime | |

`CarStatus` e `EventType` seguem o glossário do CLAUDE.md.

- **CarAlias**: `car_id`, `alias` ("o Opala preto", "o Galaxie do vovô"), `source_video_id`. É único por `(car_id, alias)`.
- **Warehouse**: `id`, `name`, `notes`.
- **Person**: `id`, `name`, `role` (mecânico, funileiro, despachante, funcionário…), `notes`.

**CarEvent**

| Campo | Tipo | Observação |
|---|---|---|
| `id` | int PK | |
| `car_id` | int FK | |
| `video_id` | int FK | |
| `event_date` | date | **Data de publicação do vídeo.** Fica exata porque o vídeo já foi baixado. |
| `timestamp_s` | int | Segundo do vídeo em que o evento é citado. |
| `type` | `EventType` | |
| `description` | str | Resumo em pt-BR. |
| `quote` | str | **Citação literal** da transcrição (regra 2). |
| `confidence` | float | De 0 a 1. |
| `new_status` | `CarStatus`? | Preenchido quando o evento muda o status do carro. |
| `new_warehouse_id` | int? FK | Preenchido quando o evento muda o carro de galpão. |
| `suggestion_id` | int FK | Sugestão que originou o evento (rastreabilidade). |

- **CarEventPerson**: `event_id`, `person_id` (ligação N:N).

### 3.2 IA

**Analysis** (uma por execução; regra 5)

`id`, `video_id`, `model`, `prompt_version`, `effort`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `cost_usd`, `duration_s`, `stop_reason`, `served_by_model` (diferente de `model` quando o fallback atuou), `json_path`, `created_at`.

**Suggestion** (cada item proposto pelo Claude)

| Campo | Tipo | Observação |
|---|---|---|
| `id` | int PK | |
| `analysis_id`, `video_id` | int FK | |
| `kind` | `SuggestionKind` | `new_car`, `car_update`, `alias`, `event`, `new_warehouse`, `new_person` |
| `group_key` | str | Agrupa as sugestões do mesmo carro dentro do vídeo (`"new:1"`, `"car:12"`). |
| `target_car_id` | int? FK | Carro existente a que a sugestão se refere. |
| `target_suggestion_id` | int? FK | Carro **novo ainda pendente** a que a sugestão se refere (`pending:N`), possivelmente de outro vídeo. |
| `payload` | JSON | Conteúdo da sugestão: campos de identificação, dados do evento, nome do galpão etc. |
| `timestamp_s`, `quote`, `confidence` | | |
| `link_confidence`, `link_reason` | | Para `new_car`/`car_update`: quanto o Claude confia no vínculo, e por quê. |
| `state` | `SuggestionState` | `pending`, `approved`, `rejected`, `superseded` |
| `result_id` | int? | Id criado no catálogo depois da aprovação. |
| `review_note` | str? | Ex.: "vínculo removido: o carro proposto foi rejeitado". |
| `reviewed_at` | datetime? | |

### 3.3 Status do vídeo
A Fase 2 acrescenta `analyzing`, `analyzed` e `reviewed` ao `VideoStatus`, como já estava previsto no CLAUDE.md.

---

## 4. Estado derivado pela data

O status e o galpão de um carro **não são sobrescritos pela última análise**. Eles são recalculados:

```
recompute_car_state(car):
    eventos = CarEvent aprovados do carro com new_status ou new_warehouse_id
    status    = new_status do evento de maior (event_date, timestamp_s) que tenha new_status
    galpão    = new_warehouse_id do evento de maior (event_date, timestamp_s) que tenha galpão
    state_as_of = event_date desse evento
```

- `recompute_car_state` roda depois de cada aprovação, edição de evento, mesclagem e exclusão.
- Analisar e aprovar um vídeo **antigo** depois de um recente acrescenta história à linha do tempo sem mudar o estado atual.
- **Contexto para o Claude:** o catálogo enviado mostra o estado de cada carro **na data do vídeo analisado**, calculado só com os eventos anteriores a ela. Assim o Claude entende "o carro estava no galpão 2 e foi para a funilaria" no contexto da época.

---

## 5. Análise com o Claude (`app/services/extractor.py`)

### 5.1 Chamada
- SDK oficial `anthropic` (Python), cliente `anthropic.Anthropic()`, que lê a chave de `ANTHROPIC_API_KEY`.
- Modelo: `CLAUDE_MODEL`, padrão `claude-opus-5-5`.
- `thinking: {"type": "adaptive"}` e `output_config.effort = CLAUDE_EFFORT`, padrão `medium`. No teste do marco 2 (vídeos de 31 e 33 min), o `high` custou US$ 0,48 e o `medium` US$ 0,29, com a mesma qualidade de vínculos. Um vídeo mal analisado pode ser reanalisado com `high`.
- **Streaming** com `max_tokens` alto (64000) e `get_final_message()`, para evitar timeout HTTP.
- **Saída estruturada:** `output_config.format` com o JSON Schema gerado pelos modelos Pydantic da seção 5.3. A resposta é validada com Pydantic.
- **Fallback de recusa:** `fallbacks: "default"` com o beta `server-side-fallback-2026-07-01`. Se o fallback atuar, `Analysis.served_by_model` registra qual modelo respondeu. Uma resposta com `stop_reason == "refusal"` vira erro no job.
- **Antes de implementar**, conferir no skill `claude-api` os nomes exatos do SDK: structured outputs em `python/claude-api/tool-use.md`, streaming e o formato do `fallbacks`.

### 5.2 Prompt (três blocos, do mais estável ao mais variável, para aproveitar o cache)

1. **Sistema (fixo, com `cache_control`):**
   - quem é o Alexandre e o que é o canal;
   - as 5 regras para a IA do CLAUDE.md;
   - o glossário de status e tipos de evento;
   - como escolher `ref`;
   - 2 ou 3 exemplos curtos.
   Uma mudança neste bloco aumenta `PROMPT_VERSION`.
2. **Catálogo (com `cache_control`):**
   - os carros aprovados (`car:N`), com identificação, aliases e estado na data do vídeo;
   - os carros novos pendentes de outros vídeos (`pending:N`), com o título e a data do vídeo de origem;
   - os galpões e pessoas conhecidos.
   Tudo em ordem estável (por id), para não invalidar o cache.
3. **Vídeo:**
   - título e data de publicação;
   - a transcrição, com uma linha por trecho no formato `[t=754] texto` (segundos inteiros).

As análises feitas em sequência, sem aprovações no meio, reaproveitam o cache dos blocos 1 e 2.

### 5.3 Formato da resposta

```
AnalysisOutput
  summary: str                               # resumo do vídeo em pt-BR (2–4 frases)
  cars: list[CarMention]
    ref: str                                 # "car:12" | "pending:345" | "new:1", "new:2"…
    link_confidence: float                   # 0–1
    link_reason: str                         # por que é esse carro (ou por que é novo)
    identification:                          # só o que foi CITADO neste vídeo; o resto null
      make, model, version, color, nickname, plate: str | null
      year: int | null
    aliases: list[str]                       # como o carro foi chamado no vídeo
    events: list[Event]
      type: EventType
      timestamp_s: int
      description: str
      quote: str                             # trecho literal da transcrição
      confidence: float
      new_status: CarStatus | null
      new_warehouse: str | null              # nome do galpão
      people: list[str]                      # nomes das pessoas envolvidas
  warehouses: list[{name, quote, timestamp_s}]
  people: list[{name, role, quote, timestamp_s}]
```

### 5.4 Validação local (regras 2 a 4)
- **Citação:** a `quote` é normalizada (sem acento, minúscula, espaços compactados) e precisa aparecer na transcrição.
  - Se aparecer até 2 trechos antes ou depois do `timestamp_s`, a citação é aceita.
  - Se aparecer só em outro ponto do vídeo, o `timestamp_s` é corrigido para o início daquele trecho.
  - Se não aparecer em lugar nenhum, o evento é **descartado** e registrado no log da análise.
- **Referências:** um `ref` que não existe (`car:999`, `pending:` inválido) passa a ser tratado como `new`.
- **Dados não citados:** a identificação de um carro existente gera `car_update` **só para os campos preenchidos que diferem do catálogo**. Campos nulos nunca apagam dados.
- **Galpões e pessoas:** um nome igual a um já cadastrado (sem diferenciar maiúsculas e acentos) é vinculado. Os outros viram `new_warehouse`/`new_person`.

### 5.5 Gravação
- Cria um `Analysis` com os tokens e o `cost_usd`.
  - O custo é calculado pela tabela de preços por modelo em `config.py`: entrada, saída, leitura de cache e escrita de cache.
  - Para o Opus 5.5: US$ 4 por milhão de tokens de entrada, US$ 20 por milhão de saída e US$ 0,20 por milhão em leitura de cache.
- Cria as `Suggestion`s numa única transação. O status do vídeo vai para `analyzed`.
- Grava `<MEDIA_DIR>/videos/<id>/analysis.json` com a resposta validada, o `usage`, o modelo, o `prompt_version` e os eventos descartados.
- **Idempotência:**
  - Se o `analysis.json` existir e `force` não for usado, a análise é pulada. As sugestões são recriadas a partir do arquivo se não estiverem no banco.
  - Com `force`, as sugestões `pending` do vídeo viram `superseded`. As já aprovadas não mudam.

---

## 6. Revisão (`/review`)

### 6.1 Fila (`/review`)
- Lista os vídeos `analyzed`, do mais antigo ao mais novo.
- Cada linha mostra a thumbnail, o título, a data, o número de carros (novos / existentes), o número de vínculos de baixa confiança (`link_confidence < 0,7`), o número de eventos e o custo da análise.
- Mostra também o total gasto em análises e o custo médio por vídeo.

### 6.2 Revisão de um vídeo (`/review/{youtube_id}`)
**Coluna esquerda (fixa):**
- player do YouTube embutido (`youtube.com/embed/<id>`);
- resumo do vídeo;
- link "Ver transcrição".
Clicar em qualquer timestamp leva o player àquele segundo, pela API do iframe.

**Coluna direita:** um cartão por carro (`group_key`).
- **Cabeçalho com o vínculo:**
  - Carro existente: foto, nome e status, com o link da ficha.
  - Carro novo: selo **NOVO** e os campos de identificação editáveis.
  - Pendente de outro vídeo: selo **NOVO (proposto em <data>)**.
  - Vínculo com `link_confidence < 0,7`: borda âmbar e o `link_reason` visível.
- **Ações do vínculo:**
  - **Vincular a outro carro**: busca por nome e alias.
  - **É um carro novo**.
  - **Ignorar este carro**, que rejeita todas as sugestões do grupo.
- **Atualizações de ficha** (`car_update`): "Ano: — → 1971", cada uma com caixa de aceitar.
- **Aliases** novos, com caixa de aceitar.
- **Eventos:**
  - tipo (editável), descrição (editável), citação, `[mm:ss]` e mudança de status ou galpão;
  - ações aceitar, rejeitar e editar.

**Rodapé:**
- seções "Galpões novos" e "Pessoas novas", com aceitar, rejeitar e "é o mesmo que…";
- **Aprovar vídeo**: aplica tudo o que não foi rejeitado numa transação (seção 6.3) e leva ao próximo vídeo da fila.
- **Rejeitar análise**: todas as sugestões viram `rejected` e o vídeo volta a `transcribed`, para ser analisado de novo.

As edições do revisor são salvas via HTMX na própria `Suggestion` (`payload` e `state`) antes da aprovação.

### 6.3 Aprovação (`app/services/catalog.py`)
`approve_video(video)` executa, numa única transação:
1. cria os galpões e pessoas aceitos;
2. para cada grupo de carro, cria o `Car` (se for `new_car`) ou usa o carro vinculado, depois aplica os `car_update`s aceitos e cria os `CarAlias`;
3. cria os `CarEvent`s, com `event_date` = data do vídeo, e o `CarEventPerson`;
4. marca as sugestões como `approved`, preenche o `result_id` e roda `recompute_car_state` para os carros afetados;
5. muda o vídeo para `reviewed`.

**Propagação de carros pendentes:**
- **Aprovado:** as sugestões de outros vídeos com `target_suggestion_id` apontando para este `new_car` passam a ter `target_car_id` = carro criado.
- **Vinculado a um carro existente na revisão** (era "novo", mas é o carro 12): passam a apontar para o carro 12.
- **Rejeitado:** essas sugestões perdem o vínculo e voltam a ser tratadas como "novo", com `review_note` = "vínculo removido: o carro proposto em <vídeo> foi rejeitado".

### 6.4 Mesclagem de carros (`merge_cars(keep, remove)`)
Move os aliases, eventos e sugestões do carro removido para o mantido, preenche no mantido os campos vazios com os dados do removido, apaga o removido e roda `recompute_car_state`. A ferramenta fica disponível na ficha do carro.

---

## 7. Catálogo

### 7.1 Carros (`/cars`)
- **Galeria:** cartões com foto, nome ("Dodge Dart Coupé 1971 vermelho"), apelido, badge de status, galpão e data da última atualização.
- **Tabela:** marca, modelo, versão, ano, cor, status, galpão, nº de eventos e última atualização, ordenável.
- **Filtros:** status, galpão, marca e busca (procura também nos aliases).
- Botão "Novo carro" para cadastro manual.

### 7.2 Ficha (`/cars/{id}`)
- **Cabeçalho:** foto principal, nome, badge de status e galpão (com a data do estado: "desde 12/03/2024").
- **Ficha editável:** todos os campos da seção 3.1. Uma edição manual não precisa de revisão.
- **Aliases:** lista, com opções de remover e de adicionar.
- **Linha do tempo:** eventos em ordem decrescente de `event_date` e `timestamp_s`. Cada item mostra a data do vídeo, o badge do tipo, a descrição, a citação entre aspas, as pessoas, a mudança de status ou galpão e o link `▶ <título do vídeo> [mm:ss]` para `youtube.com/watch?v=<id>&t=<s>s`.
- **Vídeos em que aparece:** lista com links.
- **Ações:** "Mesclar com outro carro…" e "Escolher foto".

### 7.3 Galpões e pessoas
- **`/warehouses`:** um bloco por galpão, com os carros que estão nele hoje (estado derivado), mais a lista "sem galpão conhecido". Cada galpão tem uma ficha simples com o histórico de entradas e saídas.
- **`/people`:** lista com o papel e o número de eventos. A ficha de cada pessoa mostra os eventos em que ela aparece, com os carros e os links.

### 7.4 Fotos (`app/services/frames.py`)
- `extract_frame(youtube_id, t)` roda `ffmpeg -ss <t> -i video.mp4 -frames:v 1 -q:v 3` e grava em `<MEDIA_DIR>/cars/<car_id>/frames/<youtube_id>_<t>.jpg`.
  - É idempotente: se o arquivo existir, nada é feito.
  - Só funciona com o `video.mp4` local.
- "Escolher foto" na ficha gera os frames dos timestamps dos eventos do carro, mais 2 s e mais 5 s depois de cada um, porque o carro costuma aparecer logo depois de ser citado. Você clica no melhor, e ele vira `cover_photo`.
- Os frames são servidos pela rota local `/media/cars/...` e não saem da máquina.

---

## 8. Worker, fila e configuração

### 8.1 Duas pistas
O worker continua sendo **um processo**, agora com **duas threads**, cada uma executando um job por vez:

| Pista | Tipos de job | Recurso |
|---|---|---|
| mídia | `sync`, `download`, `transcribe` | GPU / rede |
| IA | `analyze` | API do Claude |

- `claim(lane)` filtra os tipos de job da pista.
- A pista de IA pega os jobs na ordem de `published_at` crescente do vídeo, não na ordem de criação. Isso não é obrigatório pela seção 4, mas reduz as propostas duplicadas de carro novo.
- O heartbeat passa a registrar o job atual de cada pista, e o indicador da interface mostra as duas.

### 8.2 Erros da API
- **429 e 5xx:** o SDK tenta de novo sozinho, até `max_retries=4`. Se ainda falhar, o job vira `failed` com uma mensagem amigável ("Limite de uso da API atingido; tente de novo mais tarde").
- **400, 401 e 403:** o job vira `failed` com uma mensagem clara ("Chave da API inválida: confira ANTHROPIC_API_KEY no .env").
- **Recusa:** o job vira `failed`, com a categoria da recusa na mensagem.
- Essas mensagens entram em `jobs.friendly_error`, tratando as exceções tipadas do SDK.

### 8.3 `.env`
| Variável | Padrão | Uso |
|---|---|---|
| `ANTHROPIC_API_KEY` | **obrigatória para analisar** | Chave da API. O `doctor` confere se ela existe e se é válida, com uma chamada barata a `models.retrieve`. |
| `CLAUDE_MODEL` | `claude-opus-5-5` | |
| `CLAUDE_EFFORT` | `medium` | `low` / `medium` / `high` / `xhigh` / `max` |
| `ANALYZE_AFTER_TRANSCRIBE` | `true` | Enfileira a análise sozinha depois da transcrição. |

---

## 9. Telas e endpoints novos

> Desenho original, com HTMX. Hoje as telas são React e os endpoints ficam em `/api/admin` (veja a seção 13.1).

O `main.py` é dividido em routers: `app/routes/videos.py`, `jobs.py`, `review.py` e `catalog.py`. O menu passa a ter **Vídeos · Fila · Revisão (N) · Carros · Galpões · Pessoas**.

| Método | Rota | Descrição |
|---|---|---|
| POST | `/videos/analyze` | Form com `ids` dos vídeos transcritos: enfileira os `analyze`. |
| GET | `/videos/analyze/estimate` | Estimativa de custo para os `ids`. |
| POST | `/videos/{yid}/analyze` | Form com `force`: enfileira a análise de um vídeo. |
| GET | `/review` | Fila de revisão. |
| GET | `/review/{yid}` | Revisão de um vídeo. |
| POST | `/suggestions/{id}` | Edita `payload` ou `state` (HTMX). |
| POST | `/review/{yid}/link` | Muda o vínculo de um grupo (`group_key`, `car_id` ou "novo"). |
| POST | `/review/{yid}/approve` | Aprova o vídeo (seção 6.3). |
| POST | `/review/{yid}/reject` | Rejeita a análise. |
| GET | `/cars`, `/partials/cars` | Galeria ou tabela, com filtros. |
| GET/POST | `/cars/new`, `/cars/{id}`, `/cars/{id}/edit` | Ficha e edição manual. |
| POST | `/cars/{id}/merge` | Mescla com outro carro. |
| GET/POST | `/cars/{id}/frames`, `/cars/{id}/cover` | Gera os frames candidatos e escolhe a foto. |
| GET | `/cars/search?q=` | Autocomplete por nome e alias (usado na revisão). |
| GET | `/warehouses`, `/warehouses/{id}` | Galpões. |
| GET | `/people`, `/people/{id}` | Pessoas. |
| GET | `/media/cars/{car_id}/{file}` | Frames locais. |

---

## 10. CLI

```
uv run python -m app.cli apply-corrections [--youtube-id <id>]   # reaplica corrections.txt às transcrições
uv run python -m app.cli analyze <youtube_id> [--force]          # analisa e mostra sugestões e custo
uv run python -m app.cli recompute-states                        # recalcula status/galpão de todos os carros
```

> O `recompute-states` não foi implementado: o estado é recalculado a cada aprovação, edição, mesclagem ou exclusão.
> Vieram depois o `merge-warehouses`, o `release-media`, o `migrate-to-postgres`, o `backup`, o `restore-backup` e o `create-readonly-user`.

O `apply-corrections` reescreve `transcript.json`, `.txt` e `.srt` e os `TranscriptSegment`s com o `corrections.txt` atual, sem rodar o Whisper. Ele deve rodar **antes** da análise, porque as citações são comparadas com a transcrição.

---

## 11. Marcos de implementação

0. **`apply-corrections`** (pequeno, independente).
1. **Base:** models novos, novos status do vídeo, `config.py` (variáveis e tabela de preços), dependência `anthropic` e checagem da chave no `doctor`.
2. **Extração:** `extractor.py` (prompt, schema, chamada, validação, custo) e o comando `analyze`. **Ajustar o prompt em 3 a 5 vídeos reais** e conferir as citações, os vínculos e o custo antes de seguir.
3. **Catálogo:** `catalog.py` com aprovação, propagação, mesclagem e `recompute_car_state`.
4. **Revisão:** telas `/review`.
5. **Fila:** worker com duas pistas, job `analyze`, encadeamento no pipeline, "Analisar selecionados" com estimativa.
6. **Telas do catálogo:** carros, ficha com linha do tempo, galpões e pessoas. Divisão do `main.py` em routers.
7. **Fotos e acabamento:** frames, foto principal, cadastro manual e ajustes de UX.

---

## 12. Critérios de aceite

- [ ] Nenhum carro, evento, galpão ou pessoa entra no catálogo sem passar por "Aprovar vídeo" ou por uma edição manual na ficha.
- [ ] Todo `CarEvent` tem `video_id`, `timestamp_s` e uma `quote` que existe na transcrição. Clicar no timestamp abre o YouTube no trecho certo (±1 trecho).
- [ ] Um campo não citado fica vazio. Uma análise nunca apaga dado do catálogo.
- [ ] Cada `Analysis` registra o modelo, os tokens (inclusive os de cache) e o custo em US$. A fila de revisão mostra o total gasto.
- [ ] Depois de aprovar o vídeo A, analisar o vídeo B que cita os mesmos carros os vincula aos carros existentes (`car:N`), sem criar duplicatas.
- [ ] Dois vídeos não revisados que citam o mesmo carro novo: o segundo aponta para o `pending` do primeiro. Aprovar o primeiro remapeia o segundo.
- [ ] Aprovar um vídeo recente (status `restored`) e depois um antigo (status `in_restoration`) mantém o status atual `restored`, e a linha do tempo mostra os dois em ordem.
- [ ] Mesclar dois carros move os aliases, os eventos e as sugestões e recalcula o estado.
- [ ] "Processar selecionados" em 3 vídeos novos baixa, transcreve e analisa, com transcrição e análise rodando em paralelo, e os vídeos aparecem em `/review`.
- [ ] Rodar `analyze` sem `--force` num vídeo já analisado não chama a API.
- [ ] Uma falha da API deixa o job `failed` com mensagem em pt-BR, e "Tentar de novo" funciona.

---

## 13. Decisões da implementação

O que mudou ou foi detalhado em relação ao texto acima durante a implementação (29 e 30/10/2026):

- **Effort `medium`** em vez de `high`. Nos testes do marco 2, o `high` custou US$ 0,48 num vídeo de 31 min e o `medium` US$ 0,29 num de 33 min, com a mesma qualidade de vínculos. O canal inteiro deve custar uns US$ 600.
- **Resposta gravada antes de tudo.** O `analysis.json` é gravado assim que a resposta do Claude chega, antes da conversão em sugestões. Se algo falhar depois, uma nova tentativa reaproveita o arquivo e não paga a API de novo.
- **Vínculo como `car_update`.** Cada carro vinculado a um carro existente ou pendente gera um `car_update`, mesmo sem campos novos. É ele que leva o `link_confidence` e o `link_reason` que a revisão mostra.
- **Aprovar um vídeo também aprova os carros pendentes que ele cita.** Se o vídeo B aponta para um carro novo proposto no vídeo A, aprovar B cria esse carro, a partir da identificação proposta em A. As sugestões restantes de A passam a apontar para o carro criado.
- **Status preservado.** Um passo pulado (o arquivo já existia e não houve `force`) nunca faz o vídeo voltar no pipeline. Por exemplo, "baixar de novo" num vídeo revisado mantém o status "revisado". Reanalisar um vídeo já revisado é bloqueado, porque duplicaria eventos.
- **Rotas divididas:** `app/main.py` só cria o app. As rotas ficam em `app/routes/{videos,queue,review,catalog}.py`, e as peças comuns em `app/web.py`.
- **Fotos:** os frames são extraídos **sob demanda**, quando a imagem é pedida, e ficam em cache em `<MEDIA_DIR>/cars/<id>/frames/`. Para cada evento, o app oferece três frames: no momento da citação e 2 s e 5 s depois. Sem foto escolhida, o carro usa a thumbnail do vídeo mais recente em que aparece. Na mesclagem, a foto do carro removido é copiada para a pasta do que fica.
- **"Galpão" virou "local" (prompt `2026-10-30.2`).** O lugar onde um carro está varia muito: galpões, o sítio/museu da coleção (que tem galpões dentro), garagens e oficinas, próprias ou de terceiros. A tabela continua `Warehouse` no código, mas a interface mostra **Locais**. O prompt aceita qualquer lugar onde um carro da coleção esteja, e um galpão dentro do sítio/museu leva isso no nome ("Museu – galpão 2"). Só ficam de fora lugares citados sem nenhum carro lá.
- **Testes sem tocar no catálogo real:** cada marco foi testado numa cópia do banco, feita com a API de backup do SQLite, para respeitar a regra 1. Os testes de API custaram uns US$ 1,15 no total.

### 13.1 Mudanças posteriores (29/11 a 05/12/2026)

Depois da Fase 2, a camada web, o banco e o tratamento da mídia mudaram. As seções 6.2, 7.4, 9 e 10 e as decisões
"Rotas divididas" e "Fotos" acima descrevem o desenho original. O estado atual está no [CLAUDE.md](../CLAUDE.md):

- **PostgreSQL e app público.** O banco passou a ser um PostgreSQL 17 na VPS (Coolify), acessado do PC pelo Tailscale.
  O SQLite (`data/app.db`) ficou só como origem da migração (`cli migrate-to-postgres`). O catálogo também é publicado
  num site somente leitura: o container `api` (`PUBLIC_MODE=true`, rotas `/api` em `routes/api.py`, usuário
  `catalog_reader`) e o container `frontend` (React + nginx).
- **Admin em React, no lugar do HTMX.** O Jinja2, o HTMX e as rotas `app/routes/{videos,queue,review,catalog}.py`
  e `app/web.py` foram removidos. O admin é uma API JSON em `/api/admin` (`routes/admin/`: `videos`, `jobs`,
  `review`, `catalog` e `backup`, com os modelos em `admin_schemas.py`). As telas ficam em `frontend/src/admin`,
  compiladas com `npm run build:admin` e servidas pelo FastAPI. As URLs das telas são as mesmas de antes.
  Os conflitos voltam como `409 {"detail": ...}`.
- **Foto no banco.** A foto principal fica na tabela `CarPhoto` e é servida em `/api/cars/<id>/photo`, porque o app
  público não tem os vídeos. Os caminhos de arquivos gravados no banco são relativos a `MEDIA_DIR`.
- **Vídeo apagado após a revisão.** Os frames não são mais só sob demanda. Ao aprovar um vídeo,
  `frames.release_video_media` extrai os frames de todos os eventos (0, +2 s e +5 s), grava-os em
  `<MEDIA_DIR>/videos/<youtube_id>/frames/` e apaga `video.mp4` e `audio.m4a`. Se algum frame falhar, o vídeo
  é mantido. O cache antigo em `<MEDIA_DIR>/cars/<id>/frames/` ainda é lido. Para os vídeos revisados antes
  dessa mudança, use `cli release-media`.
- **Locais duplicados.** `catalog.merge_warehouses` (pela página do local ou pelo `cli merge-warehouses`) passa
  os carros, os eventos e as sugestões para o local que fica.
- **Separar fichas.** `catalog.move_event` e `catalog.move_alias` passam um evento ou um alias para outro carro,
  e o estado dos dois carros é recalculado.
- **Vídeos exclusivos para membros.** `Video.members_only` é marcado pelo sync (`availability`) ou por um download
  recusado. Esses vídeos não entram na fila sem `YTDLP_COOKIES_BROWSER`.
- **Backup manual.** O backup diário em container foi substituído pelo menu Backup do admin (`cli backup` e
  `cli restore-backup`), que grava um SQLite com todas as tabelas em `backups/`.
- **Testes.** `tests/` testa a API do admin num PostgreSQL descartável (`TEST_DATABASE_URL`), nunca no banco do `.env`.
