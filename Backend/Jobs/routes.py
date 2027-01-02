from typing import Optional
from fastapi import APIRouter, Query, Depends, Form, File, UploadFile
from motor.motor_asyncio import AsyncIOMotorDatabase
from database import get_database
from auth.services.security_service import get_current_user
from Jobs.schemas import JobsListResponse, JobItem, JobApplicationResponse
from Jobs.services import service_fetch_jobs, service_get_job_by_slug, service_apply_job_with_resume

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


@router.post("/apply", response_model=JobApplicationResponse)
async def apply_for_job_with_resume(
    slug: str = Form(...),
    job_title: str = Form(...),
    company_name: str = Form(...),
    job_description: str = Form(""),
    job_tags: str = Form(""),
    full_name: str = Form(...),
    dob: str = Form(...),
    college: str = Form(...),
    year: str = Form(...),
    resume: UploadFile = File(...),
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(get_current_user),
):
    """
    Submits a candidate's resume application for a job posting and runs 100-point ATS scoring.
    """
    return await service_apply_job_with_resume(
        slug=slug,
        job_title=job_title,
        company_name=company_name,
        job_description=job_description,
        job_tags=job_tags,
        full_name=full_name,
        dob=dob,
        college=college,
        year=year,
        resume_file=resume,
        current_user=current_user,
        db=db,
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
