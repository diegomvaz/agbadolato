"""Listagem dos vídeos do canal (yt-dlp, só metadados)."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlmodel import Session, select
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from app.config import get_settings
from app.models import Video, now
from app.services import ProgressFn

SKIP_LIVE_STATUS = {"is_upcoming", "is_live"}
MEMBERS_ONLY_AVAILABILITY = "subscriber_only"
# trechos do erro do yt-dlp para vídeos só para membros (o YouTube responde no idioma pedido)
MEMBERS_ONLY_ERRORS = ("seja membro do canal", "members-only", "join this channel", "subscriber_only")


def is_members_only_error(exc: BaseException) -> bool:
    low = str(exc).lower()
    return any(k in low for k in MEMBERS_ONLY_ERRORS)


def ydl_options(extractor_args: dict[str, Any] | None = None, portuguese: bool = True, **extra: Any) -> dict[str, Any]:
    settings = get_settings()
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "extractor_args": dict(extractor_args or {}),
    }
    if portuguese:
        # sem isso o YouTube devolve títulos traduzidos automaticamente para o inglês
        opts["http_headers"] = {"Accept-Language": "pt-BR,pt;q=0.9"}
        opts["extractor_args"]["youtube"] = {"lang": ["pt"]}
    if settings.ytdlp_cookies_browser:
        opts["cookiesfrombrowser"] = (settings.ytdlp_cookies_browser,)
    opts.update(extra)
    return opts


def watch_url(youtube_id: str) -> str:
    return f"https://www.youtube.com/watch?v={youtube_id}"


def thumbnail_url(youtube_id: str) -> str:
    return f"https://i.ytimg.com/vi/{youtube_id}/mqdefault.jpg"


def _published_at(info: dict[str, Any]) -> datetime | None:
    ts = info.get("timestamp") or info.get("release_timestamp")
    if ts:
        return datetime.fromtimestamp(ts)
    if upload_date := info.get("upload_date"):
        return datetime.strptime(upload_date, "%Y%m%d")
    return None


@dataclass
class SyncResult:
    new: int = 0
    updated: int = 0
    total: int = 0
    skipped_tabs: list[str] = field(default_factory=list)

    def summary(self) -> str:
        text = f"{self.total} vídeos no canal: {self.new} novos, {self.updated} já existentes"
        if self.skipped_tabs:
            text += f" (abas inexistentes: {', '.join(self.skipped_tabs)})"
        return text


def fetch_channel_entries(
    on_progress: ProgressFn | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Devolve {youtube_id: entrada} de todas as abas configuradas e as abas que não existem.

    Cada aba é lida duas vezes: em português, pelos títulos originais, e em inglês, pela data
    aproximada ("2 days ago"), porque o `approximate_date` do yt-dlp só entende inglês.
    """
    settings = get_settings()
    flat = {"extract_flat": "in_playlist", "extractor_args": {"youtubetab": {"approximate_date": [""]}}}
    opts_pt = ydl_options(**flat)
    opts_en = ydl_options(portuguese=False, **flat)
    entries: dict[str, dict[str, Any]] = {}
    skipped: list[str] = []
    tabs = settings.tabs
    for i, tab in enumerate(tabs):
        if on_progress:
            on_progress(i / len(tabs), f"Lendo a aba '{tab}' do canal…")
        url = f"{settings.channel_url.rstrip('/')}/{tab}"
        try:
            with YoutubeDL(opts_pt) as ydl:
                info = ydl.extract_info(url, download=False)
        except DownloadError as e:
            if tab != "videos" and "does not have a" in str(e):
                skipped.append(tab)
                continue
            raise
        if on_progress:
            on_progress((i + 0.5) / len(tabs), f"Lendo as datas da aba '{tab}'…")
        with YoutubeDL(opts_en) as ydl:
            info_en = ydl.extract_info(url, download=False)
        dates = {e.get("id"): e.get("timestamp") for e in info_en.get("entries") or []}
        for entry in info.get("entries") or []:
            yid = entry.get("id")
            if not yid or entry.get("live_status") in SKIP_LIVE_STATUS:
                continue
            if not entry.get("timestamp") and dates.get(yid):
                entry = {**entry, "timestamp": dates[yid]}
            entries.setdefault(yid, {**entry, "_tab": tab})
    return entries, skipped


def sync_channel(session: Session, on_progress: ProgressFn | None = None) -> SyncResult:
    """Insere os vídeos novos e atualiza título/duração dos existentes, sem mexer no status."""
    entries, skipped = fetch_channel_entries(on_progress)
    result = SyncResult(total=len(entries), skipped_tabs=skipped)
    existing = {v.youtube_id: v for v in session.exec(select(Video)).all()}
    for yid, entry in entries.items():
        video = existing.get(yid)
        if video is None:
            video = Video(
                youtube_id=yid,
                title=entry.get("title") or yid,
                published_at=_published_at(entry),
                duration_s=int(entry["duration"]) if entry.get("duration") else None,
                thumbnail_url=thumbnail_url(yid),
                url=watch_url(yid),
                source_tab=entry["_tab"],
            )
            result.new += 1
        else:
            video.title = entry.get("title") or video.title
            if entry.get("duration"):
                video.duration_s = int(entry["duration"])
            if not video.published_at_exact and (published := _published_at(entry)):
                video.published_at = published
            video.updated_at = now()
            result.updated += 1
        if entry.get("availability"):  # a listagem às vezes não informa; aí mantém o que já se sabe
            video.members_only = entry["availability"] == MEMBERS_ONLY_AVAILABILITY
        session.add(video)
    session.commit()
    if on_progress:
        on_progress(1.0, result.summary())
    return result


def apply_metadata(video: Video, info: dict[str, Any]) -> None:
    """Atualiza o vídeo com o metadata completo obtido no download (data exata)."""
    video.title = info.get("title") or video.title
    if info.get("duration"):
        video.duration_s = int(info["duration"])
    if published := _published_at(info):
        video.published_at = published
        video.published_at_exact = True
    video.updated_at = now()
