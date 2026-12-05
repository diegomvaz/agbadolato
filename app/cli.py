"""CLI para rodar cada passo sem a web: `uv run python -m app.cli --help`."""

from pathlib import Path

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


@cli.command()
def analyze(youtube_id: str, force: bool = typer.Option(False, "--force", help="Analisar de novo (chama a API)")) -> None:
    """Analisa a transcrição com o Claude e mostra as sugestões e o custo."""
    _run(JobType.analyze, youtube_id, force)
    with new_session() as session:
        video = session.exec(select(Video).where(Video.youtube_id == youtube_id)).one()
        _print_analysis(session, video)


def _print_analysis(session, video: Video) -> None:
    import json
    from itertools import groupby

    from app.models import Analysis, Suggestion, SuggestionKind

    analysis = session.exec(
        select(Analysis).where(Analysis.video_id == video.id).order_by(Analysis.id.desc())
    ).first()
    from app.services import paths

    saved = json.loads(paths.from_media(analysis.json_path).read_text(encoding="utf-8"))
    suggestions = session.exec(
        select(Suggestion).where(Suggestion.analysis_id == analysis.id).order_by(Suggestion.group_key, Suggestion.id)
    ).all()

    typer.secho(f"\n{video.title}", bold=True)
    typer.echo(saved["output"]["summary"])
    for group_key, items in groupby(suggestions, key=lambda s: s.group_key):
        items = list(items)
        head = next((s for s in items if s.kind in (SuggestionKind.new_car, SuggestionKind.car_update)), None)
        typer.secho(f"\n[{group_key}]", fg=typer.colors.CYAN, bold=True, nl=False)
        if head is not None:
            ident = head.payload.get("identification") or head.payload.get("changes") or {}
            typer.echo(f" {' '.join(str(v) for v in ident.values() if v)}  (vínculo {head.link_confidence:.2f}: {head.link_reason})")
        else:
            typer.echo("")
        for s in items:
            if s.kind == SuggestionKind.alias:
                typer.echo(f'  alias: "{s.payload["alias"]}"')
            elif s.kind == SuggestionKind.event:
                p = s.payload
                extra = "".join(
                    f" → {k}: {p[k]}" for k in ("new_status", "new_warehouse") if p.get(k)
                )
                mm, ss = divmod(s.timestamp_s or 0, 60)
                typer.echo(f"  [{mm:02d}:{ss:02d}] {p['type']}: {p['description']}{extra}")
                typer.secho(f'          "{s.quote}"', dim=True)
            elif s.kind in (SuggestionKind.new_warehouse, SuggestionKind.new_person):
                role = f" ({s.payload['role']})" if s.payload.get("role") else ""
                typer.echo(f"  {s.payload['name']}{role}")
    if saved.get("discarded"):
        typer.secho(f"\nDescartados por citação inexistente: {len(saved['discarded'])}", fg=typer.colors.YELLOW)
        for d in saved["discarded"]:
            typer.echo(f'  t={d["timestamp_s"]} {d["item"]} — "{d["quote"]}"')
    u = saved["usage"]
    typer.secho(
        f"\nModelo {analysis.served_by_model} · effort {analysis.effort} · {analysis.duration_s:.0f} s · "
        f"tokens: entrada {u['input_tokens']}, saída {u['output_tokens']}, "
        f"cache lido {u['cache_read_tokens']}, cache gravado {u['cache_write_tokens']} · "
        f"custo US$ {analysis.cost_usd:.4f}",
        fg=typer.colors.GREEN,
    )


@cli.command()
def summarize(
    car: list[int] = typer.Option(None, "--car", help="Só este carro (pode repetir); gera mesmo se estiver em dia"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Só mostra quantos resumos faltam ou estão desatualizados"),
) -> None:
    """Gera com o Claude os resumos dos carros que faltam ou estão desatualizados (menos os editados à mão)."""
    from app.services import summarizer

    init_db()
    with new_session() as session:
        if car:
            for car_id in car:
                try:
                    summary = summarizer.generate_car(session, car_id)
                except Exception as e:
                    typer.secho(f"carro #{car_id}: {jobs.friendly_error(e)}", fg=typer.colors.RED, err=True)
                    continue
                typer.echo(f"\n# carro #{car_id} (US$ {summary.cost_usd:.4f})\n\n{summary.text}\n")
            return
        states = summarizer.summary_states(session).values()
        pending = [st for st in states if st.needs_generation]
        edited = sum(1 for st in states if st.stale and not st.needs_generation)
        typer.echo(
            f"{len(pending)} resumo(s) a gerar ({sum(1 for st in pending if st.summary is None)} sem resumo); "
            f"{edited} editado(s) à mão desatualizado(s), que ficam como estão."
        )
        if dry_run or not pending:
            return
        result = summarizer.generate_stale(session, on_progress=_printer)
    print()
    typer.secho(result.summary(), fg=typer.colors.YELLOW if result.failed else typer.colors.GREEN)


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


@cli.command("merge-warehouses")
def merge_warehouses_cmd(
    keep_id: int = typer.Argument(..., help="Local que fica"),
    remove_ids: list[int] = typer.Argument(..., help="Locais duplicados que serão unidos ao primeiro e excluídos"),
) -> None:
    """Une locais duplicados: carros e eventos passam para o primeiro, os outros são excluídos."""
    from app.models import Warehouse
    from app.services.catalog import ReviewError, merge_warehouses

    with new_session() as session:
        keep = session.get(Warehouse, keep_id)
        if keep is None:
            typer.secho(f"Local #{keep_id} não existe.", fg=typer.colors.RED, err=True)
            raise typer.Exit(1)
        for rid in remove_ids:
            remove = session.get(Warehouse, rid)
            if remove is None:
                typer.secho(f"Local #{rid} não existe; pulado.", fg=typer.colors.YELLOW)
                continue
            name = remove.name
            try:
                n = merge_warehouses(session, keep, remove)
            except ReviewError as e:
                typer.secho(f"Erro: {e}", fg=typer.colors.RED, err=True)
                raise typer.Exit(1) from e
            typer.echo(f'"{name}" → "{keep.name}" ({n} carro(s) afetado(s))')


@cli.command("release-media")
def release_media_cmd() -> None:
    """Para os vídeos já revisados: guarda os frames dos eventos e apaga video.mp4 e audio.m4a."""
    from app.models import VideoStatus
    from app.services import frames, paths

    with new_session() as session:
        videos = session.exec(select(Video).where(Video.status == VideoStatus.reviewed).order_by(Video.published_at)).all()
        removed = 0
        for video in videos:
            if not paths.video_dir(video.youtube_id).exists():
                continue
            result = frames.release_video_media(session, video)
            if result.removed:
                removed += 1
                typer.echo(f"{video.youtube_id}: {result.frames} frame(s) guardado(s), vídeo apagado")
            else:
                typer.secho(
                    f"{video.youtube_id}: falhou em {result.failed}; vídeo mantido", fg=typer.colors.YELLOW
                )
    typer.secho(f"{removed} vídeo(s) apagado(s).", fg=typer.colors.GREEN)


@cli.command("migrate-to-postgres")
def migrate_to_postgres(
    source: Path = typer.Option(Path("data/app.db"), "--source", help="Banco SQLite de origem (só leitura)"),
    force: bool = typer.Option(False, "--force", help="Apagar o que já existe no PostgreSQL e migrar de novo"),
) -> None:
    """Copia o SQLite inteiro (e as fotos principais) para o PostgreSQL de DATABASE_URL."""
    from app import migrate

    typer.echo(f"Destino: {migrate.settings_summary()}")
    try:
        counts = migrate.migrate(source, force, typer.echo)
    except (RuntimeError, FileNotFoundError) as e:
        typer.secho(f"Erro: {e}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from e
    typer.echo(f"\n{'tabela':<20}{'SQLite':>10}{'PostgreSQL':>12}")
    ok = True
    for c in counts:
        src = "-" if c.source is None else str(c.source)
        same = c.source is None or c.source == c.target
        ok &= same
        line = f"{c.name:<20}{src:>10}{c.target:>12}"
        typer.secho(line, fg=None if same else typer.colors.RED)
    typer.secho("Migração concluída." if ok else "Contagens diferentes!", fg=typer.colors.GREEN if ok else typer.colors.RED)
    if not ok:
        raise typer.Exit(1)


@cli.command()
def backup(
    output: Path = typer.Option(None, "--output", "-o", help="Pasta onde gravar o arquivo (padrão: backups/)"),
) -> None:
    """Gera um backup completo do PostgreSQL num arquivo SQLite (.db)."""
    from app import backup as bk
    from app import migrate

    output = output or bk.BACKUP_DIR
    typer.echo(f"Origem: {migrate.settings_summary()}")
    try:
        result = bk.create_backup(output / bk.backup_filename(), typer.echo)
    except (RuntimeError, FileExistsError) as e:
        typer.secho(f"Erro: {e}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from e
    total = sum(c.target for c in result.tables)
    typer.secho(
        f"Backup em {result.path.resolve()} ({result.size_bytes / 1e6:.1f} MB, {total} linhas).",
        fg=typer.colors.GREEN,
    )


@cli.command("restore-backup")
def restore_backup(
    source: Path = typer.Argument(..., help="Arquivo .db gerado pelo backup"),
    yes: bool = typer.Option(False, "--yes", help="Não pedir confirmação"),
) -> None:
    """APAGA o PostgreSQL de DATABASE_URL e o recria a partir de um arquivo de backup."""
    from app import backup as bk
    from app import migrate

    if not source.is_file():
        typer.secho(f"Arquivo não encontrado: {source}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    typer.echo(f"Destino: {migrate.settings_summary()}")
    typer.secho("Tudo o que está nesse banco será apagado e substituído pelo backup.", fg=typer.colors.YELLOW)
    if not yes and not typer.confirm("Pare o worker antes. Continuar?"):
        raise typer.Exit(1)
    try:
        counts = bk.restore_backup(source, typer.echo)
    except (RuntimeError, FileNotFoundError) as e:
        typer.secho(f"Erro: {e}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from e
    bad = [c for c in counts if c.source is not None and c.source != c.target]
    for c in bad:
        typer.secho(f"{c.name}: backup {c.source}, banco {c.target}", fg=typer.colors.RED)
    if bad:
        raise typer.Exit(1)
    typer.secho(f"Restauração concluída ({sum(c.target for c in counts)} linhas).", fg=typer.colors.GREEN)


@cli.command("create-readonly-user")
def create_readonly_user_cmd(
    name: str = typer.Option("catalog_reader", "--name"),
    password: str = typer.Option("", "--password", help="Padrão: CATALOG_READER_PASSWORD do .env"),
) -> None:
    """Cria o usuário PostgreSQL só de leitura usado pelo app público."""
    from app import migrate
    from app.config import get_settings

    password = password or get_settings().catalog_reader_password
    if not password:
        typer.secho("Informe --password ou defina CATALOG_READER_PASSWORD no .env.", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    migrate.create_readonly_user(name, password, typer.echo)


@cli.command()
def worker() -> None:
    """Inicia o worker da fila (deixe rodando num terminal separado)."""
    from app.worker import main

    main()


if __name__ == "__main__":
    cli()
