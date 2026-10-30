"""Caminhos padronizados em <MEDIA_DIR>/videos/<youtube_id>/."""

from pathlib import Path
from typing import NamedTuple

from app.config import get_settings


class TranscriptPaths(NamedTuple):
    json: Path
    txt: Path
    srt: Path


def video_dir(youtube_id: str) -> Path:
    return get_settings().media_dir / "videos" / youtube_id


def video_path(youtube_id: str) -> Path:
    return video_dir(youtube_id) / "video.mp4"


def audio_path(youtube_id: str) -> Path:
    return video_dir(youtube_id) / "audio.m4a"


def metadata_path(youtube_id: str) -> Path:
    return video_dir(youtube_id) / "metadata.json"


def transcript_paths(youtube_id: str) -> TranscriptPaths:
    d = video_dir(youtube_id)
    return TranscriptPaths(d / "transcript.json", d / "transcript.txt", d / "transcript.srt")


def car_dir(car_id: int) -> Path:
    """Fotos de um carro do catálogo: <MEDIA_DIR>/cars/<car_id>/."""
    return get_settings().media_dir / "cars" / str(car_id)


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    tmp.replace(path)


def remove_media(directory: Path) -> None:
    """Apaga vídeo, áudio e arquivos parciais (.part, .ytdl, .tmp) da pasta."""
    if not directory.exists():
        return
    for p in directory.iterdir():
        if p.is_file() and (
            p.name.startswith(("video.", "audio.")) or p.suffix in {".part", ".ytdl", ".tmp"}
        ):
            p.unlink(missing_ok=True)
