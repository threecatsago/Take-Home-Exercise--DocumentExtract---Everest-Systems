"""
Two-Phase AI Workflow for Document Processing
Phase 1: Canonical Data Extraction
Phase 2: AI-Powered Localization
"""

import json
import asyncio
import re
import html as html_module
from typing import Dict, List, Optional, Tuple, Any
import httpx
from pydantic import BaseModel, Field
from ..config import settings
from .schemas import CANONICAL_INVOICE_JSON_RESPONSE_FORMAT


class CanonicalData(BaseModel):
    """Standardized extracted data"""
    invoice_id: Optional[str] = Field(None, description="Invoice number")
    due_date: Optional[str] = Field(None, description="Due date in YYYY-MM-DD format")
    total_amount: Optional[float] = Field(None, description="Total amount as number")
    company: Optional[str] = Field(None, description="Company name")
    contact: Optional[str] = Field(None, description="Contact information")
    description: Optional[str] = Field(None, description="Service description")


class LocalizationResult(BaseModel):
    """Result of text localization"""
    field_name: str = Field(..., description="Field name")
    canonical_value: str = Field(..., description="Standardized value")
    original_snippet: str = Field(..., description="Original text snippet")
    confidence: float = Field(..., description="Confidence score")


class BoundingBox(BaseModel):
    """Bounding box coordinates"""
    x1: float = Field(..., description="Left coordinate")
    y1: float = Field(..., description="Top coordinate")
    x2: float = Field(..., description="Right coordinate")
    y2: float = Field(..., description="Bottom coordinate")


class HighlightInfo(BaseModel):
    """Highlight information for frontend"""
    field_name: str = Field(..., description="Field name")
    canonical_value: str = Field(..., description="Standardized value")
    original_snippet: str = Field(..., description="Original text snippet")
    bbox: BoundingBox = Field(..., description="Bounding box coordinates")
    page_idx: int = Field(..., description="Page index")
    confidence: float = Field(..., description="Confidence score")


class AIExtractionWorkflow:
    """Two-phase AI workflow for document processing"""
    
    def __init__(self, model: str = "openai/gpt-4o-mini"):
        self.model = model
        self.headers = {
            "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost",
            "X-Title": "AI Extraction Workflow",
        }
    
    async def phase1_canonical_extraction(self, text_content: str) -> CanonicalData:
        """
        Phase 1: Extract and standardize data using AI
        """
        prompt = f"""You are a high-precision document analysis AI. Please extract key information from the following text and return it in standardized JSON format.

Text:
\"\"\"
{text_content}
\"\"\"

Please extract the following fields and standardize them:
- invoice_id: Return the invoice number, correcting obvious OCR errors (e.g., O vs 0)
- due_date: Standardize to "YYYY-MM-DD" format
- total_amount: Return only the numeric value
- company: Company name
- contact: Contact email or phone
- description: Brief description of services

Return a clean JSON object with these fields. If a field is not found, use null.

JSON Output:"""

        messages = [
            {"role": "system", "content": "You are a precise document analysis AI. Extract and standardize information accurately."},
            {"role": "user", "content": prompt}
        ]

        async with httpx.AsyncClient() as client:
            # Prefer structured outputs when provider supports it
            try:
                response = await client.post(
                    settings.OPENROUTER_API_URL,
                    headers=self.headers,
                    json={
                        "model": self.model,
                        "messages": messages,
                        "temperature": 0.0,
                        "max_tokens": 1000,
                        "response_format": CANONICAL_INVOICE_JSON_RESPONSE_FORMAT,
                    },
                    timeout=30.0,
                )
                response.raise_for_status()
                result = response.json()
                content = result["choices"][0]["message"]["content"]
                if isinstance(content, str):
                    data = json.loads(content)
                else:
                    data = content
                return CanonicalData(**data)
            except Exception:
                # Fallback: parse from free-form JSON text
                response = await client.post(
                    settings.OPENROUTER_API_URL,
                    headers=self.headers,
                    json={
                        "model": self.model,
                        "messages": messages,
                        "temperature": 0.0,
                        "max_tokens": 1000,
                    },
                    timeout=30.0,
                )
                response.raise_for_status()
                result = response.json()
                content = result["choices"][0]["message"]["content"]
                json_start = content.find('{')
                json_end = content.rfind('}') + 1
                json_str = content[json_start:json_end]
                data = json.loads(json_str)
                return CanonicalData(**data)
    
    async def phase2_localization(self, text_content: str, field_name: str, canonical_value: str) -> LocalizationResult:
        """
        Phase 2: Locate original text snippets using AI
        """
        if not canonical_value:
            return LocalizationResult(
                field_name=field_name,
                canonical_value="",
                original_snippet="",
                confidence=0.0
            )
        
        prompt = f"""You are a text localization assistant. Your task is to find the original text snippet in the given document that corresponds to the standardized answer.

**Rules**:
1. Your response must be an exact excerpt from the original text.
2. Do not create, modify, or interpret text.
3. Return the shortest snippet that completely expresses the answer.
4. If you cannot find an exact match, return the closest match.

---
**Original Text**:
\"\"\"
{text_content}
\"\"\"
---

**Field**: {field_name}
**Standardized Answer**: "{canonical_value}"

Please find and return the corresponding original text snippet:"""

        messages = [
            {"role": "system", "content": "You are a precise text localization AI. Find exact text matches in documents."},
            {"role": "user", "content": prompt}
        ]

        async with httpx.AsyncClient() as client:
            response = await client.post(
                settings.OPENROUTER_API_URL,
                headers=self.headers,
                json={
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0.0,
                    "max_tokens": 200
                },
                timeout=30.0
            )
            response.raise_for_status()
            
            result = response.json()
            original_snippet = result["choices"][0]["message"]["content"].strip()
            
            # Calculate confidence based on similarity
            confidence = self._calculate_confidence(canonical_value, original_snippet)
            
            return LocalizationResult(
                field_name=field_name,
                canonical_value=canonical_value,
                original_snippet=original_snippet,
                confidence=confidence
            )
    
    def _calculate_confidence(self, canonical_value: str, original_snippet: str) -> float:
        """
        Calculate confidence score based on text similarity
        """
        if not original_snippet:
            return 0.0
        
        # Simple similarity calculation
        canonical_lower = canonical_value.lower()
        original_lower = original_snippet.lower()
        
        if canonical_lower in original_lower or original_lower in canonical_lower:
            return 1.0
        
        # Calculate character-level similarity
        common_chars = sum(1 for c in canonical_lower if c in original_lower)
        total_chars = max(len(canonical_lower), len(original_lower))
        
        return common_chars / total_chars if total_chars > 0 else 0.0
    
    def _normalize_text(self, text: str) -> str:
        """Normalize text for robust matching: lowercase and collapse spaces/punctuation."""
        import re
        import unicodedata
        if not text:
            return ""
        # remove accents
        text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
        # keep letters, digits and a few separators
        cleaned = re.sub(r"[^0-9a-zA-Z@\.\-]+", " ", text)
        # collapse typical thousand separators (spaces/commas) between digits
        cleaned = re.sub(r"(?<=\d)[\s,](?=\d)", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
        return cleaned

    def _token_overlap(self, a: str, b: str) -> float:
        """Return token Jaccard overlap between two strings after normalization."""
        if not a or not b:
            return 0.0
        a_tokens = set(a.split())
        b_tokens = set(b.split())
        if not a_tokens or not b_tokens:
            return 0.0
        inter = len(a_tokens & b_tokens)
        union = len(a_tokens | b_tokens)
        return inter / union if union else 0.0

    def _numbers_signature(self, text: str) -> str:
        import re
        if not text:
            return ""
        return re.sub(r"[^0-9]", "", text)

    def _parse_amount_value(self, text: str) -> Optional[float]:
        """Parse monetary amount in text to float, tolerant to ,/. separators and currency symbols."""
        import re
        if not text:
            return None
        s = text.strip()
        # remove currency symbols and spaces between digits
        s = re.sub(r"[\$€£¥]", "", s)
        s = s.replace("USD", "").replace("EUR", "").replace("CNY", "").replace("RMB", "")
        s = s.strip()
        # keep only digits, separators and minus
        m = re.search(r"[-+]?\d[\d\s\.,]*\d", s)
        if not m:
            return None
        num = m.group(0)
        num = num.replace(" ", "")
        # decide decimal separator
        if "," in num and "." in num:
            # take last separator as decimal
            if num.rfind(".") > num.rfind(","):
                num = num.replace(",", "")
            else:
                num = num.replace(".", "").replace(",", ".")
        elif "," in num and "." not in num:
            # treat comma as decimal
            num = num.replace(",", ".")
        else:
            # only dot or plain digits -> ok
            pass
        try:
            return float(num)
        except Exception:
            return None

    def _parse_date_to_iso(self, text: str) -> Optional[str]:
        """Parse common date forms to YYYY-MM-DD."""
        from datetime import datetime
        import re
        import unicodedata
        s = text.strip()
        # remove accents for non-English months (e.g., März -> Marz)
        s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode('ascii')
        # candidates of formats
        fmts = [
            "%Y-%m-%d", "%Y/%m/%d", "%d.%m.%Y", "%m/%d/%Y",
            "%b %d, %Y", "%B %d, %Y", "%d %B %Y", "%d %b %Y"
        ]
        # allow German month names without accents (Maerz/Marz)
        de_months = {
            'januar':'January','februar':'February','marz':'March','maerz':'March','april':'April','mai':'May','juni':'June','juli':'July','august':'August','september':'September','oktober':'October','november':'November','dezember':'December'
        }
        tokens = s.split()
        s2 = " ".join(de_months.get(t.lower(), t) for t in tokens)
        for fmt in fmts:
            try:
                dt = datetime.strptime(s2, fmt)
                return dt.strftime("%Y-%m-%d")
            except Exception:
                pass
        # try to extract a token from within a longer span
        # e.g., "Due: 01.03.2024" -> find date-like substring
        patterns = [
            r"\b\d{4}[-/]\d{2}[-/]\d{2}\b",
            r"\b\d{2}\.\d{2}\.\d{4}\b",
            r"\b\d{1,2}/\d{1,2}/\d{4}\b",
            r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},\s*\d{4}\b",
            r"\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}\b",
        ]
        for pat in patterns:
            m = re.search(pat, s, flags=re.IGNORECASE)
            if not m:
                continue
            sub = m.group(0)
            for fmt in fmts:
                try:
                    dt = datetime.strptime(sub, fmt)
                    return dt.strftime("%Y-%m-%d")
                except Exception:
                    pass
        return None

    def _find_span_by_normalized_contains(self, layout_data: Dict, snippet: str) -> List[Dict]:
        """Span-level normalized containment match for short tokens like dates and amounts."""
        if not snippet:
            return []
        target = self._normalize_text(snippet)
        results: List[Dict] = []
        seen = set()
        for page in layout_data.get('pdf_info', []):
            page_idx = page.get('page_idx', 0)
            for block in page.get('preproc_blocks', []):
                for line in block.get('lines', []):
                    for span in line.get('spans', []):
                        txt = span.get('content', '')
                        if not txt:
                            continue
                        norm = self._normalize_text(txt)
                        if target and (target == norm or target in norm or norm in target):
                            bbox = span.get('bbox', [])
                            if len(bbox) == 4:
                                key = (page_idx, round(bbox[0],1), round(bbox[1],1), round(bbox[2],1), round(bbox[3],1))
                                if key in seen:
                                    continue
                                seen.add(key)
                                results.append({
                                    'bbox': {'x1': bbox[0], 'y1': bbox[1], 'x2': bbox[2], 'y2': bbox[3]},
                                    'page_idx': page_idx,
                                    'text': txt,
                                    'similarity': 1.0,
                                })
        return results[:3]

    def _find_multi_span_union(self, layout_data: Dict, snippet: str) -> List[Dict]:
        """Find matches where the snippet is split across consecutive spans in a line.
        We concatenate span texts (normalized) in order and check containment.
        If matched, return the union bbox across those spans.
        """
        if not snippet:
            return []
        target = self._normalize_text(snippet)
        out: List[Dict] = []
        for page in layout_data.get('pdf_info', []):
            page_idx = page.get('page_idx', 0)
            for block in page.get('preproc_blocks', []):
                for line in block.get('lines', []):
                    spans = line.get('spans', [])
                    # sliding window over spans
                    for i in range(len(spans)):
                        acc_text = ""
                        x1=y1=1e9
                        x2=y2=-1e9
                        for j in range(i, len(spans)):
                            t = spans[j].get('content', '')
                            if not t:
                                continue
                            acc_text = (acc_text + ' ' + t).strip() if acc_text else t
                            norm_acc = self._normalize_text(acc_text)
                            # Update union bbox
                            bb = spans[j].get('bbox', [])
                            if len(bb)==4:
                                x1 = min(x1, bb[0]); y1 = min(y1, bb[1])
                                x2 = max(x2, bb[2]); y2 = max(y2, bb[3])
                            if target and (target == norm_acc or target in norm_acc or norm_acc in target):
                                if x2> x1 and y2> y1:
                                    out.append({
                                        'bbox': {'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2},
                                        'page_idx': page_idx,
                                        'text': acc_text,
                                        'similarity': 1.0,
                                    })
                                break
                        # optional early-exit if already found sufficient hits per line
                        if len(out) >= 3:
                            break
        return out[:3]

    def _extract_table_cells(self, html: str) -> Tuple[List[List[Dict[str, Any]]], int, int]:
        """Parse a very simple HTML table into rows of cells with text and col/row spans.
        Returns (rows, num_rows, max_cols). Each cell dict: {text, colspan, rowspan}.
        Note: We intentionally implement a lightweight parser to avoid external deps.
        """
        if not html:
            return [], 0, 0
        table_html = html_module.unescape(html)
        # split rows
        rows_raw = re.findall(r"<tr\b[^>]*>(.*?)</tr>", table_html, flags=re.IGNORECASE|re.DOTALL)
        rows: List[List[Dict[str, Any]]] = []
        max_cols = 0
        for row_html in rows_raw:
            cells: List[Dict[str, Any]] = []
            for m in re.finditer(r"<t[dh]\b([^>]*)>(.*?)</t[dh]>", row_html, flags=re.IGNORECASE|re.DOTALL):
                attrs = m.group(1) or ""
                body = m.group(2) or ""
                # strip tags inside
                text = re.sub(r"<[^>]+>", " ", body)
                text = re.sub(r"\s+", " ", text).strip()
                colspan_match = re.search(r"colspan\s*=\s*\"?(\d+)\"?", attrs, flags=re.IGNORECASE)
                rowspan_match = re.search(r"rowspan\s*=\s*\"?(\d+)\"?", attrs, flags=re.IGNORECASE)
                colspan = int(colspan_match.group(1)) if colspan_match else 1
                rowspan = int(rowspan_match.group(1)) if rowspan_match else 1
                cells.append({"text": text, "colspan": colspan, "rowspan": rowspan})
            rows.append(cells)
            total_cols = sum(c["colspan"] for c in cells) if cells else 0
            max_cols = max(max_cols, total_cols)
        return rows, len(rows), max_cols

    def _find_in_tables(
        self,
        layout_data: Dict,
        field_name: str,
        canonical_value: str,
        snippet: str,
    ) -> List[Dict]:
        """Search matches inside table blocks by parsing span.html and mapping to grid cell bbox.
        - Prefer snippet containment match in any cell
        - For total_amount/invoice_id: also use numeric signature/value parsing
        - For due_date: also use date parsing to ISO
        """
        results: List[Dict] = []
        target_norm = self._normalize_text(snippet) if snippet else ""
        for page in layout_data.get("pdf_info", []):
            page_idx = page.get("page_idx", 0)
            for block in page.get("preproc_blocks", []):
                if block.get("type") != "table":
                    continue
                table_bbox = block.get("bbox", [])
                if len(table_bbox) != 4:
                    continue
                x1, y1, x2, y2 = table_bbox
                width = x2 - x1
                height = y2 - y1
                # find html on inner spans
                html_strings: List[str] = []
                for inner in block.get("blocks", []):
                    for line in inner.get("lines", []):
                        for span in line.get("spans", []):
                            if span.get("type") == "table" and span.get("html"):
                                html_strings.append(span.get("html"))
                if not html_strings:
                    continue
                # Many blocks have single span with full table html
                for html_str in html_strings:
                    rows, n_rows, max_cols = self._extract_table_cells(html_str)
                    if n_rows <= 0 or max_cols <= 0 or width <= 0 or height <= 0:
                        continue
                    # Lightweight table preference by header/keywords
                    table_pref = 0.0
                    header_text = " ".join([" ".join(c.get("text","") for c in (rows[0] if rows else []))]).lower()
                    html_lower = html_str.lower()
                    if field_name == "invoice_id":
                        if "invoice no" in header_text or "invoice no" in html_lower:
                            table_pref += 0.2
                    elif field_name in ("due_date", "date"):
                        if "date" in header_text or "date" in html_lower:
                            table_pref += 0.2
                    elif field_name in ("total_amount", "amount"):
                        # prefer totals table
                        if "gross amount" in html_lower or "total amount" in html_lower or "vat" in html_lower:
                            table_pref += 0.2
                    # choose an effective row count: some MinerU table html collapses rows,
                    # but we can estimate a reasonable count for visual mapping
                    if n_rows < 10 and ("service description" in html_lower or "gross amount" in html_lower):
                        effective_rows = 20
                    else:
                        effective_rows = n_rows

                    # iterate cells
                    for r_idx, cells in enumerate(rows):
                        # compute this row's total cols (respecting colspan)
                        row_total_cols = sum(c["colspan"] for c in cells) if cells else max_cols
                        col_cursor = 0
                        for c in cells:
                            cell_text = c.get("text", "")
                            cell_norm = self._normalize_text(cell_text)
                            colspan = max(1, int(c.get("colspan", 1)))
                            rowspan = max(1, int(c.get("rowspan", 1)))
                            hit = False
                            # snippet containment
                            if target_norm and (target_norm == cell_norm or target_norm in cell_norm or cell_norm in target_norm):
                                hit = True
                            # field-specific value checks
                            if not hit and field_name in ("total_amount", "amount", "invoice_id"):
                                sig_target = self._numbers_signature(snippet or canonical_value or "")
                                if sig_target and self._numbers_signature(cell_text) == sig_target:
                                    hit = True
                                if not hit and field_name in ("total_amount", "amount"):
                                    canon_val = self._parse_amount_value(canonical_value)
                                    cell_val = self._parse_amount_value(cell_text)
                                    if canon_val is not None and cell_val is not None and abs(canon_val - cell_val) < 0.005:
                                        hit = True
                            if not hit and field_name in ("due_date", "date"):
                                canon_iso = canonical_value
                                cell_iso = self._parse_date_to_iso(cell_text)
                                if cell_iso and canon_iso and cell_iso == canon_iso:
                                    hit = True
                            if hit:
                                # default placement by grid
                                cell_x1 = x1 + (col_cursor / max(row_total_cols, 1)) * width
                                cell_x2 = x1 + ((col_cursor + colspan) / max(row_total_cols, 1)) * width
                                cell_y1 = y1 + (r_idx / max(effective_rows, 1)) * height
                                cell_y2 = y1 + ((r_idx + rowspan) / max(effective_rows, 1)) * height

                                # special case: final gross total amount cell → enforce right column and bottom band
                                if field_name in ("total_amount", "amount") and (
                                    "gross amount" in html_lower or "gross amount incl" in html_lower
                                ):
                                    # push to rightmost third (amount column)
                                    cell_x1 = x1 + width * (2.0 / 3.0)
                                    cell_x2 = x2
                                    # push to bottom 1/6 band (close to totals)
                                    band_top = y1 + height * (5.0 / 6.0)
                                    cell_y1 = max(cell_y1, band_top)
                                    cell_y2 = y2
                                results.append({
                                    "bbox": {"x1": float(cell_x1), "y1": float(cell_y1), "x2": float(cell_x2), "y2": float(cell_y2)},
                                    "page_idx": page_idx,
                                    "text": cell_text,
                                    # similarity boosted by table preference to help choose right table
                                    "similarity": 1.0 + table_pref,
                                })
                            col_cursor += colspan
        # limit and return
        return results[:3]

    def find_bounding_boxes(self, layout_data: Dict, original_snippet: str) -> List[Dict]:
        """
        Find bounding boxes for the original snippet in layout.json
        - Match at line level to avoid many duplicate span matches
        - Use token overlap for robust long-snippet matching
        - De-duplicate by line bbox
        """
        if not original_snippet:
            return []
        
        matches = []
        seen_positions = set()  # Track seen positions to avoid duplicates
        snippet_norm = self._normalize_text(original_snippet)
        
        try:
            # Navigate through layout.json structure
            for page_info in layout_data.get("pdf_info", []):
                page_idx = page_info.get("page_idx", 0)
                
                for block in page_info.get("preproc_blocks", []):
                    for line in block.get("lines", []):
                        # Concatenate line text for robust matching
                        line_text_parts = [s.get("content", "") for s in line.get("spans", [])]
                        line_text = " ".join(t for t in line_text_parts if t).strip()
                        if not line_text:
                            continue
                        line_norm = self._normalize_text(line_text)

                        # Compute match score using token overlap and containment
                        overlap = self._token_overlap(snippet_norm, line_norm)
                        containment = 1.0 if snippet_norm and snippet_norm in line_norm else 0.0
                        score = max(overlap, containment)
                        if score < 0.5:  # require stronger evidence at line level
                            continue

                        bbox = line.get("bbox", [])
                        if len(bbox) == 4:
                            # Deduplicate by line box (rounded)
                            position_key = (page_idx, round(bbox[0], 1), round(bbox[1], 1), round(bbox[2], 1), round(bbox[3], 1))
                            if position_key in seen_positions:
                                continue
                            seen_positions.add(position_key)
                            matches.append({
                                "bbox": {
                                    "x1": bbox[0],
                                    "y1": bbox[1],
                                    "x2": bbox[2],
                                    "y2": bbox[3]
                                },
                                "page_idx": page_idx,
                                "text": line_text,
                                "similarity": score
                            })
            
            # Sort by similarity and limit results
            matches.sort(key=lambda x: x["similarity"], reverse=True)
            return matches[:5]  # Top lines per field
            
        except Exception as e:
            print(f"Error finding bounding boxes: {e}")
            return []
    
    def _calculate_similarity(self, text1: str, text2: str) -> float:
        """
        Calculate text similarity using character-level comparison
        """
        if not text1 or not text2:
            return 0.0
        
        # Simple character-level similarity
        common_chars = sum(1 for c in text1 if c in text2)
        total_chars = max(len(text1), len(text2))
        
        return common_chars / total_chars if total_chars > 0 else 0.0

    def _generate_date_variants(self, iso_date: str) -> List[str]:
        try:
            from datetime import datetime
            dt = datetime.strptime(iso_date, "%Y-%m-%d")
            y, m, d = dt.year, dt.month, dt.day
        except Exception:
            return []
        month_full = [
            "January","February","March","April","May","June",
            "July","August","September","October","November","December"
        ]
        month_short = [m[:3] for m in month_full]
        variants = [
            f"{y}-{m:02d}-{d:02d}",
            f"{y}/{m:02d}/{d:02d}",
            f"{d:02d}.{m:02d}.{y}",
            f"{m:02d}/{d:02d}/{y}",
            f"{month_full[m-1]} {d}, {y}",
            f"{month_short[m-1]} {d}, {y}",
            f"{d} {month_full[m-1]} {y}",
            f"{d:02d} {month_full[m-1]} {y}",
            f"{d}.{m}.{y}",
        ]
        return list(dict.fromkeys(variants))

    def _generate_amount_variants(self, amount_value: str) -> List[str]:
        try:
            # normalize to two decimals
            val = float(amount_value)
            major = int(val)
            minor = int(round((val - major) * 100))
            s_major = f"{major}"
            s_minor = f"{minor:02d}"
        except Exception:
            return []
        base_dot = f"{s_major}.{s_minor}"
        base_comma = f"{s_major},{s_minor}"
        variants = [
            base_dot, base_comma,
            f"${base_dot}", f"${base_comma}",
            f"USD {base_dot}", f"USD {base_comma}",
            f"EUR {base_dot}", f"EUR {base_comma}",
            f"€{base_comma}", f"€ {base_comma}", f"€{base_dot}", f"€ {base_dot}",
        ]
        return list(dict.fromkeys(variants))

    def find_bounding_boxes_enhanced(
        self,
        layout_data: Dict,
        field_name: str,
        canonical_value: str,
        original_snippet: str,
    ) -> List[Dict]:
        """Enhanced locator with field-specific fallbacks for dates and amounts."""
        # First try snippet-based robust matching
        matches = self.find_bounding_boxes(layout_data, original_snippet)
        if matches:
            return matches

        # Field-specific strategies
        candidates: List[str] = []
        if field_name in ("due_date", "date") and canonical_value:
            candidates = self._generate_date_variants(canonical_value)
        elif field_name in ("total_amount", "amount") and canonical_value:
            candidates = self._generate_amount_variants(canonical_value)

        if not candidates:
            return []

        results: List[Dict] = []
        seen = set()
        for page_info in layout_data.get("pdf_info", []):
            page_idx = page_info.get("page_idx", 0)
            for block in page_info.get("preproc_blocks", []):
                for line in block.get("lines", []):
                    # Prefer span-level containment to avoid extra tokens on the same line
                    span_hit = False
                    for span in line.get("spans", []):
                        span_text = span.get("content", "")
                        span_lower = span_text.lower()
                        if any(cand and cand.lower() in span_lower for cand in candidates):
                            bbox = span.get("bbox", [])
                            if len(bbox) == 4:
                                key = (page_idx, round(bbox[0],1), round(bbox[1],1), round(bbox[2],1), round(bbox[3],1))
                                if key not in seen:
                                    seen.add(key)
                                    results.append({
                                        "bbox": {"x1": bbox[0], "y1": bbox[1], "x2": bbox[2], "y2": bbox[3]},
                                        "page_idx": page_idx,
                                        "text": span_text,
                                        "similarity": 1.0,
                                    })
                                    span_hit = True
                    if span_hit:
                        continue
                    # Fallback to line-level containment
                    line_text = " ".join(s.get("content", "") for s in line.get("spans", []))
                    line_lower = line_text.lower()
                    if any(cand and cand.lower() in line_lower for cand in candidates):
                        bbox = line.get("bbox", [])
                        if len(bbox) == 4:
                            key = (page_idx, round(bbox[0],1), round(bbox[1],1), round(bbox[2],1), round(bbox[3],1))
                            if key not in seen:
                                seen.add(key)
                                results.append({
                                    "bbox": {"x1": bbox[0], "y1": bbox[1], "x2": bbox[2], "y2": bbox[3]},
                                    "page_idx": page_idx,
                                    "text": line_text,
                                    "similarity": 0.9,
                                })
        results.sort(key=lambda x: x["similarity"], reverse=True)
        return results[:3]
    
    async def process_document(self, text_content: str, layout_data: Dict) -> Dict[str, Any]:
        """
        Complete two-phase workflow
        """
        print("🚀 Starting Two-Phase AI Workflow")
        print("=" * 50)
        
        # Phase 1: Canonical Data Extraction
        print("📊 Phase 1: Canonical Data Extraction")
        canonical_data = await self.phase1_canonical_extraction(text_content)
        print(f"✅ Extracted canonical data: {canonical_data.model_dump()}")
        
        # Phase 2: Localization for each field
        print("\n🔍 Phase 2: AI-Powered Localization")
        localization_results = []
        highlight_info = []
        
        fields_to_localize = [
            ("invoice_id", canonical_data.invoice_id),
            ("due_date", canonical_data.due_date),
            ("total_amount", str(canonical_data.total_amount) if canonical_data.total_amount else None),
            ("company", canonical_data.company),
            ("contact", canonical_data.contact),
            ("description", canonical_data.description)
        ]
        
        for field_name, canonical_value in fields_to_localize:
            if canonical_value:
                print(f"🔍 Localizing {field_name}: {canonical_value}")
                
                # Get original snippet
                loc_result = await self.phase2_localization(text_content, field_name, canonical_value)
                localization_results.append(loc_result)
                
                # If the AI snippet contains quotes/newlines/extra spaces, lightly clean it
                snippet_cleaned = loc_result.original_snippet.strip().strip('"\'')

                # First try: locate inside table cells (many key fields live in tables; invoice/date/total only)
                bbox_matches: List[Dict] = []
                if field_name in ("invoice_id", "due_date", "total_amount"):
                    bbox_matches = self._find_in_tables(layout_data, field_name, canonical_value, snippet_cleaned)
                
                # Then try: normalized containment at span level (high confidence)
                if not bbox_matches:
                    bbox_matches = self._find_span_by_normalized_contains(layout_data, snippet_cleaned)
                if not bbox_matches:
                    # Multi-span union (handles cases like '1.' 'Marz' '2024')
                    bbox_matches = self._find_multi_span_union(layout_data, snippet_cleaned)
                if not bbox_matches:
                    # Line-level fallback
                    bbox_matches = self.find_bounding_boxes(layout_data, snippet_cleaned)

                # Degrade: numeric signature matching (handles 1,234.56 vs 1234,56/space)
                if not bbox_matches and field_name in ("total_amount", "amount", "invoice_id"):
                    sig = self._numbers_signature(snippet_cleaned)
                    if sig:
                        candidates = []
                        for page in layout_data.get("pdf_info", []):
                            page_idx = page.get("page_idx", 0)
                            for block in page.get("preproc_blocks", []):
                                for line in block.get("lines", []):
                                    # try span-level first
                                    span_found = False
                                    for span in line.get("spans", []):
                                        span_text = span.get("content", "")
                                        if self._numbers_signature(span_text) == sig:
                                            bbox = span.get("bbox", []) or line.get("bbox", [])
                                            if len(bbox) == 4:
                                                candidates.append({
                                                    "bbox": {"x1": bbox[0], "y1": bbox[1], "x2": bbox[2], "y2": bbox[3]},
                                                    "page_idx": page_idx,
                                                    "text": span_text,
                                                    "similarity": 0.98,
                                                })
                                                span_found = True
                                                break
                                    if span_found:
                                        continue
                                    # fallback to line-level signature
                                    line_text = " ".join(s.get("content", "") for s in line.get("spans", []))
                                    if self._numbers_signature(line_text) == sig:
                                        bbox = line.get("bbox", [])
                                        if len(bbox) == 4:
                                            candidates.append({
                                                "bbox": {"x1": bbox[0], "y1": bbox[1], "x2": bbox[2], "y2": bbox[3]},
                                                "page_idx": page_idx,
                                                "text": line_text,
                                                "similarity": 0.9,
                                            })
                        bbox_matches = candidates[:3]

                # Try: field value consistency (parse amounts/dates to increase confidence)
                if not bbox_matches and field_name in ("total_amount", "amount"):
                    # Iterate all spans/lines, parse numeric value and compare with canonical
                    canon_val = self._parse_amount_value(canonical_value)
                    if canon_val is not None:
                        candidates = []
                        for page in layout_data.get("pdf_info", []):
                            page_idx = page.get("page_idx", 0)
                            for block in page.get("preproc_blocks", []):
                                for line in block.get("lines", []):
                                    for span in line.get("spans", []):
                                        val = self._parse_amount_value(span.get("content", ""))
                                        if val is not None and abs(val - canon_val) < 0.005:
                                            bbox = span.get("bbox", [])
                                            if len(bbox) == 4:
                                                candidates.append({
                                                    "bbox": {"x1": bbox[0], "y1": bbox[1], "x2": bbox[2], "y2": bbox[3]},
                                                    "page_idx": page_idx,
                                                    "text": span.get("content", ""),
                                                    "similarity": 0.99,
                                                })
                        bbox_matches = candidates[:3]

                if not bbox_matches and field_name in ("due_date", "date"):
                    canon_iso = canonical_value
                    candidates = []
                    for page in layout_data.get("pdf_info", []):
                        page_idx = page.get("page_idx", 0)
                        for block in page.get("preproc_blocks", []):
                            for line in block.get("lines", []):
                                for span in line.get("spans", []):
                                    iso = self._parse_date_to_iso(span.get("content", ""))
                                    if iso and iso == canon_iso:
                                        bbox = span.get("bbox", [])
                                        if len(bbox) == 4:
                                            candidates.append({
                                                "bbox": {"x1": bbox[0], "y1": bbox[1], "x2": bbox[2], "y2": bbox[3]},
                                                "page_idx": page_idx,
                                                "text": span.get("content", ""),
                                                "similarity": 0.99,
                                            })
                    bbox_matches = candidates[:3]

                # Final fallback: field-aware enhanced search for dates/amounts
                if not bbox_matches:
                    bbox_matches = self.find_bounding_boxes_enhanced(
                        layout_data,
                        field_name,
                        canonical_value,
                        snippet_cleaned,
                    )
                
                # Limit to at most 1 match per field (avoid duplicates)
                if len(bbox_matches) > 1:
                    # For total_amount prefer right-most column and larger y2 (bottom totals)
                    if field_name in ("total_amount", "amount"):
                        bbox_matches.sort(key=lambda m: (m.get("similarity", 0), m.get("bbox", {}).get("x2", 0), m.get("bbox", {}).get("y2", 0)), reverse=True)
                    else:
                        bbox_matches.sort(key=lambda m: (m.get("similarity", 0), m.get("bbox", {}).get("y2", 0)), reverse=True)
                    bbox_matches = [bbox_matches[0]]

                # Create highlight info
                for match in bbox_matches:
                    highlight_info.append(HighlightInfo(
                        field_name=field_name,
                        canonical_value=canonical_value,
                        original_snippet=loc_result.original_snippet,
                        bbox=match["bbox"],
                        page_idx=match["page_idx"],
                        confidence=loc_result.confidence
                    ))

        # Deduplicate (same field and same coordinates)
        unique = {}
        deduped: List[HighlightInfo] = []
        for h in highlight_info:
            key = (h.field_name, h.page_idx, round(h.bbox.x1,1), round(h.bbox.y1,1), round(h.bbox.x2,1), round(h.bbox.y2,1))
            if key in unique:
                continue
            unique[key] = True
            deduped.append(h)
        highlight_info = deduped
        
        print(f"✅ Localization complete. Found {len(highlight_info)} highlight locations")
        
        return {
            "canonical_data": canonical_data.model_dump(),
            "localization_results": [r.model_dump() for r in localization_results],
            "highlight_info": [h.model_dump() for h in highlight_info],
            "summary": {
                "fields_extracted": len([f for f in fields_to_localize if f[1]]),
                "highlight_locations": len(highlight_info),
                "average_confidence": sum(h.confidence for h in highlight_info) / len(highlight_info) if highlight_info else 0
            }
        }


# Convenience function
async def run_ai_workflow(text_content: str, layout_data: Dict, model: str = "openai/gpt-4o-mini") -> Dict[str, Any]:
    """
    Run the complete two-phase AI workflow
    """
    workflow = AIExtractionWorkflow(model)
    return await workflow.process_document(text_content, layout_data) 

    
    