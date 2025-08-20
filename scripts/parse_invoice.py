#!/usr/bin/env python3
import argparse
import json
import os
import sys
from pathlib import Path

# Ensure project root on sys.path for absolute imports like `pipeline.*`
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipeline.run import run_pipeline_sync


DEFAULT_URL = "https://raw.githubusercontent.com/threecatsago/my-public-files/main/picture_invoice.pdf"
DEFAULT_NAME = "picture-invoice"


def parse_invoice(url: str | None = None, *, name: str = DEFAULT_NAME, is_ocr: bool = True, timeout: int = 900, poll: int = 6):
    """Programmatic entrypoint so users can import and call directly.
    If url is None, fall back to env PARSE_INVOICE_URL or DEFAULT_URL.
    """
    final_url = url or os.getenv("PARSE_INVOICE_URL") or DEFAULT_URL
    return run_pipeline_sync(final_url, name=name, is_ocr=is_ocr, timeout=timeout, poll=poll)


def main():
    parser = argparse.ArgumentParser(description="One-command invoice parsing from a public PDF URL")
    parser.add_argument("url", nargs="?", help="Public URL to the PDF (e.g., GitHub raw link). If omitted, uses PARSE_INVOICE_URL or a built-in demo URL.")
    parser.add_argument("--name", default="run", help="Output folder name under outputs/ (default: run)")
    parser.add_argument("--no-ocr", action="store_true", help="Disable OCR (default: enabled)")
    parser.add_argument("--timeout", type=int, default=900, help="Max wait time in seconds (default: 900)")
    parser.add_argument("--poll", type=int, default=6, help="Poll interval seconds (default: 6)")
    args = parser.parse_args()

    # Allow no-arg running: url from CLI > env > default
    final_url = args.url or os.getenv("PARSE_INVOICE_URL") or DEFAULT_URL

    result = run_pipeline_sync(
        final_url,
        name=args.name,
        is_ocr=not args.no_ocr,
        timeout=args.timeout,
        poll=args.poll,
    )

    # Pretty print outputs
    out_dir = Path("outputs") / args.name
    print("\n✅ Done. Key outputs:")
    print(f"  - {result['files'].get('highlighted_pdf')}")
    print(f"  - {out_dir / 'summary.json'}")
    print(f"  - {out_dir / 'highlight_info.json'}")
    print(f"  - {out_dir / 'ai_answers.json'}")
    print(f"  - {out_dir / 'layout.json'}")
    print(f"  - {out_dir / 'full.md'}")
    print(f"  - {out_dir / 'diagnostics.json'}")
    print("\n🔎 Summary snippet:")
    try:
        print(json.dumps(json.loads((out_dir / 'summary.json').read_text(encoding='utf-8')), indent=2, ensure_ascii=False)[:800])
    except Exception:
        pass


if __name__ == "__main__":
    main()

