#!/usr/bin/env python3
"""
End-to-end Invoice Processing (Minimal artifacts)
- Input: Public PDF URL
- Steps: MinerU parse -> read full.md/layout.json in-memory -> Two-phase AI -> Overlay PDF highlights
- Outputs:
  - outputs/<name>/highlighted.pdf
  - outputs/<name>/summary.json
src/ directory remains unchanged.
"""

import argparse
import asyncio
import io
import json
import os
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
import zipfile
import time

import httpx

# Project imports
from src.config import settings
from src.services.pdf_extractor import MinerUPDFExtractor, PDFExtractorError, TaskState
from src.services.ai_extraction_workflow import run_ai_workflow
from src.utils.pdf_overlay_highlighter import create_overlay_highlighted_pdf


async def download_bytes(url: str, timeout: float = 60.0) -> bytes:
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.content

async def is_url_fast_enough(url: str, *, timeout: float = 5.0, max_bytes: int = 200_000) -> bool:
    """Quick preflight: try to fetch a small chunk quickly. If slow/timeout, return False."""
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            async with client.stream('GET', url) as r:
                r.raise_for_status()
                total = 0
                async for chunk in r.aiter_bytes():
                    total += len(chunk)
                    if total >= max_bytes:
                        break
        return True
    except Exception:
        return False

async def upload_to_transfersh(file_bytes: bytes, filename: str, timeout: float = 60.0) -> str:
    """Upload bytes to transfer.sh and return a public URL."""
    upload_url = f"https://transfer.sh/{filename}"
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        resp = await client.put(upload_url, content=file_bytes)
        resp.raise_for_status()
        # Body contains the final URL
        return resp.text.strip()

async def upload_to_fileio(file_bytes: bytes, filename: str, timeout: float = 60.0) -> str:
    """Upload bytes to file.io and return a public URL (expires automatically)."""
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        files = {"file": (filename, file_bytes, "application/pdf")}
        resp = await client.post("https://file.io/", files=files)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("success"):
            raise RuntimeError(f"file.io upload failed: {data}")
        return data["link"]

async def upload_to_0x0(file_bytes: bytes, filename: str, timeout: float = 60.0) -> str:
    """Upload to 0x0.st public paste service and return URL."""
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        files = {"file": (filename, file_bytes, "application/pdf")}
        resp = await client.post("https://0x0.st", files=files)
        resp.raise_for_status()
        return resp.text.strip()


def read_zip_entries(zip_bytes: bytes) -> Tuple[Optional[str], Optional[str], Optional[bytes]]:
    """Return (full_md_text, layout_json_text, origin_pdf_bytes) from mineru zip."""
    full_md_text = None
    layout_json_text = None
    origin_pdf_bytes = None

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        # Find candidates
        md_names = [n for n in zf.namelist() if n.lower().endswith("full.md")]
        layout_names = [n for n in zf.namelist() if n.lower().endswith("layout.json")]
        origin_pdf_names = [n for n in zf.namelist() if n.lower().endswith("_origin.pdf")] or \
                           [n for n in zf.namelist() if n.lower().endswith(".pdf")]

        if md_names:
            with zf.open(md_names[0], 'r') as f:
                full_md_text = f.read().decode('utf-8', errors='ignore')
        if layout_names:
            with zf.open(layout_names[0], 'r') as f:
                layout_json_text = f.read().decode('utf-8', errors='ignore')
        if origin_pdf_names:
            with zf.open(origin_pdf_names[0], 'r') as f:
                origin_pdf_bytes = f.read()

    return full_md_text, layout_json_text, origin_pdf_bytes


async def choose_fast_or_mirror(url: str, *, preflight_timeout: float = 5.0, preflight_bytes: int = 150_000) -> str:
    """Return a URL that is fast enough for MinerU. If the original URL is slow, mirror it.
    - Conservative: only mirror when preflight fails (timeout/too slow/error)
    - Mirror priority: 0x0.st -> file.io -> transfer.sh
    """
    ok = await is_url_fast_enough(url, timeout=preflight_timeout, max_bytes=preflight_bytes)
    if ok:
        return url
    # Preflight failed → mirror once
    pdf_bytes = await download_bytes(url, timeout=120.0)
    try:
        return await upload_to_0x0(pdf_bytes, "invoice.pdf")
    except Exception:
        try:
            return await upload_to_fileio(pdf_bytes, "invoice.pdf")
        except Exception:
            return await upload_to_transfersh(pdf_bytes, "invoice.pdf")

async def force_mirror(url: str) -> str:
    pdf_bytes = await download_bytes(url, timeout=120.0)
    try:
        return await upload_to_0x0(pdf_bytes, "invoice.pdf")
    except Exception:
        try:
            return await upload_to_fileio(pdf_bytes, "invoice.pdf")
        except Exception:
            return await upload_to_transfersh(pdf_bytes, "invoice.pdf")

async def extract_with_early_mirror(
    extractor: MinerUPDFExtractor,
    orig_url: str,
    *,
    is_ocr: bool,
    language: str,
    poll_interval: int,
    max_wait_time: int,
    pending_streak_threshold: int = 5,
) -> Any:
    """Create task and poll with early mirror fallback when stuck in PENDING too long.
    - First try preflighted URL (maybe original or mirrored depending on speed)
    - If consecutive PENDING (no progress) >= threshold, mirror and restart once
    """
    attempt = 1
    chosen_url = await choose_fast_or_mirror(orig_url, preflight_timeout=5.0, preflight_bytes=150_000)
    while attempt <= 2:
        # Create task
        task_id = await extractor.create_extraction_task(
            file_url=chosen_url,
            is_ocr=is_ocr,
            enable_formula=True,
            enable_table=True,
            language=language,
        )
        start = time.time()
        pending_streak = 0
        while True:
            if time.time() - start > max_wait_time:
                raise PDFExtractorError(f"Timeout waiting for task: {task_id}", task_id=task_id)
            result = await extractor.get_task_result(task_id)
            if result.state == TaskState.DONE:
                return result
            if result.state == TaskState.FAILED:
                raise PDFExtractorError(f"Task failed: {result.err_msg}", task_id=task_id)
            if result.state in (TaskState.PENDING, TaskState.RUNNING, TaskState.CONVERTING):
                if result.extract_progress:
                    print(f"Task {task_id} progress: {result.extract_progress.extracted_pages}/{result.extract_progress.total_pages} pages")
                    pending_streak = 0
                else:
                    print(f"Task {task_id} state: {result.state}")
                    if result.state == TaskState.PENDING:
                        pending_streak += 1
                    else:
                        pending_streak = 0
                # Early mirror when stuck in PENDING without progress
                if pending_streak >= pending_streak_threshold and attempt == 1:
                    print("⚠️ Too many PENDING polls without progress. Mirroring source and restarting...")
                    chosen_url = await force_mirror(orig_url)
                    attempt += 1
                    break
                await asyncio.sleep(poll_interval)
            else:
                raise PDFExtractorError(f"Unknown task state: {result.state}", task_id=task_id)


async def process_invoice(url: str, output_dir: Path, *, is_ocr: bool = True, poll_interval: int = 6, max_wait_time: int = 900) -> Dict[str, Any]:
    if not settings.MINERU_API_KEY:
        raise RuntimeError("MINERU_API_KEY is not configured. Add it to environment or api_keys.txt.")
    if not settings.OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not configured. Add it to environment or api_keys.txt.")

    extractor = MinerUPDFExtractor(settings.MINERU_API_KEY)

    # 1) Generic preflight (any URL). Only mirror when preflight fails.
    chosen_url = await choose_fast_or_mirror(url, preflight_timeout=5.0, preflight_bytes=150_000)

    # 1) Submit MinerU task and poll (with fallback upload if source is slow)
    print(f"Submitting to MinerU: {chosen_url}")
    try:
        task_result = await extract_with_early_mirror(
            extractor,
            url,
            is_ocr=is_ocr,
            language="en",
            poll_interval=poll_interval,
            max_wait_time=max_wait_time,
        )
    except PDFExtractorError as e:
        # Fallback on any mineru-side read/timeout/unsupported errors by mirroring
        print(f"⚠️  MinerU create/poll failed: {e}. Falling back by re-hosting the PDF...")
        pdf_bytes = await download_bytes(url, timeout=120.0)
        mirror_errors = []
        mirror_url = None
        for uploader in (upload_to_transfersh, upload_to_fileio, upload_to_0x0):
            try:
                mirror_url = await uploader(pdf_bytes, "invoice.pdf")
                print(f"🔁 Retrying with mirror: {mirror_url}")
                task_result = await extractor.extract_pdf_with_polling(
                    file_url=mirror_url,
                    is_ocr=is_ocr,
                    language="en",
                    poll_interval=poll_interval,
                    max_wait_time=max_wait_time
                )
                break
            except Exception as ue:
                mirror_errors.append(str(ue))
                continue
        if mirror_url is None:
            raise PDFExtractorError("Mirror upload failed: " + " | ".join(mirror_errors))

    if not task_result.full_zip_url:
        raise PDFExtractorError("MinerU did not return full_zip_url", task_id=task_result.task_id)

    # 2) Download result zip (memory) and read needed files
    print("Downloading MinerU ZIP...")
    zip_bytes = await download_bytes(task_result.full_zip_url)
    full_md_text, layout_json_text, origin_pdf_bytes = read_zip_entries(zip_bytes)

    if not full_md_text or not layout_json_text:
        raise RuntimeError("ZIP missing full.md or layout.json; cannot continue.")

    # If origin pdf not included, download original pdf bytes from URL
    if origin_pdf_bytes is None:
        print("Origin PDF not present in ZIP; downloading from source URL...")
        origin_pdf_bytes = await download_bytes(url)

    # 3) Run two-phase AI workflow
    print("Running AI workflow (extraction + localization)...")
    layout_data = json.loads(layout_json_text)
    workflow_result = await run_ai_workflow(full_md_text, layout_data)

    # 4) Persist outputs minimally
    output_dir.mkdir(parents=True, exist_ok=True)
    # Save pdf to temp file to feed overlay highlighter
    origin_pdf_path = output_dir / "origin.pdf"
    origin_pdf_path.write_bytes(origin_pdf_bytes)

    highlighted_pdf_path = output_dir / "highlighted.pdf"
    create_overlay_highlighted_pdf(str(origin_pdf_path), workflow_result["highlight_info"], str(highlighted_pdf_path))

    # Persist raw highlight info for inspection
    highlight_info_path = output_dir / "highlight_info.json"
    (highlight_info_path).write_text(
        json.dumps(workflow_result.get("highlight_info", []), indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    # Persist layout.json and full.md for debugging (small, helpful)
    (output_dir / "layout.json").write_text(layout_json_text, encoding="utf-8")
    (output_dir / "full.md").write_text(full_md_text, encoding="utf-8")

    summary = {
        "source_url": url,
        "task_id": task_result.task_id,
        "canonical_data": workflow_result.get("canonical_data"),
        "summary": workflow_result.get("summary"),
        "files": {
            "highlighted_pdf": str(highlighted_pdf_path),
            "origin_pdf": str(origin_pdf_path)
        }
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')

    # Save AI answers (Phase1 + Phase2) for inspection
    ai_answers = {
        "canonical_data": workflow_result.get("canonical_data"),
        "localization_results": workflow_result.get("localization_results", []),
    }
    (output_dir / "ai_answers.json").write_text(json.dumps(ai_answers, indent=2, ensure_ascii=False), encoding='utf-8')

    # Diagnostics: which fields missed highlighing
    canon = workflow_result.get("canonical_data", {}) or {}
    wanted = [
        ("invoice_id", canon.get("invoice_id")),
        ("due_date", canon.get("due_date")),
        ("total_amount", canon.get("total_amount")),
        ("company", canon.get("company")),
        ("contact", canon.get("contact")),
        ("description", canon.get("description")),
    ]
    hits = workflow_result.get("highlight_info", [])
    hit_fields = {h.get("field_name") for h in hits}
    missing = [f for f,v in wanted if v is not None and f not in hit_fields]
    (output_dir / "diagnostics.json").write_text(
        json.dumps({"missing_fields": missing}, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    # Keep directory clean: remove temp origin.pdf
    try:
        origin_pdf_path.unlink(missing_ok=True)
    except Exception:
        pass

    # Optional: keep only final artifacts (already in output_dir); nothing else on disk
    return summary


async def main():
    parser = argparse.ArgumentParser(description="Run end-to-end invoice processing from a PDF URL")
    parser.add_argument("--url", default="https://raw.githubusercontent.com/threecatsago/my-public-files/main/sample-invoice.pdf", help="Public URL to the PDF")
    parser.add_argument("--name", default="sample-invoice", help="Output folder name under outputs/")
    parser.add_argument("--no-ocr", action="store_true", help="Disable OCR (default: enabled)")
    parser.add_argument("--timeout", type=int, default=900, help="Max wait time in seconds (default: 900)")
    parser.add_argument("--poll", type=int, default=6, help="Poll interval seconds (default: 6)")
    args = parser.parse_args()

    out_dir = Path("outputs") / args.name

    try:
        summary = await process_invoice(
            args.url,
            out_dir,
            is_ocr=not args.no_ocr,
            poll_interval=args.poll,
            max_wait_time=args.timeout,
        )
        print("\n✅ Done. Outputs:")
        print(f"  - {summary['files']['highlighted_pdf']}")
        print(f"  - {out_dir / 'summary.json'}")
        print(f"  - {out_dir / 'highlight_info.json'}")
        print(f"  - {out_dir / 'ai_answers.json'}")
        print(f"  - {out_dir / 'layout.json'}")
        print(f"  - {out_dir / 'full.md'}")
        print(f"  - {out_dir / 'diagnostics.json'}")
        # Print a few hits for quick inspection
        # Read from file to avoid referencing local variable
        try:
            his = json.loads((out_dir / 'highlight_info.json').read_text(encoding='utf-8'))
        except Exception:
            his = []
        if his:
            print("\n🔎 Sample highlight hits:")
            for h in his[:3]:
                bbox = h.get("bbox", {})
                print(f"  - {h['field_name']} @ page {h['page_idx']} bbox({bbox.get('x1')},{bbox.get('y1')},{bbox.get('x2')},{bbox.get('y2')}) text='{h.get('original_snippet','')[:60]}'")
    except Exception as e:
        print(f"❌ Failed: {e}")
        raise


if __name__ == "__main__":
    asyncio.run(main())


# Public API (no CLI): call this from Python code to avoid command-line
def run_pipeline_sync(url: str, name: str = "run", *, is_ocr: bool = True, timeout: int = 900, poll: int = 6) -> Dict[str, Any]:
    """Synchronous helper to run the pipeline entirely from code.
    Returns the summary dict with output paths.
    """
    out_dir = Path("outputs") / name
    async def _run():
        return await process_invoice(url, out_dir, is_ocr=is_ocr, poll_interval=poll, max_wait_time=timeout)
    return asyncio.run(_run())