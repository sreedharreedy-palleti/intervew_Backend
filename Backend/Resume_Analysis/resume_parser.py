import io
from pathlib import Path
from typing import Dict, Any
from pypdf import PdfReader
from docx import Document
import pdfplumber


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


def _score_side_margins(left_in: float, right_in: float) -> float:
    """
    Scores left & right side margins (0 to 15 points).
    Standard ATS-friendly resume side margins are 0.40" to 1.10" and balanced.
    """
    def _single_side_score(m_in: float) -> float:
        if 0.40 <= m_in <= 1.10:
            return 6.0
        if 0.25 <= m_in < 0.40 or 1.10 < m_in <= 1.40:
            return 4.0
        if 0.10 <= m_in < 0.25 or 1.40 < m_in <= 1.75:
            return 2.0
        return 0.5

    left_pts = _single_side_score(left_in)
    right_pts = _single_side_score(right_in)
    diff = abs(left_in - right_in)
    if diff <= 0.15:
        symmetry_pts = 3.0
    elif diff <= 0.35:
        symmetry_pts = 2.0
    else:
        symmetry_pts = 0.5
    return round(min(15.0, left_pts + right_pts + symmetry_pts), 1)


def extract_resume_layout_metrics(file_bytes: bytes, file_name: str) -> Dict[str, Any]:
    """
    Calculates side margins (left/right/top/bottom in inches), page count,
    and a 0-15 layout/margin score from PDF or DOCX bytes.
    """
    suffix = Path(file_name).suffix.lower()
    metrics: Dict[str, Any] = {
        "left_margin_in": None,
        "right_margin_in": None,
        "top_margin_in": None,
        "bottom_margin_in": None,
        "margin_symmetry_diff_in": None,
        "margin_score": 8.0,
        "page_count": 1,
        "margin_status": "Standard layout",
    }

    try:
        if suffix == ".pdf":
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                metrics["page_count"] = len(pdf.pages) or 1
                lefts, rights, tops, bottoms = [], [], [], []
                for page in pdf.pages[:3]:
                    words = page.extract_words() or []
                    if not words or not page.width or not page.height:
                        continue
                    x0 = min(float(w["x0"]) for w in words)
                    x1 = max(float(w["x1"]) for w in words)
                    top = min(float(w["top"]) for w in words)
                    bottom = max(float(w["bottom"]) for w in words)
                    lefts.append(max(0.0, x0 / 72.0))
                    rights.append(max(0.0, (float(page.width) - x1) / 72.0))
                    tops.append(max(0.0, top / 72.0))
                    bottoms.append(max(0.0, (float(page.height) - bottom) / 72.0))

                if lefts and rights:
                    l_in = round(sum(lefts) / len(lefts), 2)
                    r_in = round(sum(rights) / len(rights), 2)
                    t_in = round(sum(tops) / len(tops), 2)
                    b_in = round(sum(bottoms) / len(bottoms), 2)
                    diff = round(abs(l_in - r_in), 2)
                    m_score = _score_side_margins(l_in, r_in)
                    metrics.update({
                        "left_margin_in": l_in,
                        "right_margin_in": r_in,
                        "top_margin_in": t_in,
                        "bottom_margin_in": b_in,
                        "margin_symmetry_diff_in": diff,
                        "margin_score": m_score,
                        "margin_status": (
                            "Well-balanced ATS side margins"
                            if m_score >= 12.0
                            else ("Acceptable side margins" if m_score >= 8.0 else "Unbalanced or cramped side margins")
                        ),
                    })
                else:
                    # Scanned/image PDF with no selectable text boxes
                    metrics["margin_score"] = 3.0
                    metrics["margin_status"] = "No selectable text layout detected (possible scanned image)"

        elif suffix in [".docx", ".doc"]:
            document = Document(io.BytesIO(file_bytes))
            if document.sections:
                sec = document.sections[0]
                l_in = round(sec.left_margin.inches, 2) if sec.left_margin else 1.0
                r_in = round(sec.right_margin.inches, 2) if sec.right_margin else 1.0
                t_in = round(sec.top_margin.inches, 2) if sec.top_margin else 1.0
                b_in = round(sec.bottom_margin.inches, 2) if sec.bottom_margin else 1.0
                diff = round(abs(l_in - r_in), 2)
                m_score = _score_side_margins(l_in, r_in)
                metrics.update({
                    "left_margin_in": l_in,
                    "right_margin_in": r_in,
                    "top_margin_in": t_in,
                    "bottom_margin_in": b_in,
                    "margin_symmetry_diff_in": diff,
                    "margin_score": m_score,
                    "margin_status": (
                        "Well-balanced ATS side margins"
                        if m_score >= 12.0
                        else ("Acceptable side margins" if m_score >= 8.0 else "Unbalanced or cramped side margins")
                    ),
                })
    except Exception as exc:
        print(f"[RESUME LAYOUT PARSER NOTICE] Could not measure margins for {file_name}: {exc}")

    return metrics
