"""Worker em background: duas pistas (mídia e IA), cada uma executando um job da fila por vez."""

import logging
import os
import threading
import time
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler

from sqlalchemy import update
from sqlmodel import select

from app import jobs
from app.config import get_settings
from app.db import init_db, new_session
from app.models import Job, JobStatus, JobType, Video, WorkerHeartbeat, now
from app.services import JobCanceled

log = logging.getLogger("worker")

POLL_INTERVAL_S = 2
HEARTBEAT_INTERVAL_S = 5
PROGRESS_INTERVAL_S = 1


def setup_logging() -> None:
    log_file = get_settings().data_dir / "worker.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    console = logging.StreamHandler()
    for handler in (file_handler, console):
        handler.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=[file_handler, console], force=True)


class ProgressReporter:
    """Grava progresso e lê o pedido de cancelamento em sessões curtas (no máximo 1×/s)."""

    def __init__(self, job_id: int) -> None:
        self.job_id = job_id
        self._last_write = 0.0
        self._last_check = 0.0
        self._canceled = False

    def report(self, fraction: float, message: str) -> None:
        t = time.monotonic()
        if t - self._last_write < PROGRESS_INTERVAL_S and fraction < 1:
            return
        self._last_write = t
        with new_session() as s:
            s.execute(update(Job).where(Job.id == self.job_id).values(progress=fraction, message=message))
            s.commit()

    def should_cancel(self) -> bool:
        t = time.monotonic()
        if not self._canceled and t - self._last_check >= PROGRESS_INTERVAL_S:
            self._last_check = t
            with new_session() as s:
                job = s.get(Job, self.job_id)
                self._canceled = bool(job and job.cancel_requested)
        return self._canceled


@dataclass(frozen=True)
class LaneSpec:
    id: int  # também é o id da linha em WorkerHeartbeat
    name: str
    types: tuple[JobType, ...]
    by_video_date: bool  # pega os jobs na ordem de publicação do vídeo


# mídia usa a GPU (um job por vez); IA só chama a API, então roda em paralelo à mídia
MEDIA_LANE = LaneSpec(1, "mídia", (JobType.sync, JobType.download, JobType.transcribe), by_video_date=False)
AI_LANE = LaneSpec(2, "IA", (JobType.analyze, JobType.summarize), by_video_date=True)
LANES = (MEDIA_LANE, AI_LANE)


class Lane:
    """Uma pista do worker: executa, um por vez, os jobs dos tipos dela."""

    def __init__(self, spec: LaneSpec, stop: threading.Event) -> None:
        self.spec = spec
        self.current_job_id: int | None = None
        self._stop = stop

    def loop(self) -> None:
        while not self._stop.is_set():
            try:
                job_id = self.claim()
                if job_id is None:
                    self._stop.wait(POLL_INTERVAL_S)
                    continue
                self.execute(job_id)
            except Exception:
                log.exception("Erro inesperado na pista %s", self.spec.name)
                self._stop.wait(POLL_INTERVAL_S)

    def claim(self) -> int | None:
        with new_session() as s:
            stmt = select(Job).where(Job.status == JobStatus.queued, Job.type.in_(self.spec.types))
            if self.spec.by_video_date:
                # do vídeo mais antigo ao mais novo: reduz propostas duplicadas de carro novo.
                # Jobs sem vídeo (resumos) vão por último, depois das análises na fila.
                stmt = stmt.outerjoin(Video, Video.id == Job.video_id).order_by(
                    Video.published_at.nulls_last(), Job.created_at, Job.id
                )
            else:
                stmt = stmt.order_by(Job.created_at, Job.id)
            job = s.exec(stmt).first()
            if job is None:
                return None
            job.status = JobStatus.running
            job.started_at = now()
            job.progress = 0
            job.error = None
            s.add(job)
            s.commit()
            return job.id

    def execute(self, job_id: int) -> None:
        self.current_job_id = job_id
        beat(self)
        reporter = ProgressReporter(job_id)
        with new_session() as s:
            job = s.get(Job, job_id)
            video = s.get(Video, job.video_id) if job.video_id else None
            label = f"#{job.id} {job.type}" + (f" {video.youtube_id}" if video else "")
            log.info("[%s] Iniciando job %s", self.spec.name, label)
            try:
                summary = jobs.run_step(s, job.type, video, job.force, reporter.report, reporter.should_cancel)
            except JobCanceled:
                log.info("[%s] Job %s cancelado", self.spec.name, label)
                _finish(s, job, JobStatus.canceled, message="Cancelado pelo usuário")
            except Exception as e:
                log.exception("[%s] Job %s falhou", self.spec.name, label)
                _finish(s, job, JobStatus.failed, error=jobs.friendly_error(e))
            else:
                log.info("[%s] Job %s concluído: %s", self.spec.name, label, summary)
                _finish(s, job, JobStatus.done, message=summary)
                if video is not None:
                    jobs.enqueue_next_step(s, job, video)
        self.current_job_id = None
        beat(self)


def _finish(s, job: Job, status: JobStatus, message: str | None = None, error: str | None = None) -> None:
    s.refresh(job)
    job.status = status
    job.finished_at = now()
    job.error = error
    if message:
        job.message = message
    if status == JobStatus.done:
        job.progress = 1.0
    s.add(job)
    s.commit()


def beat(lane: Lane) -> None:
    with new_session() as s:
        hb = s.get(WorkerHeartbeat, lane.spec.id) or WorkerHeartbeat(id=lane.spec.id)
        hb.last_seen = now()
        hb.current_job_id = lane.current_job_id
        hb.pid = os.getpid()
        s.add(hb)
        s.commit()


class Worker:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self.lanes = [Lane(spec, self._stop) for spec in LANES]

    def run(self) -> None:
        setup_logging()
        init_db()
        self.recover()
        for lane in self.lanes:
            beat(lane)
            threading.Thread(target=lane.loop, name=f"lane-{lane.spec.id}", daemon=True).start()
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        log.info("Worker iniciado (pid %s) com as pistas: %s. Ctrl+C para parar.",
                 os.getpid(), ", ".join(lane.spec.name for lane in self.lanes))
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            log.info("Worker encerrado; os jobs em andamento serão retomados na próxima execução.")
        finally:
            self._stop.set()
            with new_session() as s:
                for lane in self.lanes:
                    if hb := s.get(WorkerHeartbeat, lane.spec.id):
                        s.delete(hb)
                s.commit()

    def recover(self) -> None:
        """Jobs que ficaram 'running' (worker fechado no meio) voltam para a fila."""
        with new_session() as s:
            for job in s.exec(select(Job).where(Job.status == JobStatus.running)).all():
                log.warning("Recolocando na fila o job #%s (%s), interrompido.", job.id, job.type)
                job.status = JobStatus.queued
                job.started_at = None
                job.progress = 0
                job.message = "Retomado após interrupção do worker"
                s.add(job)
            back_to = {status: jobs.STATUS_BEFORE[job_type] for job_type, status in jobs.STATUS_DURING.items()}
            stuck = s.exec(select(Video).where(Video.status.in_(back_to))).all()
            for video in stuck:
                video.status = back_to[video.status]
                s.add(video)
            s.commit()

    def _heartbeat_loop(self) -> None:
        while not self._stop.wait(HEARTBEAT_INTERVAL_S):
            for lane in self.lanes:
                try:
                    beat(lane)
                except Exception:
                    log.exception("Falha ao gravar o heartbeat")


def main() -> None:
    Worker().run()


if __name__ == "__main__":
    main()
