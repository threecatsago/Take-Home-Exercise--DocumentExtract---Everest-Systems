from contextlib import asynccontextmanager
import os
import httpx
from fastapi import FastAPI

from .api import chat, prefill, pdf_extract, pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Tuned AsyncClient for stability: HTTP/2, connection pool caps, timeouts via env
    limits = httpx.Limits(
        max_keepalive_connections=int(os.getenv("HTTP_MAX_KEEPALIVE", "10")),
        max_connections=int(os.getenv("HTTP_MAX_CONNECTIONS", "20")),
        keepalive_expiry=float(os.getenv("HTTP_KEEPALIVE_EXPIRY", "30.0")),
    )
    # Auto-downgrade HTTP/2 if 'h2' is not installed or explicitly disabled
    try:
        import h2  # type: ignore  # noqa: F401
        http2_supported = True
    except Exception:
        http2_supported = False
    enable_http2 = os.getenv("HTTP_ENABLE_HTTP2", "1") == "1"
    use_http2 = enable_http2 and http2_supported
    app.state.http_client = httpx.AsyncClient(http2=use_http2, limits=limits)
    try:
        yield
    finally:
        await app.state.http_client.aclose()


app = FastAPI(
    title="Simple AI Server",
    description="An AI server for chat completions and data extraction.",
    lifespan=lifespan,
)

app.include_router(chat.router, tags=["Chat"])
app.include_router(prefill.router, tags=["Data Extraction"])
app.include_router(pdf_extract.router, tags=["PDF Extraction"])
app.include_router(pipeline.router, tags=["Pipeline"])


@app.get("/", tags=["Health Check"])
async def read_root():
    return {"status": "AI server is running"}