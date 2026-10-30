"""Serviços da Fase 1. Não dependem da camada web e podem rodar pela CLI."""

from collections.abc import Callable

ProgressFn = Callable[[float, str], None]
CancelFn = Callable[[], bool]


class JobCanceled(Exception):
    """Cancelamento pedido pelo usuário durante um job."""
