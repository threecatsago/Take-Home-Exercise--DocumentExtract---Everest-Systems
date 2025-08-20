from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, HttpUrl, Field
from typing import Optional, Dict, Any

from ..config import settings
from pipeline.run import run_pipeline_sync


router = APIRouter(prefix="/pipeline", tags=["Pipeline"])


class PipelineRunRequest(BaseModel):
    url: HttpUrl = Field(..., description="Public PDF URL")
    name: Optional[str] = Field("run", description="Output directory name (under outputs/)")
    is_ocr: Optional[bool] = Field(True, description="Enable OCR")
    timeout: Optional[int] = Field(900, description="Max wait time (seconds)")
    poll: Optional[int] = Field(6, description="Poll interval (seconds)")


class PipelineRunResponse(BaseModel):
    success: bool
    files: Dict[str, Any]
    canonical_data: Dict[str, Any]
    summary: Dict[str, Any]


@router.post("/run", response_model=PipelineRunResponse)
def run_pipeline_api(req: PipelineRunRequest):
    if not settings.MINERU_API_KEY:
        raise HTTPException(status_code=500, detail="MINERU_API_KEY is not configured")
    if not settings.OPENROUTER_API_KEY:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured")

    try:
        result = run_pipeline_sync(
            str(req.url),
            name=req.name or "run",
            is_ocr=req.is_ocr if req.is_ocr is not None else True,
            timeout=req.timeout or 900,
            poll=req.poll or 6,
        )
        return PipelineRunResponse(
            success=True,
            files=result.get("files", {}),
            canonical_data=result.get("canonical_data", {}),
            summary=result.get("summary", {}),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Run failed: {e}")

