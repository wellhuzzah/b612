"""The API. Caddy serves the UI's static build and forwards /api/* here with the /api prefix
stripped (the Vite dev server's proxy does the same in development).

Run: venv\\Scripts\\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002
"""
import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import art, auth, backup, db, events
from app.config import Settings
from app.security import Throttle

log = logging.getLogger("babylog")


def _setup_logging() -> None:
    if not log.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.init(settings.db_path)
        stop = asyncio.Event()
        task = None
        if settings.backup_dir:
            task = asyncio.create_task(
                backup.backup_loop(settings.db_path, settings.backup_dir, settings.backup_keep, stop)
            )
        yield
        stop.set()
        if task:
            await task

    app = FastAPI(
        title="Baby log",
        lifespan=lifespan,
        docs_url="/docs" if settings.api_docs else None,
        redoc_url="/redoc" if settings.api_docs else None,
        openapi_url="/openapi.json" if settings.api_docs else None,
    )
    app.state.settings = settings
    app.state.login_throttle = Throttle(auth.FAILURES_ALLOWED, auth.FAILURE_WINDOW)

    # No CORS middleware: the page calls /api on its own origin, so a cross-origin call is never
    # legitimate. The session cookie is SameSite=Strict already; refusing a write whose Origin is
    # another site is a second, independent guard.
    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin is not None and urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
        response = await call_next(request)
        # Everything here is private and live: no cache may keep it, unless a route says otherwise
        # (the illustrations allow the phone's own cache)
        if "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(auth.router)
    app.include_router(events.router)
    app.include_router(art.router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


_setup_logging()
app = create_app()
