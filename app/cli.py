"""CLI para rodar cada passo sem a web: `uv run python -m app.cli --help`."""

import typer
from sqlmodel import select

from app import jobs
from app.db import init_db, new_session
from app.models import JobType, Transcript, Video
from app.services import youtube

cli = typer.Typer(no_args_is_help=True, help="Catálogo da Coleção AG Badolato — Fase 1")


def _printer(fraction: float, message: str) -> None:
    line = f"{fraction:6.1%}  {message}"
    print(f"\r{line[:110]:<110}", end="", flush=True)


def _get_or_create_video(session, youtube_id: str) -> Video:
    video = session.exec(select(Video).where(Video.youtube_id == youtube_id)).first()
    if video is None:
        video = Video(
            youtube_id=youtube_id,
            title=youtube_id,
            url=youtube.watch_url(youtube_id),
            thumbnail_url=youtube.thumbnail_url(youtube_id),
        )
        session.add(video)
        session.commit()
        session.refresh(video)
    return video


def _run(job_type: JobType, youtube_id: str | None = None, force: bool = False) -> None:
    init_db()
    with new_session() as session:
        video = _get_or_create_video(session, youtube_id) if youtube_id else None
        try:
            summary = jobs.run_step(session, job_type, video, force, _printer)
        except Exception as e:
            print()
            typer.secho(f"Erro: {jobs.friendly_error(e)}", fg=typer.colors.RED, err=True)
            raise typer.Exit(1) from e
    print()
    typer.secho(summary, fg=typer.colors.GREEN)


@cli.command("init-db")
def init_db_cmd() -> None:
    """Cria as tabelas do banco."""
    init_db()
    typer.echo("Banco pronto.")


@cli.command()
def doctor() -> None:
    """Confere ffmpeg, yt-dlp, MEDIA_DIR, banco e GPU."""
    from app.services.checks import doctor as run_checks

    results = run_checks()
    for r in results:
        mark = typer.style("OK  ", fg=typer.colors.GREEN) if r.ok else typer.style("FALHA", fg=typer.colors.RED)
        typer.echo(f"{mark} {r.name:<10} {r.detail}")
    if not all(r.ok for r in results):
        raise typer.Exit(1)


@cli.command()
def sync() -> None:
    """Lista os vídeos do canal e grava no banco."""
    _run(JobType.sync)


@cli.command()
def download(youtube_id: str, force: bool = typer.Option(False, "--force", help="Baixar de novo")) -> None:
    """Baixa o vídeo e extrai o áudio."""
    _run(JobType.download, youtube_id, force)


@cli.command()
def transcribe(youtube_id: str, force: bool = typer.Option(False, "--force", help="Transcrever de novo")) -> None:
    """Transcreve o áudio de um vídeo já baixado."""
    _run(JobType.transcribe, youtube_id, force)


@cli.command("apply-corrections")
def apply_corrections_cmd(
    youtube_id: str | None = typer.Option(None, "--youtube-id", help="Só este vídeo"),
) -> None:
    """Reaplica o corrections.txt às transcrições existentes, sem rodar o Whisper."""
    from app.services.transcriber import reapply_corrections

    init_db()
    with new_session() as session:
        stmt = select(Video).join(Transcript, Transcript.video_id == Video.id)
        if youtube_id:
            stmt = stmt.where(Video.youtube_id == youtube_id)
        videos = session.exec(stmt).all()
        total = 0
        for video in videos:
            changed = reapply_corrections(session, video)
            if changed:
                typer.echo(f"{video.youtube_id}  {changed:4d} trecho(s) corrigido(s)  {video.title[:60]}")
            total += changed
    typer.secho(f"{len(videos)} transcrição(ões) verificada(s), {total} trecho(s) corrigido(s).", fg=typer.colors.GREEN)


@cli.command()
def worker() -> None:
    """Inicia o worker da fila (deixe rodando num terminal separado)."""
    from app.worker import main

    main()


if __name__ == "__main__":
    cli()
