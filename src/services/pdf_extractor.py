import asyncio
import json
import time
from typing import Optional, Dict, Any, List
from enum import Enum
import httpx
from pydantic import BaseModel, Field, HttpUrl
from ..config import settings


class TaskState(str, Enum):
    """Task state enumeration"""
    PENDING = "pending"  # queued
    RUNNING = "running"  # parsing
    CONVERTING = "converting"  # converting formats
    DONE = "done"  # completed
    FAILED = "failed"  # failed


class ExtractProgress(BaseModel):
    """Extraction progress information"""
    extracted_pages: int = Field(..., description="Number of pages parsed")
    total_pages: int = Field(..., description="Total number of pages")
    start_time: str = Field(..., description="Extraction start time")


class TaskResult(BaseModel):
    """Final task result"""
    task_id: str = Field(..., description="Task ID")
    data_id: Optional[str] = Field(None, description="Data ID")
    state: TaskState = Field(..., description="Task state")
    full_zip_url: Optional[str] = Field(None, description="Result ZIP URL")
    err_msg: Optional[str] = Field(None, description="Error message")
    extract_progress: Optional[ExtractProgress] = Field(None, description="Progress info")


class MinerUResponse(BaseModel):
    """MinerU API response (lenient: trace_id/data may be missing on errors)"""
    code: int = Field(..., description="Status code")
    msg: str = Field(..., description="Message from API")
    trace_id: Optional[str] = Field(None, description="Trace ID")
    data: Optional[Dict[str, Any]] = Field(None, description="Payload data")


class CreateTaskRequest(BaseModel):
    """Create extraction task request"""
    url: HttpUrl = Field(..., description="File URL")
    is_ocr: bool = Field(False, description="Enable OCR")
    enable_formula: bool = Field(True, description="Enable formula recognition")
    enable_table: bool = Field(True, description="Enable table recognition")
    language: str = Field("ch", description="Document language")
    data_id: Optional[str] = Field(None, description="Data ID")
    callback: Optional[str] = Field(None, description="Callback URL")
    seed: Optional[str] = Field(None, description="Random seed")
    extra_formats: Optional[List[str]] = Field(None, description="Additional export formats")
    page_ranges: Optional[str] = Field(None, description="Page ranges")
    model_version: str = Field("pipeline", description="Model version")
    
    # Avoid Pydantic v2 warnings for reserved namespaces
    model_config = {
        'protected_namespaces': ()
    }


class PDFExtractorError(Exception):
    """Domain error for PDF extraction"""
    def __init__(self, message: str, task_id: Optional[str] = None, trace_id: Optional[str] = None):
        self.message = message
        self.task_id = task_id
        self.trace_id = trace_id
        super().__init__(self.message)


class MinerUPDFExtractor:
    """MinerU PDF extractor"""
    
    def __init__(self, api_token: str):
        self.api_token = api_token
        self.base_url = "https://mineru.net/api/v4"
        self.headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_token}"
        }
    
    async def create_extraction_task(
        self, 
        file_url: str, 
        is_ocr: bool = False,
        enable_formula: bool = True,
        enable_table: bool = True,
        language: str = "ch",
        data_id: Optional[str] = None,
        **kwargs
    ) -> str:
        """
        Create an extraction task on MinerU.
        
        Args:
            file_url: PDF file URL
            is_ocr: Whether to enable OCR
            enable_formula: Enable formula recognition
            enable_table: Enable table recognition
            language: Language of the document
            data_id: Optional data ID
            **kwargs: Additional parameters supported by MinerU
            
        Returns:
            task_id: Task ID returned by MinerU
            
        Raises:
            PDFExtractorError: If creation failed
        """
        async with httpx.AsyncClient() as client:
            url = f"{self.base_url}/extract/task"
            
            request_data = CreateTaskRequest(
                url=file_url,
                is_ocr=is_ocr,
                enable_formula=enable_formula,
                enable_table=enable_table,
                language=language,
                data_id=data_id,
                **kwargs
            )
            
            try:
                response = await client.post(
                    url,
                    headers=self.headers,
                    json=request_data.model_dump(exclude_none=True, mode='json'),
                    timeout=30.0
                )
                response.raise_for_status()
                
                raw = response.json()
                # Read basic fields first to avoid schema errors when fields are missing on error
                code = raw.get("code")
                msg = raw.get("msg", "")
                trace_id = raw.get("trace_id")
                if code != 0:
                    raise PDFExtractorError(
                        f"Create task failed: {msg or 'unknown error'}",
                        trace_id=trace_id,
                    )
                data = raw.get("data") or {}
                task_id = data.get("task_id")
                if not task_id:
                    raise PDFExtractorError("Missing task_id in response", trace_id=trace_id)
                return task_id
                
            except httpx.HTTPStatusError as e:
                # Upstream non-2xx
                try:
                    raw = e.response.json()
                    msg = raw.get("msg") or e.response.text
                except Exception:
                    msg = e.response.text
                raise PDFExtractorError(f"HTTP request failed: {e.response.status_code} - {msg}")
            except httpx.RequestError as e:
                raise PDFExtractorError(f"Network request error: {str(e)}")
            except PDFExtractorError:
                raise
            except Exception as e:
                raise PDFExtractorError(f"Create task exception: {str(e)}")
    
    async def get_task_result(self, task_id: str) -> TaskResult:
        """
        Get task result by task_id.
        
        Raises:
            PDFExtractorError: On failure
        """
        async with httpx.AsyncClient() as client:
            url = f"{self.base_url}/extract/task/{task_id}"
            
            try:
                response = await client.get(
                    url,
                    headers=self.headers,
                    timeout=30.0
                )
                response.raise_for_status()
                
                raw = response.json()
                code = raw.get("code")
                msg = raw.get("msg", "")
                trace_id = raw.get("trace_id")
                if code != 0:
                    raise PDFExtractorError(
                        f"Get task result failed: {msg or 'unknown error'}",
                        task_id=task_id,
                        trace_id=trace_id,
                    )
                data = raw.get("data") or {}
                return TaskResult(**data)
                
            except httpx.HTTPStatusError as e:
                try:
                    raw = e.response.json()
                    msg = raw.get("msg") or e.response.text
                except Exception:
                    msg = e.response.text
                raise PDFExtractorError(f"HTTP request failed: {e.response.status_code} - {msg}")
            except httpx.RequestError as e:
                raise PDFExtractorError(f"Network request error: {str(e)}")
            except PDFExtractorError:
                raise
            except Exception as e:
                raise PDFExtractorError(f"Get task result exception: {str(e)}")
    
    async def extract_pdf_with_polling(
        self,
        file_url: str,
        is_ocr: bool = False,
        enable_formula: bool = True,
        enable_table: bool = True,
        language: str = "ch",
        data_id: Optional[str] = None,
        poll_interval: int = 5,
        max_wait_time: int = 300,
        **kwargs
    ) -> TaskResult:
        """
        Extract PDF with polling until completion or timeout.
        """
        # Create task
        task_id = await self.create_extraction_task(
            file_url=file_url,
            is_ocr=is_ocr,
            enable_formula=enable_formula,
            enable_table=enable_table,
            language=language,
            data_id=data_id,
            **kwargs
        )
        
        # Polling loop
        start_time = time.time()
        while True:
            if time.time() - start_time > max_wait_time:
                raise PDFExtractorError(
                    f"Wait timeout, task_id: {task_id}",
                    task_id=task_id
                )
            
            result = await self.get_task_result(task_id)
            
            if result.state == TaskState.DONE:
                return result
            elif result.state == TaskState.FAILED:
                raise PDFExtractorError(
                    f"Task failed: {result.err_msg}",
                    task_id=task_id
                )
            elif result.state in [TaskState.PENDING, TaskState.RUNNING, TaskState.CONVERTING]:
                # Print progress
                if result.extract_progress:
                    print(f"Task {task_id} progress: {result.extract_progress.extracted_pages}/{result.extract_progress.total_pages} pages")
                else:
                    print(f"Task {task_id} state: {result.state}")
                
                await asyncio.sleep(poll_interval)
            else:
                raise PDFExtractorError(
                    f"Unknown task state: {result.state}",
                    task_id=task_id
                )


# Convenience function
async def extract_pdf_simple(
    file_url: str,
    api_token: str,
    is_ocr: bool = False,
    **kwargs
) -> TaskResult:
    """
    Simple helper for PDF extraction with polling.
    """
    extractor = MinerUPDFExtractor(api_token)
    return await extractor.extract_pdf_with_polling(
        file_url=file_url,
        is_ocr=is_ocr,
        **kwargs
    ) 