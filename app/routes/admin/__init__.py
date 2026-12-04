"""API JSON do admin (`/api/admin`), consumida pelo React em frontend/src/admin.

Só é registrada quando PUBLIC_MODE=false: o app público nunca expõe escrita.
"""

from fastapi import APIRouter

from app.routes.admin import backup, catalog, jobs, review, videos

router = APIRouter(prefix="/api/admin")
for module in (jobs, videos, review, catalog, backup):
    router.include_router(module.router)
