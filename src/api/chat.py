import os
import asyncio
import httpx
from fastapi import APIRouter, Request, HTTPException

from ..config import settings


router = APIRouter()


@router.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    model = body.get("model")

    if not model:
        raise HTTPException(status_code=400, detail="Model name is required.")

    # Route to OpenAI for gpt-5-mini; otherwise route to OpenRouter
    if model == "gpt-5-mini":
        target_url = settings.OPENAI_API_URL
        api_key = settings.OPENAI_API_KEY
    else:
        target_url = settings.OPENROUTER_API_URL
        api_key = settings.OPENROUTER_API_KEY

    if not api_key:
        raise HTTPException(status_code=500, detail=f"API key for model '{model}' is not configured.")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    if target_url == settings.OPENROUTER_API_URL:
        headers["HTTP-Referer"] = "http://localhost"
        headers["X-Title"] = "Simple AI Server"

    client: httpx.AsyncClient = request.app.state.http_client

    retryable_status = {429, 500, 502, 503, 504}
    timeout_seconds = float(os.getenv("CHAT_TIMEOUT", "30.0"))

    async def _post_once():
        resp = await client.post(target_url, json=body, headers=headers, timeout=timeout_seconds)
        resp.raise_for_status()
        return resp.json()

    # One lightweight retry on transient errors
    try:
        try:
            return await _post_once()
        except httpx.HTTPStatusError as e:
            if getattr(e.response, "status_code", None) in retryable_status:
                await asyncio.sleep(0.8)
                return await _post_once()
            raise
        except (httpx.TimeoutException, httpx.RequestError):
            await asyncio.sleep(0.8)
            return await _post_once()
    except httpx.RequestError as e:
        raise HTTPException(status_code=502, detail=f"Error connecting to the downstream API: {e}")
    except httpx.HTTPStatusError as e:
        # Bubble up downstream error details
        try:
            err_json = e.response.json()
        except Exception:
            err_json = {"error": e.response.text}
        raise HTTPException(status_code=e.response.status_code, detail=err_json)

