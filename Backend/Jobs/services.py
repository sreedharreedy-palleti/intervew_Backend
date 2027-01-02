import re
import html
from typing import Optional, List, Dict, Any
import httpx
from fastapi import HTTPException

ARBEITNOW_API_URL = "https://www.arbeitnow.com/api/job-board-api"


def _clean_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    text = html.unescape(raw_html)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _normalize_job(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "slug": item.get("slug") or "",
        "company_name": item.get("company_name") or "Unknown Company",
        "title": item.get("title") or "Untitled Role",
        "description": _clean_html(item.get("description") or ""),
        "remote": bool(item.get("remote", False)),
        "url": item.get("url") or "",
        "tags": item.get("tags") or [],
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
