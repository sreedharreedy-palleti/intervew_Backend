import io
import re
from pathlib import Path
from typing import Dict, Any, List
from pypdf import PdfReader
from docx import Document
try:
    import pdfplumber
except ImportError:
    pdfplumber = None

ATS_RECOMMENDED_FONTS = {
    "arial", "calibri", "times new roman", "times", "helvetica",
    "georgia", "garamond", "cambria", "verdana", "tahoma", "segoe ui",
    "lato", "roboto", "inter", "open sans",
}


def extract_resume_text(file_bytes: bytes, file_name: str) -> str:
    """Reads PDF or DOCX file content from memory and extracts readable text."""
    suffix = Path(file_name).suffix.lower()
    text_content = []

    try:
        if suffix == ".pdf":
            reader = PdfReader(io.BytesIO(file_bytes))
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text_content.append(page_text.strip())

        elif suffix in [".docx", ".doc"]:
            document = Document(io.BytesIO(file_bytes))
            for paragraph in document.paragraphs:
                if paragraph.text and paragraph.text.strip():
                    text_content.append(paragraph.text.strip())
            for table in document.tables:
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                    if cells:
                        text_content.append(" | ".join(cells))

    except Exception as exc:
        print(f"[RESUME PARSER ERROR] Could not extract text from {file_name}: {exc}")

    return "\n".join(text_content).strip()


def _score_side_margins_10(left_in: float, right_in: float, top_in: float, bottom_in: float) -> float:
    """Scores page margins on a 0-2.5 scale (recommended 0.5-1.0 inch)."""
    def _margin_pts(m: float) -> float:
        if 0.45 <= m <= 1.05:
            return 0.625
        if 0.25 <= m < 0.45 or 1.05 < m <= 1.35:
            return 0.4
        return 0.15

    pts = _margin_pts(left_in) + _margin_pts(right_in) + _margin_pts(top_in) + _margin_pts(bottom_in)
    if abs(left_in - right_in) <= 0.15:
        pts += 0.25
    return round(min(2.5, pts), 2)


def _is_dark_rgb(color_val: Any) -> bool:
    """Checks if a PDF non_stroking_color or RGB tuple represents readable dark text."""
    if color_val is None:
        return True
    if isinstance(color_val, (int, float)):
        return float(color_val) <= 0.45
    if isinstance(color_val, (list, tuple)):
        if len(color_val) == 1:
            return float(color_val[0]) <= 0.45
        if len(color_val) >= 3:
            r, g, b = float(color_val[0]), float(color_val[1]), float(color_val[2])
            if max(r, g, b) > 1.0:
                r, g, b = r / 255.0, g / 255.0, b / 255.0
            luminance = 0.299 * r + 0.587 * g + 0.114 * b
            return luminance <= 0.45
    return True


def extract_resume_layout_metrics(file_bytes: bytes, file_name: str) -> Dict[str, Any]:
    """
    Performs comprehensive ATS Resume Formatting Analysis (Step 3) on PDF or DOCX:
      - File format, page count, page size (A4 / Letter)
      - Page margins (0.5-1.0 inch) & left/right symmetry
      - Font style (Arial, Calibri, Times New Roman, etc.)
      - Body font size (10-12 pt) & heading size (13-16 pt)
      - Font colour contrast (black/dark text)
      - Line spacing (1.0-1.15) & paragraph spacing (4-8 pt)
      - Text alignment (left alignment), bullet points, single vs multi-column
      - Tables count & headers/footers essential info placement
    Produces a 0-10 `formatting_score` matching the 100-point ATS scoring model.
    """
    suffix = Path(file_name).suffix.lower()
    metrics: Dict[str, Any] = {
        "file_format": suffix.replace(".", "").upper() or "UNKNOWN",
        "page_count": 1,
        "page_size": "Unknown",
        "is_a4_or_letter": True,
        "left_margin_in": None,
        "right_margin_in": None,
        "top_margin_in": None,
        "bottom_margin_in": None,
        "margin_symmetry_diff_in": None,
        "font_styles": [],
        "uses_ats_friendly_font": True,
        "body_font_size_pt": None,
        "heading_font_size_pt": None,
        "font_color_readable": True,
        "line_spacing": None,
        "paragraph_spacing_pt": None,
        "left_aligned_consistent": True,
        "bullet_points_count": 0,
        "columns_detected": 1,
        "tables_count": 0,
        "header_footer_has_essential_info": False,
        "formatting_score": 6.0,
        "margin_score": 8.0,
        "margin_status": "Standard layout",
        "formatting_checks": [],
    }

    checks: List[str] = []

    try:
        if suffix == ".pdf":
            if pdfplumber is None:
                reader = PdfReader(io.BytesIO(file_bytes))
                metrics["page_count"] = len(reader.pages) or 1
                if reader.pages:
                    mb = reader.pages[0].mediabox
                    pw, ph = float(mb.width), float(mb.height)
                    is_a4 = abs(pw - 595) <= 20 and abs(ph - 842) <= 20
                    is_letter = abs(pw - 612) <= 20 and abs(ph - 792) <= 20
                    metrics["page_size"] = "A4" if is_a4 else ("Letter" if is_letter else f"{int(pw)}x{int(ph)}pt")
                    metrics["is_a4_or_letter"] = bool(is_a4 or is_letter)
                metrics["formatting_score"] = 7.0
                metrics["formatting_checks"] = ["ATS-compatible format (PDF)"]
                return metrics
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                metrics["page_count"] = len(pdf.pages) or 1
                lefts, rights, tops, bottoms = [], [], [], []
                font_names = set()
                font_sizes: List[float] = []
                dark_chars = 0
                total_chars = 0
                bullet_count = 0
                tables_count = 0
                left_aligned_lines = 0
                total_lines = 0
                two_col_hits = 0

                for page in pdf.pages[:3]:
                    pw = float(page.width or 595)
                    ph = float(page.height or 842)
                    # A4: 595x842 pt, Letter: 612x792 pt
                    is_a4 = abs(pw - 595) <= 20 and abs(ph - 842) <= 20
                    is_letter = abs(pw - 612) <= 20 and abs(ph - 792) <= 20
                    metrics["page_size"] = "A4" if is_a4 else ("Letter" if is_letter else f"{int(pw)}x{int(ph)}pt")
                    metrics["is_a4_or_letter"] = bool(is_a4 or is_letter)

                    words = page.extract_words() or []
                    if words:
                        x0 = min(float(w["x0"]) for w in words)
                        x1 = max(float(w["x1"]) for w in words)
                        top = min(float(w["top"]) for w in words)
                        bottom = max(float(w["bottom"]) for w in words)
                        lefts.append(max(0.0, x0 / 72.0))
                        rights.append(max(0.0, (pw - x1) / 72.0))
                        tops.append(max(0.0, top / 72.0))
                        bottoms.append(max(0.0, (ph - bottom) / 72.0))

                        # Estimate single vs multi-column by checking mid-page gap
                        mid_x = pw / 2.0
                        left_words = sum(1 for w in words if float(w["x1"]) < mid_x - 10)
                        right_words = sum(1 for w in words if float(w["x0"]) > mid_x + 10)
                        spanning_words = sum(1 for w in words if float(w["x0"]) < mid_x - 15 and float(w["x1"]) > mid_x + 15)
                        if left_words > 15 and right_words > 15 and spanning_words < 4:
                            two_col_hits += 1

                        # Bullet & alignment checks by line top coordinate
                        lines_by_y: Dict[int, List[Dict[str, Any]]] = {}
                        for w in words:
                            yk = int(round(float(w["top"]) / 3.0))
                            lines_by_y.setdefault(yk, []).append(w)
                        sorted_ys = sorted(lines_by_y.keys())
                        for yk in sorted_ys:
                            line_words = sorted(lines_by_y[yk], key=lambda item: float(item["x0"]))
                            first_txt = line_words[0].get("text", "")
                            if first_txt.startswith(("•", "-", "*", "▪", "◦", "–")):
                                bullet_count += 1
                            total_lines += 1
                            if float(line_words[0]["x0"]) <= x0 + 60:
                                left_aligned_lines += 1

                    # Char-level font, size, color checks
                    for ch in (page.chars or [])[:1500]:
                        total_chars += 1
                        fname = (ch.get("fontname") or "").split("+")[-1].strip()
                        if fname:
                            font_names.add(fname)
                        sz = ch.get("size")
                        if sz:
                            font_sizes.append(round(float(sz), 1))
                        if _is_dark_rgb(ch.get("non_stroking_color")):
                            dark_chars += 1

                    try:
                        tables_count += len(page.find_tables() or [])
                    except Exception:
                        pass

                metrics["tables_count"] = tables_count
                metrics["bullet_points_count"] = bullet_count
                metrics["columns_detected"] = 2 if two_col_hits > 0 else 1
                metrics["font_styles"] = sorted(font_names)[:6]
                if font_names:
                    metrics["uses_ats_friendly_font"] = any(
                        any(ats_f in fn.lower() for ats_f in ATS_RECOMMENDED_FONTS)
                        for fn in font_names
                    )
                if font_sizes:
                    sorted_sz = sorted(font_sizes)
                    metrics["body_font_size_pt"] = sorted_sz[len(sorted_sz) // 2]
                    metrics["heading_font_size_pt"] = max(sorted_sz)
                if total_chars > 0:
                    metrics["font_color_readable"] = (dark_chars / total_chars) >= 0.75
                if total_lines > 0:
                    metrics["left_aligned_consistent"] = (left_aligned_lines / total_lines) >= 0.65

                if lefts and rights:
                    l_in = round(sum(lefts) / len(lefts), 2)
                    r_in = round(sum(rights) / len(rights), 2)
                    t_in = round(sum(tops) / len(tops), 2)
                    b_in = round(sum(bottoms) / len(bottoms), 2)
                    diff = round(abs(l_in - r_in), 2)
                    metrics.update({
                        "left_margin_in": l_in,
                        "right_margin_in": r_in,
                        "top_margin_in": t_in,
                        "bottom_margin_in": b_in,
                        "margin_symmetry_diff_in": diff,
                    })
                else:
                    metrics["formatting_score"] = 2.5
                    metrics["margin_score"] = 3.0
                    metrics["margin_status"] = "No selectable text layout detected (possible scanned image)"
                    checks.append("Warning: No selectable text detected (scanned image PDF hurts ATS parsing).")
                    metrics["formatting_checks"] = checks
                    return metrics

        elif suffix in [".docx", ".doc"]:
            document = Document(io.BytesIO(file_bytes))
            metrics["tables_count"] = len(document.tables)

            if document.sections:
                sec = document.sections[0]
                l_in = round(sec.left_margin.inches, 2) if sec.left_margin else 1.0
                r_in = round(sec.right_margin.inches, 2) if sec.right_margin else 1.0
                t_in = round(sec.top_margin.inches, 2) if sec.top_margin else 1.0
                b_in = round(sec.bottom_margin.inches, 2) if sec.bottom_margin else 1.0
                pw_in = round(sec.page_width.inches, 2) if sec.page_width else 8.27
                ph_in = round(sec.page_height.inches, 2) if sec.page_height else 11.69
                is_a4 = abs(pw_in - 8.27) <= 0.3 and abs(ph_in - 11.69) <= 0.3
                is_letter = abs(pw_in - 8.5) <= 0.3 and abs(ph_in - 11.0) <= 0.3
                metrics.update({
                    "left_margin_in": l_in,
                    "right_margin_in": r_in,
                    "top_margin_in": t_in,
                    "bottom_margin_in": b_in,
                    "margin_symmetry_diff_in": round(abs(l_in - r_in), 2),
                    "page_size": "A4" if is_a4 else ("Letter" if is_letter else f"{pw_in}x{ph_in}in"),
                    "is_a4_or_letter": bool(is_a4 or is_letter),
                })
                # Check if contact info is trapped in header/footer
                hf_text = " ".join(
                    p.text for p in (list(sec.header.paragraphs) + list(sec.footer.paragraphs)) if p.text
                )
                if re.search(r"@|\+?\d{7,}", hf_text):
                    metrics["header_footer_has_essential_info"] = True

            font_names = set()
            font_sizes: List[float] = []
            spacings: List[float] = []
            para_spacings: List[float] = []
            bullet_count = 0
            for p in document.paragraphs:
                style_name = (p.style.name or "").lower() if p.style else ""
                txt = (p.text or "").strip()
                if "bullet" in style_name or "list" in style_name or txt.startswith(("•", "-", "*")):
                    bullet_count += 1
                pf = p.paragraph_format
                if pf.line_spacing and isinstance(pf.line_spacing, (int, float)) and 0.8 <= pf.line_spacing <= 2.5:
                    spacings.append(float(pf.line_spacing))
                if pf.space_after and hasattr(pf.space_after, "pt"):
                    para_spacings.append(float(pf.space_after.pt))
                for run in p.runs:
                    if run.font.name:
                        font_names.add(run.font.name)
                    if run.font.size and hasattr(run.font.size, "pt"):
                        font_sizes.append(round(float(run.font.size.pt), 1))

            metrics["bullet_points_count"] = bullet_count
            metrics["font_styles"] = sorted(font_names)[:6]
            if font_names:
                metrics["uses_ats_friendly_font"] = any(
                    any(ats_f in fn.lower() for ats_f in ATS_RECOMMENDED_FONTS)
                    for fn in font_names
                )
            if font_sizes:
                sorted_sz = sorted(font_sizes)
                metrics["body_font_size_pt"] = sorted_sz[len(sorted_sz) // 2]
                metrics["heading_font_size_pt"] = max(sorted_sz)
            if spacings:
                metrics["line_spacing"] = round(sum(spacings) / len(spacings), 2)
            if para_spacings:
                metrics["paragraph_spacing_pt"] = round(sum(para_spacings) / len(para_spacings), 1)

        # Compute 0-10 Formatting Score across all formatting checks
        fmt_score = 0.0

        # 1. File format (1.0 pt)
        if metrics["file_format"] in ("PDF", "DOCX"):
            fmt_score += 1.0
            checks.append(f"ATS-compatible format ({metrics['file_format']})")

        # 2. Page margins 0.5-1.0 inch (2.5 pts)
        if metrics["left_margin_in"] is not None:
            m_pts = _score_side_margins_10(
                metrics["left_margin_in"],
                metrics["right_margin_in"],
                metrics["top_margin_in"] or 0.75,
                metrics["bottom_margin_in"] or 0.75,
            )
            fmt_score += m_pts
            metrics["margin_score"] = round((m_pts / 2.5) * 15.0, 1)
            metrics["margin_status"] = (
                "Well-balanced ATS side margins"
                if m_pts >= 2.0
                else ("Acceptable side margins" if m_pts >= 1.3 else "Cramped or uneven side margins")
            )
            checks.append(f"Margins L:{metrics['left_margin_in']}\" R:{metrics['right_margin_in']}\" ({metrics['margin_status']})")
        else:
            fmt_score += 1.25

        # 3. Font readability: style + body size (10-12pt) + heading size (13-16pt) + dark color (2.5 pts)
        font_pts = 0.0
        if metrics["uses_ats_friendly_font"]:
            font_pts += 0.75
        body_sz = metrics["body_font_size_pt"]
        if body_sz is None or (9.5 <= body_sz <= 12.5):
            font_pts += 0.75
        elif 8.5 <= body_sz <= 14.0:
            font_pts += 0.4
        head_sz = metrics["heading_font_size_pt"]
        if head_sz is None or (12.0 <= head_sz <= 18.0):
            font_pts += 0.5
        if metrics["font_color_readable"]:
            font_pts += 0.5
        fmt_score += font_pts

        # 4. Bullets & left alignment (1.5 pts)
        if metrics["bullet_points_count"] >= 3:
            fmt_score += 1.0
            checks.append(f"Good use of bullet points ({metrics['bullet_points_count']} items)")
        elif metrics["bullet_points_count"] >= 1:
            fmt_score += 0.5
        if metrics["left_aligned_consistent"]:
            fmt_score += 0.5

        # 5. Parsing compatibility: single column, avoid complex tables, body contact info, A4/Letter (2.5 pts)
        compat_pts = 0.0
        if metrics["columns_detected"] == 1:
            compat_pts += 1.0
        else:
            compat_pts += 0.35
            checks.append("Multi-column layout detected (single column is preferred for ATS parsing)")
        if metrics["tables_count"] == 0:
            compat_pts += 0.75
        elif metrics["tables_count"] <= 2:
            compat_pts += 0.4
        if not metrics["header_footer_has_essential_info"]:
            compat_pts += 0.5
        else:
            checks.append("Contact info found in header/footer (keep essential details in main body)")
        if metrics["is_a4_or_letter"]:
            compat_pts += 0.25
        fmt_score += compat_pts

        metrics["formatting_score"] = round(min(10.0, fmt_score), 1)
        metrics["formatting_checks"] = checks

    except Exception as exc:
        print(f"[RESUME LAYOUT PARSER NOTICE] Could not measure formatting for {file_name}: {exc}")

    return metrics
