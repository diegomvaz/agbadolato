"""Diagnóstico do ambiente (`python -m app.cli doctor`)."""

import shutil
import subprocess
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import text

from app.config import get_settings


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str


def check_ffmpeg() -> CheckResult:
    exe = shutil.which("ffmpeg")
    if not exe:
        return CheckResult("ffmpeg", False, "não encontrado no PATH — instale com `winget install ffmpeg`")
    out = subprocess.run([exe, "-version"], capture_output=True, text=True).stdout
    return CheckResult("ffmpeg", True, out.splitlines()[0] if out else exe)


def check_ytdlp() -> CheckResult:
    from yt_dlp.version import __version__

    try:
        age = (date.today() - datetime.strptime(__version__[:10], "%Y.%m.%d").date()).days
    except ValueError:
        return CheckResult("yt-dlp", True, __version__)
    if age > 60:
        return CheckResult(
            "yt-dlp", False, f"{__version__} tem {age} dias — atualize: `uv lock --upgrade-package yt-dlp && uv sync`"
        )
    return CheckResult("yt-dlp", True, __version__)


def check_media_dir() -> CheckResult:
    try:
        media = get_settings().media
    except Exception as e:  # validação do .env
        return CheckResult("MEDIA_DIR", False, str(e))
    probe = media / ".write_test"
    try:
        probe.write_text("ok")
        probe.unlink()
    except OSError as e:
        return CheckResult("MEDIA_DIR", False, f"{media} sem permissão de escrita: {e}")
    free_gb = shutil.disk_usage(media).free / 1024**3
    return CheckResult("MEDIA_DIR", True, f"{media} ({free_gb:.0f} GB livres)")


def check_database() -> CheckResult:
    from app.db import get_engine, init_db

    try:
        init_db()
        engine = get_engine()
        with engine.connect() as conn:
            if engine.dialect.name == "sqlite":
                mode = conn.execute(text("PRAGMA journal_mode")).scalar()
                return CheckResult("Banco", mode == "wal", f"SQLite {get_settings().db_file} (journal_mode={mode})")
            version = conn.execute(text("SHOW server_version")).scalar()
    except Exception as e:
        return CheckResult("Banco", False, str(e))
    url = engine.url.render_as_string(hide_password=True)
    return CheckResult("Banco", True, f"PostgreSQL {version} ({url})")


def check_gpu() -> CheckResult:
    settings = get_settings()
    if settings.whisper_device != "cuda":
        return CheckResult("GPU", True, f"WHISPER_DEVICE={settings.whisper_device} (GPU não usada)")
    try:
        import numpy as np

        from app.services.transcriber import load_model

        model = load_model("tiny", device="cuda", compute_type=settings.whisper_compute_type)
        segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language="pt")
        list(segments)
        import ctranslate2

        count = ctranslate2.get_cuda_device_count()
    except Exception as e:
        return CheckResult(
            "GPU", False, f"{e} — confira o driver da NVIDIA (precisa suportar CUDA 12) e o `uv sync`"
        )
    return CheckResult("GPU", True, f"CUDA ok ({count} GPU, compute_type={settings.whisper_compute_type})")


def check_claude() -> CheckResult:
    """Confere a chave e o modelo consultando os dados do modelo (não consome créditos)."""
    import anthropic

    from app.services.claude import MissingApiKey, get_client

    model = get_settings().claude_model
    try:
        info = get_client().models.retrieve(model)
    except MissingApiKey as e:
        return CheckResult("Claude API", False, f"{e} Crie a chave em console.anthropic.com.")
    except anthropic.AuthenticationError:
        return CheckResult("Claude API", False, "chave inválida — confira ANTHROPIC_API_KEY no .env")
    except anthropic.PermissionDeniedError:
        return CheckResult("Claude API", False, "a chave não tem permissão para usar a API")
    except anthropic.NotFoundError:
        return CheckResult("Claude API", False, f"modelo '{model}' não encontrado — confira CLAUDE_MODEL no .env")
    except anthropic.APIConnectionError:
        return CheckResult("Claude API", False, "sem conexão com api.anthropic.com")
    except anthropic.APIStatusError as e:
        return CheckResult("Claude API", False, f"erro {e.status_code}: {e.message}")
    return CheckResult("Claude API", True, f"{info.display_name} ({info.id}), effort={get_settings().claude_effort}")


def doctor() -> list[CheckResult]:
    return [check_ffmpeg(), check_ytdlp(), check_media_dir(), check_database(), check_gpu(), check_claude()]
