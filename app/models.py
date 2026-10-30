"""Tabelas da Fase 1."""

from datetime import datetime
from enum import StrEnum

from pydantic import NaiveDatetime
from sqlmodel import Field, SQLModel


def now() -> datetime:
    return datetime.now()


class VideoStatus(StrEnum):
    discovered = "discovered"
    selected = "selected"
    downloading = "downloading"
    downloaded = "downloaded"
    transcribing = "transcribing"
    transcribed = "transcribed"
    error = "error"


class JobType(StrEnum):
    sync = "sync"
    download = "download"
    transcribe = "transcribe"
    analyze = "analyze"  # fase 2


class JobStatus(StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"
    canceled = "canceled"


ACTIVE_JOB_STATUSES = (JobStatus.queued, JobStatus.running)


class Video(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    youtube_id: str = Field(index=True, unique=True)
    title: str
    published_at: NaiveDatetime | None = Field(default=None, index=True)
    published_at_exact: bool = False
    duration_s: int | None = None
    thumbnail_url: str | None = None
    url: str
    source_tab: str = "videos"
    status: VideoStatus = Field(default=VideoStatus.discovered, index=True)
    error: str | None = None
    created_at: NaiveDatetime = Field(default_factory=now)
    updated_at: NaiveDatetime = Field(default_factory=now)


class Transcript(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    video_id: int = Field(foreign_key="video.id", unique=True)
    model: str
    language: str
    language_probability: float | None = None
    compute_type: str | None = None
    audio_duration_s: float | None = None
    processing_s: float | None = None
    json_path: str
    txt_path: str
    srt_path: str
    text: str = ""
    created_at: NaiveDatetime = Field(default_factory=now)


class TranscriptSegment(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    transcript_id: int = Field(foreign_key="transcript.id", index=True)
    idx: int
    start: float
    end: float
    text: str


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    type: JobType
    video_id: int | None = Field(default=None, foreign_key="video.id", index=True)
    status: JobStatus = Field(default=JobStatus.queued, index=True)
    force: bool = False
    progress: float = 0.0
    message: str | None = None
    error: str | None = None
    cancel_requested: bool = False
    created_at: NaiveDatetime = Field(default_factory=now)
    started_at: NaiveDatetime | None = None
    finished_at: NaiveDatetime | None = None


class WorkerHeartbeat(SQLModel, table=True):
    id: int = Field(default=1, primary_key=True)
    last_seen: NaiveDatetime = Field(default_factory=now)
    current_job_id: int | None = None
    pid: int | None = None
