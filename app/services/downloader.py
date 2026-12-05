"""Download do vídeo (yt-dlp) e extração do áudio (ffmpeg)."""

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadCancelled

from app.config import get_settings
from app.services import CancelFn, JobCanceled, ProgressFn, paths
from app.services.youtube import watch_url, ydl_options

DOWNLOAD_SHARE = 0.9  # fração do progresso reservada ao download; o resto é a extração do áudio

# Como biblioteca, o yt-dlp não tenta de novo quando a conexão falha (o padrão é 0; na linha de comando
# é 10): uma pausa do servidor do YouTube derrubava o download inteiro. Blocos de 10 MB evitam que o
# YouTube "trave" uma conexão longa, e cada nova tentativa retoma de onde parou.
NETWORK_OPTIONS: dict[str, Any] = {
    "retries": 10,
    "fragment_retries": 10,
    "file_access_retries": 10,  # o Windows (antivírus) às vezes segura o arquivo por um instante
    "socket_timeout": 30,
    "http_chunk_size": 10 * 1024 * 1024,
    "retry_sleep_functions": {"http": lambda n: min(2**n, 30), "fragment": lambda n: min(2**n, 30)},
}


def _cleanup(directory: Path) -> None:
    """Apaga o que sobrou de um download que falhou, sem esconder o erro original.

    No Windows o yt-dlp (ou o antivírus) pode ainda estar com o .part aberto; tenta algumas vezes
    e, se não der, deixa o arquivo (o próximo download o apaga antes de começar).
    """
    for attempt in range(5):
        try:
            paths.remove_media(directory)
            return
        except OSError:
            time.sleep(0.5 * (attempt + 1))


def _format_selector(height: int) -> str:
    return (
        f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]"
        f"/b[height<={height}][ext=mp4]"
        f"/bv*[height<={height}]+ba"
        f"/b[height<={height}]"
    )


def _fmt_bytes(n: float | None) -> str:
    if not n:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024
    return f"{n:.1f} TB".replace(".", ",")


def read_metadata(youtube_id: str) -> dict[str, Any]:
    path = paths.metadata_path(youtube_id)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def require_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise FileNotFoundError("ffmpeg não encontrado no PATH. Instale com `winget install ffmpeg`.")
    return exe


def extract_audio(video: Path, audio: Path) -> None:
    """Copia a trilha de áudio do mp4; se não for AAC, reencoda."""
    ffmpeg = require_ffmpeg()
    tmp = audio.with_name("audio.tmp.m4a")
    base = [ffmpeg, "-y", "-loglevel", "error", "-i", str(video), "-vn"]
    result = subprocess.run([*base, "-c:a", "copy", str(tmp)], capture_output=True, text=True)
    if result.returncode != 0:
        result = subprocess.run(
            [*base, "-c:a", "aac", "-b:a", "128k", str(tmp)], capture_output=True, text=True
        )
    if result.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg falhou ao extrair o áudio: {result.stderr.strip()[-500:]}")
    tmp.replace(audio)


def download(
    youtube_id: str,
    force: bool = False,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> dict[str, Any]:
    """Baixa video.mp4, grava metadata.json e extrai audio.m4a. Devolve o metadata."""
    settings = get_settings()
    directory = paths.video_dir(youtube_id)
    video = paths.video_path(youtube_id)
    audio = paths.audio_path(youtube_id)

    if not force and video.exists() and audio.exists():
        if on_progress:
            on_progress(1.0, "Arquivos já existem; download pulado")
        return read_metadata(youtube_id)

    require_ffmpeg()
    directory.mkdir(parents=True, exist_ok=True)
    paths.remove_media(directory)

    expected_total = 0
    finished_bytes = 0

    def hook(d: dict[str, Any]) -> None:
        nonlocal finished_bytes
        if should_cancel and should_cancel():
            raise DownloadCancelled("Cancelado pelo usuário")
        if d["status"] == "finished":
            finished_bytes += d.get("total_bytes") or d.get("downloaded_bytes") or 0
            return
        if d["status"] != "downloading" or not on_progress:
            return
        current = d.get("downloaded_bytes") or 0
        file_total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        if expected_total:
            fraction = (finished_bytes + current) / expected_total
        else:
            fraction = current / file_total if file_total else 0
        fraction = min(fraction, 0.99)
        on_progress(
            fraction * DOWNLOAD_SHARE,
            f"Baixando {fraction:.0%} — {_fmt_bytes(d.get('speed'))}/s",
        )

    opts = ydl_options(
        format=_format_selector(settings.video_max_height),
        merge_output_format="mp4",
        outtmpl=str(directory / "video.%(ext)s"),
        progress_hooks=[hook],
        postprocessors=[{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}],
        overwrites=True,
        **NETWORK_OPTIONS,
    )
    try:
        with YoutubeDL(opts) as ydl:
            if on_progress:
                on_progress(0.0, "Consultando o YouTube…")
            info = ydl.extract_info(watch_url(youtube_id), download=False)
            formats = info.get("requested_formats") or [info]
            expected_total = sum(f.get("filesize") or f.get("filesize_approx") or 0 for f in formats)
            info = ydl.process_ie_result(info, download=True)
            metadata = ydl.sanitize_info(info)
    except DownloadCancelled as e:
        _cleanup(directory)
        raise JobCanceled() from e
    except BaseException:
        _cleanup(directory)
        raise

    if not video.exists():
        paths.remove_media(directory)
        raise RuntimeError("O yt-dlp terminou, mas o arquivo video.mp4 não foi gerado.")

    paths.atomic_write_text(
        paths.metadata_path(youtube_id), json.dumps(metadata, ensure_ascii=False, indent=2)
    )

    if should_cancel and should_cancel():
        paths.remove_media(directory)
        raise JobCanceled()
    if on_progress:
        on_progress(DOWNLOAD_SHARE, "Extraindo o áudio…")
    try:
        extract_audio(video, audio)
    except BaseException:
        paths.remove_media(directory)
        raise
    if on_progress:
        on_progress(1.0, "Download concluído")
    return metadata
