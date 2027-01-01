from typing import Optional
from fastapi import APIRouter, Query
from Jobs.schemas import JobsListResponse, JobItem
from Jobs.services import service_fetch_jobs, service_get_job_by_slug

router = APIRouter(tags=["Jobs"])


@router.get("", response_model=JobsListResponse)
@router.get("/", response_model=JobsListResponse)
async def list_jobs(
    search: Optional[str] = Query("react", description="Search keyword (e.g. react, python, fastapi)"),
    remote: Optional[bool] = Query(None, description="Filter by remote availability"),
    location: Optional[str] = Query(None, description="Filter by job location substring"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(20, ge=1, le=100, description="Max number of jobs to return"),
):
    """
    Fetches live job listings from Arbeitnow Job Board API.
    """
    return await service_fetch_jobs(
        search=search,
        remote=remote,
        location=location,
        page=page,
        limit=limit,
    )


@router.get("/{slug}", response_model=JobItem)
async def get_job_detail(
    slug: str,
    search: Optional[str] = Query("react", description="Search keyword context"),
):
    """
    Returns details for a specific job posting by slug.
    """
    return await service_get_job_by_slug(slug=slug, search=search)
