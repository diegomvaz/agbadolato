"""Worker em background: executa um job da fila por vez."""

import logging
import os
import threading
import time
from logging.handlers import RotatingFileHandler

from sqlalchemy import update
from sqlmodel import select

from app import jobs
from app.config import get_settings
from app.db import init_db, new_session
from app.models import Job, JobStatus, JobType, Video, VideoStatus, WorkerHeartbeat, now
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


class Worker:
    def __init__(self) -> None:
        self.current_job_id: int | None = None
        self._stop = threading.Event()

    def run(self) -> None:
        setup_logging()
        init_db()
        self.recover()
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        log.info("Worker iniciado (pid %s). Ctrl+C para parar.", os.getpid())
        try:
            while True:
                job_id = self.claim()
                if job_id is None:
                    time.sleep(POLL_INTERVAL_S)
                    continue
                self.execute(job_id)
        except KeyboardInterrupt:
            log.info("Worker encerrado; o job em andamento será retomado na próxima execução.")
        finally:
            self._stop.set()
            with new_session() as s:
                if hb := s.get(WorkerHeartbeat, 1):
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
            stuck = s.exec(
                select(Video).where(Video.status.in_((VideoStatus.downloading, VideoStatus.transcribing)))
            ).all()
            for video in stuck:
                video.status = (
                    VideoStatus.selected if video.status == VideoStatus.downloading else VideoStatus.downloaded
                )
                s.add(video)
            s.commit()

    def claim(self) -> int | None:
        with new_session() as s:
            job = s.exec(
                select(Job).where(Job.status == JobStatus.queued).order_by(Job.created_at, Job.id)
            ).first()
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
        self._beat()
        reporter = ProgressReporter(job_id)
        with new_session() as s:
            job = s.get(Job, job_id)
            video = s.get(Video, job.video_id) if job.video_id else None
            label = f"#{job.id} {job.type}" + (f" {video.youtube_id}" if video else "")
            log.info("Iniciando job %s", label)
            try:
                summary = jobs.run_step(s, job.type, video, job.force, reporter.report, reporter.should_cancel)
            except JobCanceled:
                log.info("Job %s cancelado", label)
                self._finish(s, job, JobStatus.canceled, message="Cancelado pelo usuário")
            except Exception as e:
                log.exception("Job %s falhou", label)
                self._finish(s, job, JobStatus.failed, error=jobs.friendly_error(e))
            else:
                log.info("Job %s concluído: %s", label, summary)
                self._finish(s, job, JobStatus.done, message=summary)
                if job.type == JobType.download and video is not None:
                    jobs.enqueue(s, JobType.transcribe, video, job.force)
        self.current_job_id = None
        self._beat()

    @staticmethod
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

    def _beat(self) -> None:
        with new_session() as s:
            hb = s.get(WorkerHeartbeat, 1) or WorkerHeartbeat(id=1)
            hb.last_seen = now()
            hb.current_job_id = self.current_job_id
            hb.pid = os.getpid()
            s.add(hb)
            s.commit()

    def _heartbeat_loop(self) -> None:
        while not self._stop.wait(HEARTBEAT_INTERVAL_S):
            try:
                self._beat()
            except Exception:
                log.exception("Falha ao gravar o heartbeat")


def main() -> None:
    Worker().run()


if __name__ == "__main__":
    main()
