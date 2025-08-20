from fastapi import APIRouter, Request, HTTPException

from ..schemas import PrefillRequest, SuccessResponse
from ..services.data_extractor import extract_and_save_data, ExtractionError
from ..config import settings


router = APIRouter()


@router.post("/v1/prefill", response_model=SuccessResponse)
async def prefill_data(request_data: PrefillRequest, request: Request):
    try:
        # Default to a free OpenRouter model if not provided
        model = request_data.model or "deepseek/deepseek-chat-v3-0324:free"
        # If model is OpenAI gpt-5-mini but OPENAI_API_KEY not set, fallback to OpenRouter free
        if model == "gpt-5-mini" and not settings.OPENAI_API_KEY:
            model = "deepseek/deepseek-chat-v3-0324:free"
        await extract_and_save_data(
            email_text=request_data.email_text,
            model=model,
            http_client=request.app.state.http_client,
        )
        return {"success": True, "message": "data extracted and written"}
    except ExtractionError as e:
        # Wrap a clear error response body
        raise HTTPException(status_code=500, detail={"success": False, "message": str(e)})

