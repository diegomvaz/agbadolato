"""Frames do vídeo local para a foto principal dos carros (só uso local, nada é publicado).

O video.mp4 só fica no disco até a revisão: ao aprovar, os frames dos eventos são guardados
em <MEDIA_DIR>/videos/<youtube_id>/frames/ e o vídeo e o áudio são apagados (release_video_media).
"""

import re
import subprocess
from dataclasses import dataclass, field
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


def frame_path(youtube_id: str, t: int) -> Path:
    """Cache do frame, por vídeo: continua valendo depois que o video.mp4 é apagado e se o carro for mesclado."""
    return paths.video_dir(youtube_id) / "frames" / frame_name(youtube_id, t)


def legacy_frame_path(car_id: int, youtube_id: str, t: int) -> Path:
    """Cache antigo, por carro (de antes de os vídeos serem apagados após a revisão)."""
    return paths.car_dir(car_id) / "frames" / frame_name(youtube_id, t)


def cached_frame(car_id: int | None, youtube_id: str, t: int) -> Path | None:
    candidates = [frame_path(youtube_id, t)]
    if car_id is not None:
        candidates.append(legacy_frame_path(car_id, youtube_id, t))
    return next((p for p in candidates if p.exists()), None)


def extract_frame(car_id: int | None, youtube_id: str, t: int) -> Path | None:
    """Frame do segundo `t`: do cache ou extraído (uma vez) do video.mp4 local. None se não houver nenhum dos dois."""
    cached = cached_frame(car_id, youtube_id, t)
    if cached is not None:
        return cached
    video = paths.video_path(youtube_id)
    if not video.exists():
        return None
    target = frame_path(youtube_id, t)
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
class ReleaseResult:
    frames: int = 0
    failed: list[int] = field(default_factory=list)  # segundos que ficaram sem frame
    removed: bool = False


def release_video_media(session: Session, video: Video) -> ReleaseResult:
    """Depois da revisão: guarda os frames de todos os eventos do vídeo e apaga video.mp4 e audio.m4a.

    Se algum frame não puder ser extraído, o vídeo fica no disco e nada se perde. Um frame depois
    do fim do vídeo (citação nos últimos segundos + 5 s) não impede a exclusão.
    """
    result = ReleaseResult()
    yid = video.youtube_id
    if paths.video_path(yid).exists():
        events = session.exec(select(CarEvent).where(CarEvent.video_id == video.id)).all()
        for t in sorted({e.timestamp_s + off for e in events for off in OFFSETS_S}):
            if extract_frame(None, yid, t) is not None:
                result.frames += 1
            elif video.duration_s is None or t < video.duration_s - 1:
                result.failed.append(t)
    if not result.failed:
        paths.remove_media(paths.video_dir(yid))
        result.removed = True
    return result


@dataclass
class FrameGroup:
    event: CarEvent
    video: Video
    times: list[int]
    available: bool  # o video.mp4 está no disco ou algum frame já foi guardado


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
        times = [e.timestamp_s + off for off in OFFSETS_S]
        available = paths.video_path(video.youtube_id).exists() or any(
            cached_frame(car.id, video.youtube_id, t) for t in times
        )
        groups.append(FrameGroup(event=e, video=video, times=times, available=available))
        if len(groups) >= MAX_EVENTS:
            break
    return groups
