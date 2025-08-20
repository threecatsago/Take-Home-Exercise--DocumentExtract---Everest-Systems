from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI

from .api import chat, prefill, pdf_extract, pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http_client = httpx.AsyncClient()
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