import re
import html
from typing import Optional, List, Dict, Any
import httpx
from fastapi import HTTPException

ARBEITNOW_API_URL = "https://www.arbeitnow.com/api/job-board-api"


def _html_to_lines(raw_html: str) -> List[str]:
    """Converts HTML into clean preserved lines and bullet items."""
    if not raw_html:
        return []
    text = html.unescape(raw_html)
    text = re.sub(r"(?i)<li[^>]*>", "\n• ", text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|h[1-6]|li|ul|ol|tr|section|article)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = []
    for raw_line in text.splitlines():
        cleaned = re.sub(r"\s+", " ", raw_line).strip()
        if cleaned:
            lines.append(cleaned)
    return lines


def _clean_html(raw_html: str) -> str:
    return "\n".join(_html_to_lines(raw_html))


def _classify_heading(line: str) -> Optional[str]:
    clean = line.strip().rstrip(":").lower()
    if len(clean) > 65 or line.startswith("•"):
        return None
    if any(k in clean for k in ("about", "overview", "who we are", "the role", "company", "mission")):
        return "about"
    if any(k in clean for k in ("skill", "tech stack", "technologies", "tools")):
        return "skills"
    if any(k in clean for k in ("experience", "requirement", "qualification", "what you bring", "who you are", "must have", "nice to have", "profile")):
        return "experience"
    if any(k in clean for k in ("responsibilit", "what you'll do", "what you will do", "your role", "day to day", "duties", "tasks")):
        return "responsibilities"
    if any(k in clean for k in ("benefit", "perk", "offer", "compensation", "salary", "why join", "what we offer")):
        return "benefits"
    return None


def _parse_job_sections(raw_html: str, tags: List[str]) -> Dict[str, Any]:
    """
    Organizes job details into ordered sections:
      1. about
      2. skills
      3. experience
      4. responsibilities
      5. benefits / other
    """
    lines = _html_to_lines(raw_html)
    sections: Dict[str, List[str]] = {
        "about": [],
        "skills": list(tags or []),
        "experience": [],
        "responsibilities": [],
        "benefits": [],
        "other": [],
    }

    current = "about"
    for line in lines:
        heading_cat = _classify_heading(line)
        if heading_cat:
            current = heading_cat
            # Skip pure short heading lines; keep if it also has inline content
            if len(line.rstrip(":")) <= 45:
                continue
        if line not in sections[current]:
            sections[current].append(line)

    return sections


def _normalize_job(item: Dict[str, Any]) -> Dict[str, Any]:
    raw_desc = item.get("description") or ""
    tags = item.get("tags") or []
    return {
        "slug": item.get("slug") or "",
        "company_name": item.get("company_name") or "Unknown Company",
        "title": item.get("title") or "Untitled Role",
        "description": _clean_html(raw_desc),
        "sections": _parse_job_sections(raw_desc, tags),
        "remote": bool(item.get("remote", False)),
        "url": item.get("url") or "",
        "tags": tags,
        "job_types": item.get("job_types") or [],
        "location": item.get("location") or "",
        "created_at": item.get("created_at"),
    }


async def service_fetch_jobs(
    search: Optional[str] = "react",
    remote: Optional[bool] = None,
    location: Optional[str] = None,
    page: int = 1,
    limit: int = 20,
) -> Dict[str, Any]:
    """
    Fetches live job listings from Arbeitnow Job Board API and applies optional filters.
    """
    search_term = (search or "react").strip()
    params: Dict[str, Any] = {"page": max(1, page)}
    if search_term:
        params["search"] = search_term

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(ARBEITNOW_API_URL, params=params)
            if resp.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"Arbeitnow job board returned HTTP {resp.status_code}.",
                )
            payload = resp.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to fetch jobs from Arbeitnow API: {str(exc)}",
        )

    raw_jobs: List[Dict[str, Any]] = payload.get("data") or []
    normalized = [_normalize_job(j) for j in raw_jobs]

    if remote is not None:
        normalized = [j for j in normalized if j["remote"] is remote]

    if location and location.strip():
        loc_q = location.strip().lower()
        normalized = [j for j in normalized if loc_q in (j["location"] or "").lower()]

    if limit and limit > 0:
        normalized = normalized[:limit]

    return {
        "search": search_term,
        "total": len(normalized),
        "page": max(1, page),
        "jobs": normalized,
    }


async def service_get_job_by_slug(slug: str, search: Optional[str] = "react") -> Dict[str, Any]:
    """
    Finds a specific job posting by slug from Arbeitnow listings.
    """
    data = await service_fetch_jobs(search=search, page=1, limit=100)
    for job in data["jobs"]:
        if job["slug"] == slug:
            return job
    raise HTTPException(status_code=404, detail=f"Job '{slug}' not found.")


async def service_apply_job_with_resume(
    slug: str,
    job_title: str,
    company_name: str,
    job_description: str,
    job_tags: str,
    full_name: str,
    dob: str,
    college: str,
    year: str,
    resume_file,
    current_user: dict,
    db,
) -> Dict[str, Any]:
    """
    Evaluates a candidate's resume against a live job posting using the
    100-point ATS algorithm, stores the resume in MongoDB, and saves the job application.
    """
    from datetime import datetime, timezone
    from pathlib import Path
    from Resume_Analysis.resume_parser import extract_resume_text, extract_resume_layout_metrics
    from Resume_Analysis.gemini_ats_client import run_ats_evaluation
    from Users.services.resume_storage_service import service_store_resume

    file_ext = Path(resume_file.filename or "resume.pdf").suffix.lower()
    if file_ext not in {".pdf", ".doc", ".docx"}:
        raise HTTPException(status_code=400, detail="Only PDF and DOCX resume files are supported.")

    file_bytes = await resume_file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded resume file is empty.")

    extracted_text = extract_resume_text(file_bytes, resume_file.filename or "resume.pdf")
    if not extracted_text:
        extracted_text = "No extractable text was found in the uploaded file."
    layout_metrics = extract_resume_layout_metrics(file_bytes, resume_file.filename or "resume.pdf")

    tags_list = [t.strip() for t in (job_tags or "").split(",") if t.strip()]
    evaluation = await run_ats_evaluation(
        resume_text=extracted_text,
        course_title=job_title,
        course_description=job_description or f"{job_title} at {company_name}",
        prerequisites=tags_list,
        syllabus=tags_list,
        layout_metrics=layout_metrics,
    )

    ats_score = int(evaluation.get("ats_score", 0))
    status_label = "shortlisted" if ats_score >= 70 else "rejected"
    user_id = str(current_user["_id"]).strip()
    user_email = str(current_user.get("email") or "").strip().lower()

    content_type = resume_file.content_type or (
        "application/pdf"
        if file_ext == ".pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    stored_resume = await service_store_resume(
        user_id=user_id,
        course_id=f"job_{slug}",
        candidate_name=full_name,
        candidate_email=user_email,
        filename=resume_file.filename or "resume.pdf",
        file_bytes=file_bytes,
        content_type=content_type,
        extracted_text=extracted_text,
        db=db,
    )

    await db["job_applications"].insert_one({
        "user_id": user_id,
        "candidate_name": full_name,
        "email": user_email,
        "dob": dob,
        "college": college,
        "year": year,
        "slug": slug,
        "job_title": job_title,
        "company_name": company_name,
        "ats_score": ats_score,
        "status": status_label,
        "resume_id": stored_resume.get("resume_id"),
        "ai_analysis": evaluation,
        "applied_at": datetime.now(timezone.utc),
    })

    return {
        "message": (
            f"Your resume matched {ats_score}% for {job_title} at {company_name}!"
        ),
        "job_title": job_title,
        "company_name": company_name,
        "ats_score": ats_score,
        "status": status_label,
        "strengths": evaluation.get("strengths", []),
        "missing_skills": evaluation.get("missing_skills", []),
        "missing_resume_items": evaluation.get("missing_resume_items", []),
        "score_breakdown": evaluation.get("score_breakdown"),
        "recommendation": evaluation.get("recommendation", ""),
    }
