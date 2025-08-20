from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, HttpUrl, Field
from typing import Optional, List

from ..services.pdf_extractor import MinerUPDFExtractor, PDFExtractorError
from ..config import settings

router = APIRouter(prefix="/pdf", tags=["PDF Extraction"])


class PDFExtractRequest(BaseModel):
    """PDF extraction request"""
    file_url: HttpUrl = Field(..., description="PDF file URL")
    is_ocr: bool = Field(False, description="Enable OCR")
    enable_formula: bool = Field(True, description="Enable formula recognition")
    enable_table: bool = Field(True, description="Enable table recognition")
    language: str = Field("en", description="Document language (e.g., 'en', 'ch')")
    data_id: Optional[str] = Field(None, description="Data ID")
    extra_formats: Optional[List[str]] = Field(None, description="Additional export formats")
    page_ranges: Optional[str] = Field(None, description="Page ranges")
    model_version: str = Field("pipeline", description="Model version")
    
    model_config = {
        'protected_namespaces': ()
    }


class PDFExtractResponse(BaseModel):
    """PDF extraction response"""
    success: bool = Field(..., description="Success flag")
    task_id: Optional[str] = Field(None, description="Task ID")
    message: str = Field(..., description="Response message")
    result_url: Optional[str] = Field(None, description="Result download URL")


class TaskStatusResponse(BaseModel):
    """Task status response"""
    task_id: str = Field(..., description="Task ID")
    state: str = Field(..., description="Task state")
    progress: Optional[dict] = Field(None, description="Progress info")
    result_url: Optional[str] = Field(None, description="Result download URL")
    error_message: Optional[str] = Field(None, description="Error message")


@router.post("/extract", response_model=PDFExtractResponse)
async def extract_pdf(request: PDFExtractRequest):
    """
    Extract content from a document via MinerU.
    
    Supported formats: PDF, DOC, DOCX, PPT, PPTX, PNG, JPG, JPEG
    """
    if not settings.MINERU_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="MinerU API Token is not configured. Add MINERU_API_KEY to api_keys.txt"
        )
    
    try:
        extractor = MinerUPDFExtractor(settings.MINERU_API_KEY)
        
        # Create extraction task
        task_id = await extractor.create_extraction_task(
            file_url=str(request.file_url),
            is_ocr=request.is_ocr,
            enable_formula=request.enable_formula,
            enable_table=request.enable_table,
            language=request.language,
            data_id=request.data_id,
            extra_formats=request.extra_formats,
            page_ranges=request.page_ranges,
            model_version=request.model_version
        )
        
        return PDFExtractResponse(success=True, task_id=task_id, message="Task created. Use task_id to poll status", result_url=None)
        
    except PDFExtractorError as e:
        raise HTTPException(status_code=400, detail=f"Create task failed: {e.message}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/task/{task_id}", response_model=TaskStatusResponse)
async def get_task_status(task_id: str):
    """
    Query task status and result by task_id
    """
    if not settings.MINERU_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="MinerU API Token is not configured"
        )
    
    try:
        extractor = MinerUPDFExtractor(settings.MINERU_API_KEY)
        result = await extractor.get_task_result(task_id)
        
        return TaskStatusResponse(
            task_id=result.task_id,
            state=result.state.value,
            progress=result.extract_progress.model_dump() if result.extract_progress else None,
            result_url=result.full_zip_url,
            error_message=result.err_msg
        )
        
    except PDFExtractorError as e:
        raise HTTPException(status_code=400, detail=f"Query task failed: {e.message}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/extract-sync", response_model=PDFExtractResponse)
async def extract_pdf_sync(request: PDFExtractRequest):
    """
    Synchronous extraction (waits until completion). May take a while.
    """
    if not settings.MINERU_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="MinerU API Token is not configured"
        )
    
    try:
        extractor = MinerUPDFExtractor(settings.MINERU_API_KEY)
        
        # Run full extraction with polling
        result = await extractor.extract_pdf_with_polling(
            file_url=str(request.file_url),
            is_ocr=request.is_ocr,
            enable_formula=request.enable_formula,
            enable_table=request.enable_table,
            language=request.language,
            data_id=request.data_id,
            extra_formats=request.extra_formats,
            page_ranges=request.page_ranges,
            model_version=request.model_version,
            poll_interval=5,
            max_wait_time=600
        )
        
        return PDFExtractResponse(
            success=True,
            task_id=result.task_id,
            message="Extraction completed",
            result_url=result.full_zip_url
        )
        
    except PDFExtractorError as e:
        raise HTTPException(status_code=400, detail=f"Extraction failed: {e.message}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


 