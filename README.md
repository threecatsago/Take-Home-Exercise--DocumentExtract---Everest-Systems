# Simple AI Server (FastAPI) — Candidate Submission

Thank you for reviewing my take-home challenge. I kept the solution simple, production-conscious, and easy to run. I’m grateful for your time, and I’m happy to iterate further based on your feedback.

## What’s Inside

- Chat Completions proxy compatible with the OpenAI API format
- Email data extraction to CSV (`/v1/prefill`)
- PDF parsing with MinerU (async + sync modes)
- End-to-end pipeline to visualize extracted fields on the PDF
- Clear tests and a single-command local run on `localhost:8090`

## Architecture at a Glance

- FastAPI app in `src/main.py`, with routers in `src/api/`
- Provider routing:
  - `gpt-5-mini` → OpenAI
  - any other model (e.g., `deepseek/deepseek-chat-v3-0324:free`) → OpenRouter
- Keys resolved from `api_keys.txt` or environment variables (`src/config.py`)
- CSV output: `data.csv` in repo root
- PDF pipeline outputs under `outputs/<run_name>/`

## Quick Start

### 1) Python & dependencies

```bash
python -V   # Python 3.10+
pip install -r requirements.txt
```

### 2) Configure API keys

Provide keys via `api_keys.txt` (recommended) or environment variables:

```bash
cat > api_keys.txt << 'EOF'
OPENAI_API_KEY=sk-your-openai-project-key
OPENROUTER_API_KEY=sk-your-openrouter-key
MINERU_API_KEY=your-mineru-token
EOF
```

Notes:
- OpenAI key here is a Project API Key. Some org setups require extra verification/association fields on the OpenAI side. Since this server simply proxies, please ensure the Project key is valid and permitted for the Chat Completions API. For evaluation, please prefer testing with OpenRouter first to conserve OpenAI budget.
- Recommended free OpenRouter model for testing: `deepseek/deepseek-chat-v3-0324:free`. You can also try `qwen/qwen2.5-7b-instruct:free` or others available under free tiers.

### 3) Run the server (localhost:8090)

```bash
python -m uvicorn src.main:app --host 127.0.0.1 --port 8090
```

Health check: `GET http://localhost:8090/` → `{ "status": "AI server is running" }`

## Endpoints

### 1) Chat Completions (OpenAI-compatible)

POST `/v1/chat/completions`

Example (OpenRouter free model):

```bash
curl -X POST http://localhost:8090/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "deepseek/deepseek-chat-v3-0324:free",
    "messages": [{"role": "user", "content": "Say Hi!"}],
    "max_tokens": 10
  }'
```

Example (OpenAI `gpt-5-mini`, if you choose to use it):

```bash
curl -X POST http://localhost:8090/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "gpt-5-mini",
    "messages": [{"role": "user", "content": "Say Hi!"}],
    "max_tokens": 10
  }'
```

Routing behavior: if `model == "gpt-5-mini"` → routed to OpenAI; otherwise → OpenRouter.

### 2) Email Data Extraction → CSV

POST `/v1/prefill`

Request body:

```json
{
  "email_text": "...",
  "model": "deepseek/deepseek-chat-v3-0324:free"
}
```

Response:

```json
{"success": true, "message": "data extracted and written"}
```

Extracted fields and CSV headers:

- amount
- currency
- due_date
- description
- company
- contact

The CSV is appended to `data.csv` at the repo root.

### 3) PDF Extraction (MinerU)

MinerU supports PDF/DOC/DOCX/PPT/PPTX/PNG/JPG/JPEG. Two modes are provided:

- Async: `POST /pdf/extract` → returns a `task_id`; then `GET /pdf/task/{task_id}` to poll status
- Sync: `POST /pdf/extract-sync` → waits for completion and returns a `result_url` (ZIP)

Example payload:

```json
{
  "file_url": "https://example.com/invoice.pdf",
  "is_ocr": true,
  "enable_formula": true,
  "enable_table": true,
  "language": "en",
  "model_version": "pipeline"
}
```

### 4) End-to-End Pipeline with Visual Overlay

POST `/pipeline/run`

Runs MinerU + structured extraction + page/box mapping, and saves artifacts under `outputs/<name>/`. The response includes canonical JSON, a summary, and file paths. One artifact is a highlighted PDF for visual inspection.

## Visual Result Samples

These images are included in the repo and illustrate PDF parsing and localization (including table regions):

![PDF parsing sample 1](image.png)

![PDF parsing sample 2](image%20copy.png)

## Tests

There is a public test script that spins up the server (if not running), calls endpoints, and exercises PDF extraction:

```bash
python public_test.py
```

Notes:
- If `MINERU_API_KEY` is not set, PDF tests are skipped gracefully.
- The script prefers OpenRouter free models to conserve OpenAI budget.

## Implementation Notes

- Provider routing and headers are handled in `src/api/chat.py` and `src/services/data_extractor.py`.
- Keys are resolved in `src/config.py` from `api_keys.txt` or environment variables.
- Structured outputs on OpenRouter use a JSON Schema; OpenAI path parses strict JSON text returned by the model.
- PDF integration and polling are implemented under `src/api/pdf_extract.py` and `src/services/pdf_extractor.py`.
- The end-to-end pipeline is in `src/api/pipeline.py` and `pipeline/run.py`.

## Roadmap (future improvements)

- Streaming chat responses (SSE) for real-time token updates
- Multi-candidate extraction with confidence thresholds and Human-in-the-Loop selection
- Database integration and a lightweight UI to review/edit extracted fields, then persist
- Logging of human corrections to a dataset for future fine-tuning or few-shot prompts

## Thank You

I appreciate your time reviewing this project. I aimed for clarity, correctness, and pragmatic reliability. I’m happy to adapt it further to your product needs.
