"""FastAPI aplikácia: routery, statické súbory a mapovanie doménových chýb na HTTP."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from database import DatabaseUnavailable, SchemaMismatch

from ..ai.client import LLMError
from ..auth.service import (
    EmailAlreadyRegistered,
    InvalidCredentials,
    InvalidInput,
    NotAuthenticated,
    TooManyAttempts,
)
from ..container import Container
from ..menu import MenuUnavailable
from ..services.calendar import InvalidCalendarToken
from ..services.planning import PlanError
from ..services.cart import EmptyCart
from ..services.recommend import NoMenu
from .routes import build_router

ERROR_STATUS = {
    MenuUnavailable: 502, LLMError: 502, NoMenu: 404, EmptyCart: 400, PermissionError: 403,
    NotAuthenticated: 401, InvalidCredentials: 401, InvalidInput: 422, EmailAlreadyRegistered: 409,
    TooManyAttempts: 429, DatabaseUnavailable: 503, SchemaMismatch: 503, InvalidCalendarToken: 404, PlanError: 400,
}


def create_app(container: Container) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # lístok + AI anotácie sa pripravia na pozadí, aby prvé otvorenie dňa nečakalo na AI
        tasks = [asyncio.create_task(container.prefetcher.run_forever())]
        if container.settings.menu_refresh_seconds > 0:  # ponuka (vypredané jedlá, ceny) aktuálna každú minútu
            tasks.append(asyncio.create_task(container.prefetcher.refresh_forever(container.settings.menu_refresh_seconds)))
        yield
        for task in tasks:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        container.db.close()

    app = FastAPI(title="DoTácka", lifespan=lifespan)

    @app.middleware("http")
    async def no_stale_static(request: Request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.include_router(build_router(container))
    app.mount("/static", StaticFiles(directory=container.settings.static_dir), name="static")

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        ok = container.db.ping()
        return JSONResponse({"ok": ok, "prefetch": container.prefetcher.snapshot()}, status_code=200 if ok else 503)

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(container.settings.static_dir / "index.html")

    for error, status in ERROR_STATUS.items():
        app.add_exception_handler(error, _handler(status))
    return app


def _handler(status: int):
    async def handle(_: Request, exc: Exception):
        return JSONResponse({"detail": str(exc)}, status_code=status)
    return handle
