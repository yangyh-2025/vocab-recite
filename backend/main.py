import logging
import os
import sys
import traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from database import init_db
from routers import (
    admin,
    admin_wordbooks,
    articles,
    auth,
    cache,
    cache_jobs as cache_jobs_router,
    lookup,
    membership,
    points as points_router,
    profile,
    referral,
    settings,
    study,
    words,
)
from services.cache_jobs import CacheJobRegistry

os.makedirs("data", exist_ok=True)

# Guard against runaway log files (the previous build wrote 1.9GB at DEBUG).
log_file = os.path.join(os.path.dirname(__file__), "error.log")
try:
    if os.path.exists(log_file) and os.path.getsize(log_file) > 100 * 1024 * 1024:
        with open(log_file, "w", encoding="utf-8") as fh:
            fh.write("")
except OSError:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(log_file, encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    app.state.cache_jobs = CacheJobRegistry()
    yield


app = FastAPI(title="文中背单词 API", lifespan=lifespan)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"未捕获异常: {exc}")
    logger.error(traceback.format_exc())
    return JSONResponse(
        status_code=500,
        content={"detail": f"服务器内部错误: {str(exc)}"},
    )


_cors_default = "http://localhost:5173,http://localhost:5174"
_cors_origins = [
    o.strip()
    for o in os.environ.get("CORS_ORIGINS", _cors_default).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Existing public routers — Layer 2 will swap these for the user-scoped /
# member-gated versions.
app.include_router(words.router)
app.include_router(articles.router)
app.include_router(settings.router)
app.include_router(lookup.router)
app.include_router(cache.router)
app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(membership.router)
app.include_router(points_router.router)
app.include_router(referral.router)
app.include_router(study.router)
app.include_router(admin.router)
app.include_router(admin_wordbooks.router)
app.include_router(cache_jobs_router.router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
