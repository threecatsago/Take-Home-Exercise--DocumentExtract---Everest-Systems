# PDF Extractor Guide

This project integrates the MinerU API to parse files in PDF, DOC, DOCX, PPT, PPTX, PNG, JPG, and JPEG formats.

## Features

- ✅ Supports multiple document formats
- ✅ Asynchronous processing with polling
- ✅ Robust error handling and retry
- ✅ Pydantic validation
- ✅ RESTful API endpoints
- ✅ Progress monitoring and status query

## Installation & Configuration

### 1. Get MinerU API Token

1. Visit the MinerU website: https://mineru.net
2. Register and apply for an API Token
3. Add the token to `api_keys.txt`:

```txt
MINERU_API_KEY=your_token
```

### 2. Dependencies

The project already includes required dependencies:
- `httpx`: async HTTP client
- `pydantic`: data validation
- `fastapi`: web framework

## Usage

### Method 1: Python Code

#### Simple Usage

```python
import asyncio
from src.services.pdf_extractor import extract_pdf_simple

async def main():
    result = await extract_pdf_simple(
        file_url="https://example.com/document.pdf",
        api_token="your_token",
        is_ocr=True
    )
    print(f"Extraction finished, download URL: {result.full_zip_url}")

asyncio.run(main())
```

#### Advanced Usage

```python
import asyncio
from src.services.pdf_extractor import MinerUPDFExtractor

async def main():
    extractor = MinerUPDFExtractor("your_token")
    
    # Create task
    task_id = await extractor.create_extraction_task(
        file_url="https://example.com/document.pdf",
        is_ocr=True,
        enable_formula=True,
        enable_table=True,
        language="ch",
        data_id="invoice_001"
    )
    
    # Poll and wait for result
    result = await extractor.extract_pdf_with_polling(
        file_url="https://example.com/document.pdf",
        is_ocr=True,
        poll_interval=5,
        max_wait_time=300
    )
    
    print(f"Extraction completed: {result.full_zip_url}")

asyncio.run(main())
```

### Method 2: REST API

#### Start Server

```bash
cd src
python main.py
```

#### API Endpoints

##### 1. Create Extraction Task

```bash
curl -X POST "http://localhost:8000/pdf/extract" \
  -H "Content-Type: application/json" \
  -d '{
    "file_url": "https://example.com/document.pdf",
    "is_ocr": true,
    "enable_formula": true,
    "enable_table": true,
    "language": "en",
    "data_id": "invoice_001"
  }'
```

Response:
```json
{
  "success": true,
  "task_id": "a90e6ab6-44f3-4554-b459-b62fe4c6b436",
  "message": "Task created. Use task_id to poll status",
  "result_url": null
}
```

##### 2. Query Task Status

```bash
curl "http://localhost:8000/pdf/task/a90e6ab6-44f3-4554-b459-b62fe4c6b436"
```

Response:
```json
{
  "task_id": "a90e6ab6-44f3-4554-b459-b62fe4c6b436",
  "state": "done",
  "progress": null,
  "result_url": "https://cdn-mineru.openxlab.org.cn/pdf/xxx.zip",
  "error_message": null
}
```

##### 3. Synchronous Extraction (wait until done)

```bash
curl -X POST "http://localhost:8000/pdf/extract-sync" \
  -H "Content-Type: application/json" \
  -d '{
    "file_url": "https://example.com/document.pdf",
    "is_ocr": true
  }'
```

### Method 3: Test Script

```bash
python scripts/test_pdf_extractor.py
```

## Parameters

### Create Task Parameters

| Field | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| `file_url` | string | yes | - | File URL |
| `is_ocr` | bool | no | false | Enable OCR |
| `enable_formula` | bool | no | true | Enable formula recognition |
| `enable_table` | bool | no | true | Enable table recognition |
| `language` | string | no | "en" | Document language |
| `data_id` | string | no | - | Data ID |
| `extra_formats` | array | no | - | Additional export formats |
| `page_ranges` | string | no | - | Page ranges |
| `model_version` | string | no | "pipeline" | Model version |

### Task States

- `pending`: queued
- `running`: parsing
- `converting`: converting
- `done`: completed
- `failed`: failed

## Output Formats

After completion, you can download a ZIP containing:

- **markdown**: text
- **json**: structured data
- **docx**: Word document (if enabled)
- **html**: webpage (if enabled)

## Error Handling

### Common Errors

1. **API Token not configured**
   ```
   Error: MINERU_API_KEY is not set
   Solution: Add MINERU_API_KEY=your_token to api_keys.txt
   ```

2. **Unsupported file format**
   ```
   Error: Unsupported file type
   Solution: Ensure the file is one of PDF, DOC, DOCX, PPT, PPTX, PNG, JPG, JPEG
   ```

3. **File size limit exceeded**
   ```
   Error: File exceeds 200MB
   Solution: Compress or split the file
   ```

4. **Network timeout**
   ```
   Error: Network request error
   Solution: Check connectivity; ensure the URL is accessible
   ```

### Exception Types

- `PDFExtractorError`: PDF extraction errors
- `HTTPException`: HTTP request errors
- `ValidationError`: Data validation errors

## Best Practices

1. **File Preparation**
   - Ensure the file URL is publicly accessible
   - Keep file size under 200MB
   - Keep page count under 600 pages

2. **Using OCR**
   - Enable OCR for scanned PDFs
   - OCR increases processing time

3. **Polling Strategy**
   - Poll every 5–10 seconds
   - Set a reasonable max wait time

4. **Error Handling**
   - Always check task status
   - Handle network errors and timeouts

## Limitations

- Single file must not exceed 200MB
- Page count must not exceed 600 pages
- Daily quota up to 2000 pages with highest priority
- Due to network limits, some foreign URLs (github, aws) may timeout

## Examples

See also:
- `scripts/test_pdf_extractor.py`: Test script
- `src/api/pdf_extract.py`: API implementation
- `src/services/pdf_extractor.py`: Core service implementation