import os
import re
import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
import httpx
from dotenv import load_dotenv

# Ensure .env is resolved regardless of working directory
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

logger = logging.getLogger("resume.ats")

GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip().strip('"').strip("'")

_STOP_WORDS = {
    "and", "the", "for", "with", "from", "that", "this", "into", "using", "based",
    "course", "track", "program", "training", "learning", "comprehensive", "modern",
    "fundamentals", "basics", "advanced", "intermediate", "beginner", "overview",
    "covers", "covering", "build", "building", "real", "world", "applications",
    "development", "systems", "architecture", "hands", "project", "projects",
    "skills", "students", "candidate", "complete", "guide", "introduction",
}


def _extract_json_from_text(raw_text: str) -> dict:
    if not raw_text:
        return {}
    cleaned = raw_text.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except Exception:
            pass
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        try:
            return json.loads(cleaned[first_brace:last_brace + 1])
        except Exception:
            pass
    try:
        return json.loads(cleaned)
    except Exception:
        return {}


def _extract_topic_keywords(text: str) -> List[str]:
    if not text:
        return []
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9+#.\-]{1,}", text.lower())
    seen = set()
    keywords: List[str] = []
    for tok in tokens:
        clean = tok.strip(".,-")
        if len(clean) < 2 or clean in _STOP_WORDS:
            continue
        if clean not in seen:
            seen.add(clean)
            keywords.append(clean)
    return keywords


def _keyword_in_text(keyword: str, normalized_resume: str) -> bool:
    escaped = re.escape(keyword)
    return bool(re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", normalized_resume))


def _compute_objective_ats_score(
    resume_text: str,
    course_title: str,
    course_description: str,
    prerequisites: Optional[List[str]] = None,
    syllabus: Optional[List[str]] = None,
    layout_metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Computes an objective 0-100 ATS score from:
      1) Course Main Topic & Keyword Alignment (0-55 pts)
      2) Resume Structure, Sections & Technical Depth (0-30 pts)
      3) Side Margins & Formatting Balance (0-15 pts)
    """
    raw_resume = (resume_text or "").strip()
    norm_resume = raw_resume.lower()
    words = re.findall(r"\b\w+\b", norm_resume)
    word_count = len(words)

    # Guard against empty / non-extractable resumes
    if word_count < 15 or "no extractable text was found" in norm_resume:
        margin_pts = float((layout_metrics or {}).get("margin_score", 3.0))
        low_score = max(5, min(20, int(round(margin_pts))))
        return {
            "objective_score": low_score,
            "topic_score": 0.0,
            "structure_score": 0.0,
            "margin_score": margin_pts,
            "matched_topics": [],
            "missing_topics": _extract_topic_keywords(course_title)[:6],
            "word_count": word_count,
        }

    # 1. Course Main Topic Alignment (0-55 pts)
    # Main topics from course_title carry 2x weight compared to description/syllabus/prerequisites
    title_topics = _extract_topic_keywords(course_title)
    extra_text = " ".join([
        course_description or "",
        " ".join(prerequisites or []),
        " ".join(syllabus or []),
    ])
    detail_topics = [kw for kw in _extract_topic_keywords(extra_text) if kw not in title_topics]

    matched_title = [kw for kw in title_topics if _keyword_in_text(kw, norm_resume)]
    matched_detail = [kw for kw in detail_topics if _keyword_in_text(kw, norm_resume)]
    missing_title = [kw for kw in title_topics if kw not in matched_title]
    missing_detail = [kw for kw in detail_topics if kw not in matched_detail]

    total_weight = (len(title_topics) * 2.0) + (len(detail_topics) * 1.0)
    matched_weight = (len(matched_title) * 2.0) + (len(matched_detail) * 1.0)

    if total_weight > 0:
        topic_ratio = min(1.0, matched_weight / total_weight)
        # Boost slightly if majority of main title topics are present
        title_ratio = (len(matched_title) / len(title_topics)) if title_topics else topic_ratio
        topic_score = round((0.65 * title_ratio + 0.35 * topic_ratio) * 55.0, 1)
    else:
        topic_score = 25.0

    # 2. Resume Structure & Technical Depth (0-30 pts)
    section_groups = [
        ("skills", ("skills", "technologies", "tech stack", "tools", "programming")),
        ("experience", ("experience", "internship", "employment", "work history")),
        ("projects", ("projects", "github", "portfolio", "built", "developed")),
        ("education", ("education", "university", "college", "b.tech", "bachelor", "degree", "cgpa")),
        ("certifications", ("certification", "certified", "award", "achievement", "hackathon")),
    ]
    sections_found = sum(
        1 for _, markers in section_groups if any(m in norm_resume for m in markers)
    )
    section_pts = (sections_found / len(section_groups)) * 15.0

    # Length & quantifiable impact (numbers/percentages)
    if word_count >= 250:
        length_pts = 10.0
    elif word_count >= 120:
        length_pts = 7.0
    elif word_count >= 50:
        length_pts = 4.0
    else:
        length_pts = 1.5

    quant_hits = len(re.findall(r"\b\d+(?:\.\d+)?%|\b\d+\+\b", raw_resume))
    quant_pts = min(5.0, quant_hits * 1.25)
    structure_score = round(min(30.0, section_pts + length_pts + quant_pts), 1)

    # 3. Side Margins & Layout Balance (0-15 pts)
    margin_score = float((layout_metrics or {}).get("margin_score", 8.0))
    margin_score = round(max(0.0, min(15.0, margin_score)), 1)

    total_score = int(round(max(0.0, min(100.0, topic_score + structure_score + margin_score))))
    return {
        "objective_score": total_score,
        "topic_score": topic_score,
        "structure_score": structure_score,
        "margin_score": margin_score,
        "matched_topics": (matched_title + matched_detail)[:12],
        "missing_topics": (missing_title + missing_detail)[:8],
        "word_count": word_count,
    }


async def run_ats_evaluation(
    resume_text: str,
    course_title: str,
    course_description: str,
    prerequisites: Optional[List[str]] = None,
    syllabus: Optional[List[str]] = None,
    layout_metrics: Optional[Dict[str, Any]] = None,
) -> dict:
    """
    Evaluates applicant resume against target course main topics, resume structure,
    and side-margin formatting using deterministic analysis + Google Gemini API.
    """
    obj = _compute_objective_ats_score(
        resume_text=resume_text,
        course_title=course_title,
        course_description=course_description,
        prerequisites=prerequisites,
        syllabus=syllabus,
        layout_metrics=layout_metrics,
    )

    margin_summary = "Not measured"
    if layout_metrics and layout_metrics.get("left_margin_in") is not None:
        margin_summary = (
            f"Left: {layout_metrics['left_margin_in']}\", Right: {layout_metrics['right_margin_in']}\" "
            f"({layout_metrics.get('margin_status', '')}, score {obj['margin_score']}/15)"
        )

    system_instruction = (
        "You are an expert ATS assessment AI. Evaluate the technical alignment between "
        "the candidate's resume, the course main topics, and the measured side-margin layout. "
        "Be strict and differentiate weak vs strong resumes accurately on a 0-100 scale. "
        "Output must be strictly valid JSON."
    )

    evaluation_prompt = f"""
Course Title (Main Topics): {course_title}
Course Overview: {course_description}
Prerequisites: {', '.join(prerequisites or [])}
Syllabus Topics: {', '.join(syllabus or [])}

Pre-computed Objective Signals:
- Course Topics Matched in Resume: {', '.join(obj['matched_topics']) or 'None'}
- Missing Course Topics: {', '.join(obj['missing_topics']) or 'None'}
- Side Margins & Layout: {margin_summary}
- Objective Baseline Score: {obj['objective_score']}/100 (Topic: {obj['topic_score']}/55, Structure: {obj['structure_score']}/30, Margins: {obj['margin_score']}/15)

Candidate Resume:
{resume_text[:4500]}

Score this resume objectively from 0 to 100 based on:
1. Coverage of the course's main topics and technical prerequisites.
2. Relevant projects, hands-on experience, and technical depth.
3. ATS formatting & side-margin balance.

Return this exact JSON structure:
{{
  "ats_score": 0,
  "strengths": ["Item 1", "Item 2"],
  "missing_skills": ["Item 1", "Item 2"],
  "recommendation": "Brief evaluation verdict"
}}
"""

    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or GEMINI_API_KEY
    if key:
        gemini_models = [
            "gemini-2.5-flash",
            "gemini-2.0-flash",
            "gemini-flash-latest",
        ]
        async with httpx.AsyncClient(timeout=12.0) as client:
            for model in gemini_models:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
                payload = {
                    "contents": [{"parts": [{"text": f"{system_instruction}\n\n{evaluation_prompt}"}]}],
                    "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
                }
                try:
                    resp = await client.post(url, json=payload)
                    if resp.status_code == 200:
                        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                        parsed = _extract_json_from_text(text)
                        if parsed and "ats_score" in parsed:
                            ai_score = max(0, min(100, int(round(float(parsed["ats_score"])))))
                            # Ground AI score with objective topic + margin + structure score
                            final_score = int(round(0.65 * ai_score + 0.35 * obj["objective_score"]))
                            final_score = max(0, min(100, final_score))
                            logger.info(
                                f"[ATS GEMINI SUCCESS] {model}: ai={ai_score}, obj={obj['objective_score']}, final={final_score}"
                            )
                            return {
                                "ats_score": final_score,
                                "strengths": parsed.get("strengths") or [f"Matched course topics: {', '.join(obj['matched_topics'][:5])}"],
                                "missing_skills": parsed.get("missing_skills") or obj["missing_topics"][:5],
                                "recommendation": parsed.get("recommendation", "Evaluation completed via Gemini AI & ATS topic/margin analysis."),
                                "layout_metrics": layout_metrics or {},
                                "matched_topics": obj["matched_topics"],
                                "score_breakdown": {
                                    "topic_score": obj["topic_score"],
                                    "structure_score": obj["structure_score"],
                                    "margin_score": obj["margin_score"],
                                    "ai_score": ai_score,
                                    "objective_score": obj["objective_score"],
                                },
                            }
                    else:
                        logger.warning(f"[ATS GEMINI {model} FAILED] HTTP {resp.status_code}: {resp.text[:200]}")
                except Exception as e:
                    logger.error(f"[ATS GEMINI {model} EXCEPTION] {e}")

    # Deterministic fallback using actual topic match + structure + side margins (never a static 75)
    strengths = []
    if obj["matched_topics"]:
        strengths.append(f"Matched course topics: {', '.join(obj['matched_topics'][:6])}")
    if layout_metrics and layout_metrics.get("left_margin_in") is not None:
        strengths.append(f"{layout_metrics.get('margin_status')} (L: {layout_metrics['left_margin_in']}\", R: {layout_metrics['right_margin_in']}\")")
    if not strengths:
        strengths.append("Resume text processed for ATS evaluation")

    missing_skills = obj["missing_topics"][:5] if obj["missing_topics"] else ["Deeper hands-on alignment with course topics"]
    score_val = obj["objective_score"]
    verdict = (
        "Strong alignment with course main topics and clean ATS side-margin formatting."
        if score_val >= 70
        else (
            "Partial alignment with course topics; strengthen missing skills and project details."
            if score_val >= 45
            else "Low alignment with course main topics or insufficient resume content."
        )
    )

    return {
        "ats_score": score_val,
        "strengths": strengths,
        "missing_skills": missing_skills,
        "recommendation": verdict,
        "layout_metrics": layout_metrics or {},
        "matched_topics": obj["matched_topics"],
        "score_breakdown": {
            "topic_score": obj["topic_score"],
            "structure_score": obj["structure_score"],
            "margin_score": obj["margin_score"],
            "objective_score": obj["objective_score"],
        },
    }
