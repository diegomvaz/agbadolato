"""Peças compartilhadas pelas rotas web: templates, sessão e respostas comuns."""

from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, func, select

from app import ui
from app.config import get_settings
from app.db import get_session, new_session
from app.models import Video, VideoStatus

APP_DIR = Path(__file__).parent

SessionDep = Annotated[Session, Depends(get_session)]


def _nav_counts(_request: Request) -> dict:
    """Número de vídeos aguardando revisão, mostrado no menu (só no admin)."""
    if get_settings().public_mode:
        return {"review_count": 0}
    with new_session() as s:
        n = s.exec(select(func.count()).select_from(Video).where(Video.status == VideoStatus.analyzed)).one()
    return {"review_count": n}


templates = Jinja2Templates(directory=APP_DIR / "templates", context_processors=[_nav_counts])
ui.register(templates.env)
# nos templates, `is_admin` esconde edição, menus de processamento e status do worker no app público
templates.env.globals["is_admin"] = not get_settings().public_mode


def flash(request: Request, message: str, kind: str = "ok", status_code: int = 200, **headers: str) -> HTMLResponse:
    response = templates.TemplateResponse(
        request, "partials/flash.html", {"message": message, "kind": kind}, status_code=status_code
    )
    response.headers.update(headers)
    return response


def not_found(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "404.html", {}, status_code=404)


def get_video(session: Session, youtube_id: str) -> Video | None:
    return session.exec(select(Video).where(Video.youtube_id == youtube_id)).first()
