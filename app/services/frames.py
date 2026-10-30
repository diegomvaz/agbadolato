"""Frames do vídeo local para a foto principal dos carros (só uso local, nada é publicado)."""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from sqlmodel import Session, select

from app.models import Car, CarEvent, Video
from app.services import paths
from app.services.downloader import require_ffmpeg

# o carro costuma aparecer na imagem logo depois de ser citado
OFFSETS_S = (0, 2, 5)
MAX_EVENTS = 12
FRAME_NAME = re.compile(r"^(?P<yid>[A-Za-z0-9_-]{6,20})_(?P<t>\d+)\.jpg$")


def frame_name(youtube_id: str, t: int) -> str:
    return f"{youtube_id}_{t}.jpg"


def frame_path(car_id: int, youtube_id: str, t: int) -> Path:
    return paths.car_dir(car_id) / "frames" / frame_name(youtube_id, t)


def extract_frame(car_id: int, youtube_id: str, t: int) -> Path | None:
    """Extrai (uma vez) o frame do segundo `t` do video.mp4 local. None se o vídeo não estiver no disco."""
    target = frame_path(car_id, youtube_id, t)
    if target.exists():
        return target
    video = paths.video_path(youtube_id)
    if not video.exists():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.stem + ".tmp.jpg")
    cmd = [
        require_ffmpeg(), "-nostdin", "-loglevel", "error", "-y",
        "-ss", str(t), "-i", str(video), "-frames:v", "1", "-vf", "scale=960:-2", "-q:v", "3", str(tmp),
    ]  # fmt: skip
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        return None
    tmp.replace(target)
    return target


@dataclass
class FrameGroup:
    event: CarEvent
    video: Video
    times: list[int]
    available: bool  # o video.mp4 está no disco


def candidates(session: Session, car: Car) -> list[FrameGroup]:
    """Momentos candidatos a foto: os eventos mais recentes do carro, com alguns segundos de folga."""
    events = session.exec(
        select(CarEvent)
        .where(CarEvent.car_id == car.id)
        .order_by(CarEvent.event_date.desc(), CarEvent.timestamp_s)
    ).all()
    videos = {v.id: v for v in session.exec(select(Video).where(Video.id.in_({e.video_id for e in events})))}
    groups: list[FrameGroup] = []
    seen: set[tuple[int, int]] = set()
    for e in events:
        key = (e.video_id, e.timestamp_s)
        if key in seen:
            continue
        seen.add(key)
        video = videos[e.video_id]
        groups.append(
            FrameGroup(
                event=e,
                video=video,
                times=[e.timestamp_s + off for off in OFFSETS_S],
                available=paths.video_path(video.youtube_id).exists(),
            )
        )
        if len(groups) >= MAX_EVENTS:
            break
    return groups


def media_file(car_id: int, relative: str) -> Path | None:
    """Arquivo dentro de <MEDIA_DIR>/cars/<car_id>/, sem permitir sair da pasta."""
    base = paths.car_dir(car_id).resolve()
    target = (base / relative).resolve()
    if base not in target.parents or not target.is_file():
        return None
    return target
