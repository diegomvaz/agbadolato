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

- [ ] **Fase 1 — Coleta e transcrição**
  - [ ] Sincronizar a lista de vídeos do canal
  - [ ] Tela de seleção de vídeos
  - [ ] Download (yt-dlp) e extração de áudio (ffmpeg)
  - [ ] Transcrição com faster-whisper (pt, com timestamps)
  - [ ] Visualização da transcrição
- [ ] **Fase 2 — Catálogo com IA**
  - [ ] Extração de carros e eventos com o Claude
  - [ ] Fila de revisão (aprovar / editar / mesclar)
  - [ ] Galeria, tabela e ficha do carro com linha do tempo
  - [ ] Galpões e funcionários

## Stack

Python 3.12 · uv · FastAPI · Jinja2 + HTMX + Tailwind · SQLite/SQLModel · yt-dlp · ffmpeg · faster-whisper (CUDA) · API do Claude

## Pré-requisitos (Windows)

- Python 3.12+ e [uv](https://docs.astral.sh/uv/)
- ffmpeg no PATH: `winget install ffmpeg`
- GPU NVIDIA com driver atualizado, mais cuDNN e cuBLAS compatíveis com o faster-whisper
- *(Fase 2)* chave da API da Anthropic

## Configuração

Crie um `.env` a partir do `.env.example`. A variável principal é `MEDIA_DIR`, a pasta onde ficam vídeos, áudios e transcrições (em `<MEDIA_DIR>\videos\<youtube_id>\`).

> ⚠️ Não use uma pasta sincronizada pelo OneDrive para `MEDIA_DIR`: os vídeos ocupam muitos GB.

## Uso (previsto)

```bash
uv sync
uv run fastapi dev app/main.py
# abrir http://localhost:8000
```

## Aviso

Os vídeos são baixados apenas para uso pessoal e de análise. O catálogo não republica o conteúdo e sempre aponta para o vídeo original no YouTube.

Veja o [CLAUDE.md](CLAUDE.md) para a arquitetura, o modelo de dados e as regras do projeto.
