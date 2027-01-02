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
