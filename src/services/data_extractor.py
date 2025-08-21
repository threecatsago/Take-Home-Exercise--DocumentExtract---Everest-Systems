import json
import asyncio
import httpx
from ..config import settings
from .schemas import EMAIL_PREFILL_JSON_RESPONSE_FORMAT
from ..utils.csv_writer import append_to_csv


EXTRACTION_SYSTEM_PROMPT = """
You are an expert data extraction assistant. Your task is to extract specific information from the provided email text and return it as a clean, minified JSON object.
The fields to extract are:
- amount: The numerical payment amount.
- currency: The currency code (e.g., USD, EUR).
- due_date: The date the payment is due.
- description: A brief description of the service or product.
- company: The name of the company sending the invoice.
- contact: The contact email or phone number of the company.
Rules:
1. Only return a single JSON object.
2. Do not include any explanatory text, markdown code blocks (```json), or any other characters before or after the JSON object.
3. If a field is not found in the text, use a null value for that key in the JSON.
"""


EXTRACTION_JSON_RESPONSE_FORMAT = EMAIL_PREFILL_JSON_RESPONSE_FORMAT


class ExtractionError(Exception):
    def __init__(self, message, raw_response=None):
        self.message = message
        self.raw_response = raw_response
        super().__init__(self.message)


REQUEST_TIMEOUT_PRIMARY = float(
    __import__("os").getenv("PREFILL_PRIMARY_TIMEOUT", "25.0")
)
REQUEST_TIMEOUT_FALLBACK = float(
    __import__("os").getenv("PREFILL_FALLBACK_TIMEOUT", "25.0")
)
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


async def _post_with_retry(http_client: httpx.AsyncClient, url: str, json_payload: dict, headers: dict, timeout_seconds: float) -> dict:
    """Post with one quick retry on transient errors to reduce flakiness."""
    attempt = 1
    while attempt <= 2:
        try:
            resp = await http_client.post(url, json=json_payload, headers=headers, timeout=timeout_seconds)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as e:
            status = getattr(e.response, "status_code", None)
            if status in RETRYABLE_STATUS and attempt == 1:
                await asyncio.sleep(1.0)
                attempt += 1
                continue
            raise
        except (httpx.TimeoutException, httpx.RequestError):
            if attempt == 1:
                await asyncio.sleep(1.0)
                attempt += 1
                continue
            raise


async def extract_and_save_data(email_text: str, model: str, http_client: httpx.AsyncClient) -> None:
    messages = [
        {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
        {"role": "user", "content": email_text},
    ]

    payload_base = {"model": model, "messages": messages, "temperature": 0.0}

    # Select backend by model: gpt-5-mini -> OpenAI; otherwise -> OpenRouter
    if model == "gpt-5-mini":
        target_url = settings.OPENAI_API_URL
        api_key = settings.OPENAI_API_KEY
        is_openrouter = False
    else:
        target_url = settings.OPENROUTER_API_URL
        api_key = settings.OPENROUTER_API_KEY
        is_openrouter = True

    if not api_key:
        raise ExtractionError(f"API key for model '{model}' is not configured.")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if is_openrouter:
        headers["HTTP-Referer"] = "http://localhost"
        headers["X-Title"] = "Simple AI Server"

    def _parse_content_to_dict(content):
        if isinstance(content, dict):
            return content
        if isinstance(content, str):
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                start = content.find("{")
                end = content.rfind("}")
                if start != -1 and end != -1 and end > start:
                    try:
                        return json.loads(content[start : end + 1])
                    except json.JSONDecodeError:
                        pass
        raise ExtractionError("Failed to parse LLM response.", raw_response=content)

    # Prefer structured outputs on OpenRouter only; OpenAI path uses plain JSON parsing
    try:
        if is_openrouter:
            # First try structured with a shorter timeout
            structured_payload = {**payload_base, "response_format": EXTRACTION_JSON_RESPONSE_FORMAT}
            try:
                response_data = await _post_with_retry(
                    http_client, target_url, structured_payload, headers, REQUEST_TIMEOUT_PRIMARY
                )
                llm_output_content = response_data["choices"][0]["message"]["content"]
                extracted_data = _parse_content_to_dict(llm_output_content)
            except Exception:
                # Fallback quickly to plain JSON with its own timeout
                response_data = await _post_with_retry(
                    http_client, target_url, payload_base, headers, REQUEST_TIMEOUT_FALLBACK
                )
                llm_output_content = response_data["choices"][0]["message"]["content"]
                extracted_data = _parse_content_to_dict(llm_output_content)
        else:
            # OpenAI path (no json_schema). Keep prompt strict and parse JSON substring.
            response_data = await _post_with_retry(
                http_client, target_url, payload_base, headers, REQUEST_TIMEOUT_PRIMARY
            )
            llm_output_content = response_data["choices"][0]["message"]["content"]
            extracted_data = _parse_content_to_dict(llm_output_content)
    except Exception as inner_e:
        raise ExtractionError(f"LLM API request failed: {inner_e}")
    except (KeyError, IndexError):
        raise ExtractionError("Failed to parse LLM response.")

    try:
        fieldnames = ["amount", "currency", "due_date", "description", "company", "contact"]
        append_to_csv(extracted_data, fieldnames)
    except Exception as e:
        raise ExtractionError(f"Failed to write to CSV file: {e}")

