"""Transcrição do áudio com faster-whisper."""

import importlib.util
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import delete
from sqlmodel import Session, select

from app.config import PROJECT_DIR, get_settings
from app.models import Transcript, TranscriptSegment, Video, now
from app.services import CancelFn, JobCanceled, ProgressFn, paths
from app.services.downloader import require_ffmpeg

SAMPLE_RATE = 16000
CORRECTIONS_FILE = PROJECT_DIR / "corrections.txt"

_model = None


def load_corrections(path: Path = CORRECTIONS_FILE) -> list[tuple[re.Pattern, str]]:
    """Lê as linhas 'errado -> certo' do corrections.txt.

    Linhas que começam com 're:' são expressões regulares (para trocas que dependem do contexto).
    """
    if not path.exists():
        return []
    rules = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if "->" not in line:
            continue
        wrong, right = (part.strip() for part in line.split("->", 1))
        if wrong.startswith("re:"):
            rules.append((re.compile(wrong[3:].strip()), right))
        elif wrong:
            rules.append((re.compile(rf"\b{re.escape(wrong)}\b", re.IGNORECASE), right))
    return rules


def apply_corrections(text: str, rules: list[tuple[re.Pattern, str]]) -> str:
    for pattern, replacement in rules:
        text = pattern.sub(replacement, text)
    return text


def load_audio(path: Path) -> np.ndarray:
    """Decodifica com o ffmpeg para PCM mono 16 kHz (evita depender da versão do PyAV)."""
    cmd = [
        require_ffmpeg(), "-nostdin", "-loglevel", "error", "-i", str(path),
        "-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "-",
    ]  # fmt: skip
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg falhou ao ler o áudio: {result.stderr.decode(errors='replace')[-500:]}")
    return np.frombuffer(result.stdout, np.int16).astype(np.float32) / 32768.0


def _add_cuda_dll_dirs() -> None:
    """No Windows, expõe as DLLs dos pacotes nvidia-cublas/cudnn ao ctranslate2."""
    if os.name != "nt":
        return
    for package in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            spec = importlib.util.find_spec(package)
        except ModuleNotFoundError:
            continue
        for location in (spec.submodule_search_locations or []) if spec else []:
            bin_dir = Path(location) / "bin"
            if bin_dir.is_dir():
                os.add_dll_directory(str(bin_dir))
                os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"


def load_model(model_name: str | None = None, device: str | None = None, compute_type: str | None = None):
    _add_cuda_dll_dirs()
    # o Windows sem modo desenvolvedor não cria symlinks; o cache do Hugging Face funciona mesmo assim
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    from faster_whisper import WhisperModel

    settings = get_settings()
    return WhisperModel(
        model_name or settings.whisper_model,
        device=device or settings.whisper_device,
        compute_type=compute_type or settings.whisper_compute_type,
    )


def get_model():
    """Modelo carregado uma vez por processo."""
    global _model
    if _model is None:
        _model = load_model()
    return _model


MIN_CHUNK_S = 5  # a partir daqui, quebra o trecho no fim de frase/vírgula
MAX_CHUNK_S = 12  # nenhum trecho passa disso (quebra entre palavras)
MAX_GAP_S = 1.5  # silêncio entre palavras que sempre inicia um trecho novo


def split_segment(seg) -> list[dict[str, Any]]:
    """Quebra um segmento longo em trechos curtos, usando os timestamps das palavras.

    O large-v3-turbo costuma devolver segmentos de quase um minuto, o que torna os
    links de timestamp pouco úteis.
    """
    words = seg.words or []
    if not words:
        text = seg.text.strip()
        return [{"start": round(seg.start, 2), "end": round(seg.end, 2), "text": text}] if text else []
    chunks: list[dict[str, Any]] = []
    current: list = []
    for word in words:
        if current and word.start - current[-1].end > MAX_GAP_S:
            chunks.append(current)
            current = []
        current.append(word)
        duration = word.end - current[0].start
        at_pause = word.word.rstrip().endswith((".", "?", "!", ","))
        if duration >= MAX_CHUNK_S or (duration >= MIN_CHUNK_S and at_pause):
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)
    result = []
    for chunk in chunks:
        text = "".join(w.word for w in chunk).strip()
        if text:
            result.append({"start": round(chunk[0].start, 2), "end": round(chunk[-1].end, 2), "text": text})
    return result


def _ts(seconds: float, sep: str = ".") -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def to_txt(segments: list[dict[str, Any]]) -> str:
    return "".join(f"[{_ts(s['start'])[:8]}] {s['text']}\n" for s in segments)


def to_srt(segments: list[dict[str, Any]]) -> str:
    blocks = [
        f"{i}\n{_ts(s['start'], ',')} --> {_ts(s['end'], ',')}\n{s['text']}\n"
        for i, s in enumerate(segments, start=1)
    ]
    return "\n".join(blocks)


def save_transcript(session: Session, video: Video, data: dict[str, Any]) -> Transcript:
    """Grava Transcript + segmentos numa única transação (substitui os anteriores)."""
    json_path, txt_path, srt_path = paths.transcript_paths(video.youtube_id)
    transcript = session.exec(select(Transcript).where(Transcript.video_id == video.id)).first()
    if transcript:
        session.execute(delete(TranscriptSegment).where(TranscriptSegment.transcript_id == transcript.id))
    else:
        transcript = Transcript(
            video_id=video.id, model="", language="", json_path="", txt_path="", srt_path=""
        )
    segments = data["segments"]
    transcript.model = data.get("model", "")
    transcript.language = data.get("language", "pt")
    transcript.language_probability = data.get("language_probability")
    transcript.compute_type = data.get("compute_type")
    transcript.audio_duration_s = data.get("duration")
    transcript.processing_s = data.get("processing_s")
    transcript.json_path = paths.relative_to_media(json_path)
    transcript.txt_path = paths.relative_to_media(txt_path)
    transcript.srt_path = paths.relative_to_media(srt_path)
    transcript.text = " ".join(s["text"] for s in segments)
    transcript.created_at = now()
    session.add(transcript)
    session.flush()
    session.add_all(
        TranscriptSegment(transcript_id=transcript.id, idx=i, start=s["start"], end=s["end"], text=s["text"])
        for i, s in enumerate(segments)
    )
    session.commit()
    session.refresh(transcript)
    return transcript


def write_transcript_files(youtube_id: str, data: dict[str, Any]) -> None:
    json_path, txt_path, srt_path = paths.transcript_paths(youtube_id)
    paths.atomic_write_text(txt_path, to_txt(data["segments"]))
    paths.atomic_write_text(srt_path, to_srt(data["segments"]))
    # o JSON por último: a existência dele marca a transcrição como concluída
    paths.atomic_write_text(json_path, json.dumps(data, ensure_ascii=False, indent=2))


def reapply_corrections(session: Session, video: Video) -> int:
    """Reaplica o corrections.txt a uma transcrição existente, sem rodar o Whisper.

    Devolve quantos trechos mudaram.
    """
    json_path = paths.transcript_paths(video.youtube_id).json
    if not json_path.exists():
        return 0
    data = json.loads(json_path.read_text(encoding="utf-8"))
    rules = load_corrections()
    changed = 0
    for seg in data["segments"]:
        fixed = apply_corrections(seg["text"], rules)
        if fixed != seg["text"]:
            seg["text"] = fixed
            changed += 1
    if changed:
        write_transcript_files(video.youtube_id, data)
        save_transcript(session, video, data)
    return changed


def transcribe(
    session: Session,
    video: Video,
    force: bool = False,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> Transcript:
    settings = get_settings()
    yid = video.youtube_id
    json_path = paths.transcript_paths(yid).json

    if json_path.exists() and not force:
        if on_progress:
            on_progress(1.0, "Transcrição já existe; passo pulado")
        return save_transcript(session, video, json.loads(json_path.read_text(encoding="utf-8")))

    audio = paths.audio_path(yid)
    if not audio.exists():
        raise FileNotFoundError("Áudio não encontrado. Baixe o vídeo antes de transcrever.")

    if on_progress:
        on_progress(0.0, "Carregando o modelo Whisper…")
    model = get_model()
    started = time.monotonic()
    segments_iter, info = model.transcribe(
        load_audio(audio),
        language="pt",
        vad_filter=True,
        beam_size=5,
        condition_on_previous_text=False,
        word_timestamps=True,
        initial_prompt=settings.whisper_initial_prompt or None,
    )
    duration = info.duration or 0
    corrections = load_corrections()
    segments: list[dict[str, Any]] = []
    for seg in segments_iter:
        if should_cancel and should_cancel():
            raise JobCanceled()
        for chunk in split_segment(seg):
            chunk["text"] = apply_corrections(chunk["text"], corrections)
            segments.append(chunk)
        if on_progress and duration:
            on_progress(
                min(seg.end / duration, 0.99),
                f"Transcrevendo {_ts(seg.end)[:8]} de {_ts(duration)[:8]}",
            )

    data = {
        "youtube_id": yid,
        "model": settings.whisper_model,
        "compute_type": settings.whisper_compute_type,
        "language": info.language,
        "language_probability": round(info.language_probability, 4),
        "duration": round(duration, 2),
        "processing_s": round(time.monotonic() - started, 1),
        "created_at": now().isoformat(timespec="seconds"),
        "segments": segments,
    }
    write_transcript_files(yid, data)
    transcript = save_transcript(session, video, data)
    if on_progress:
        on_progress(1.0, f"Transcrição concluída: {len(segments)} trechos")
    return transcript
