"""Shared JSON Schemas for LLM structured outputs."""

# Canonical invoice extraction schema used by both email extraction and PDF pipeline Phase 1
CANONICAL_INVOICE_JSON_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "canonical_invoice_extraction",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "invoice_id": {"type": ["string", "null"], "description": "Invoice number"},
                "due_date": {"type": ["string", "null"], "description": "Due date in YYYY-MM-DD format"},
                "total_amount": {"type": ["number", "null"], "description": "Total amount numeric"},
                "currency": {"type": ["string", "null"], "description": "Currency code if present"},
                "company": {"type": ["string", "null"], "description": "Company name"},
                "contact": {"type": ["string", "null"], "description": "Contact email or phone"},
                "description": {"type": ["string", "null"], "description": "Service description"},
            },
            "required": [
                "invoice_id",
                "due_date",
                "total_amount",
                "currency",
                "company",
                "contact",
                "description",
            ],
            "additionalProperties": False,
        },
    },
}

# Email prefill extraction schema (aligns with /v1/prefill CSV headers)
EMAIL_PREFILL_JSON_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "email_prefill_extraction",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "amount": {"type": ["number", "null"], "description": "Numerical payment amount"},
                "currency": {"type": ["string", "null"], "description": "Currency code (e.g., USD, EUR)"},
                "due_date": {"type": ["string", "null"], "description": "Due date (prefer YYYY-MM-DD if possible)"},
                "description": {"type": ["string", "null"], "description": "Brief description of the service or product"},
                "company": {"type": ["string", "null"], "description": "Company name"},
                "contact": {"type": ["string", "null"], "description": "Company contact email or phone"},
            },
            "required": [
                "amount",
                "currency",
                "due_date",
                "description",
                "company",
                "contact",
            ],
            "additionalProperties": False,
        },
    },
}

