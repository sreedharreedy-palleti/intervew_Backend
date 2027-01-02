from typing import List, Optional
from fastapi import APIRouter, Depends, Form, File, UploadFile, BackgroundTasks, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from database import get_database
from auth.services.security_service import get_current_user, get_optional_current_user
from Users.schemas.user_course_schemas import CourseUserResponse, EnrollmentApplicationResponse
from Users.services.user_course_service import (
    service_get_user_courses,
    service_get_user_course_detail,
    service_enroll_user_with_ai,
    service_get_resume_file,
)
from Users.services.user_profile_service import service_get_user_profile

router = APIRouter()


@router.get("/profile")
async def get_candidate_profile(
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(get_current_user),
):
    """Returns aggregated candidate profile stats, ATS history, badges, and activity."""
    return await service_get_user_profile(current_user, db)


@router.get("", response_model=List[CourseUserResponse])
@router.get("/", response_model=List[CourseUserResponse])
async def get_courses_catalog(
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: Optional[dict] = Depends(get_optional_current_user),
):
    uid = str(current_user["_id"]) if current_user else ""
    email = current_user.get("email", "") if current_user else ""
    return await service_get_user_courses(uid, db, email)


@router.get("/resume/{resume_id}")
async def get_candidate_resume(
    resume_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    """
    Streams the candidate's resume directly from MongoDB.
    """
    return await service_get_resume_file(resume_id, db)


@router.get("/{course_id}", response_model=CourseUserResponse)
async def get_course_details(
    course_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: Optional[dict] = Depends(get_optional_current_user),
):
    uid = str(current_user["_id"]) if current_user else ""
    email = current_user.get("email", "") if current_user else ""
    return await service_get_user_course_detail(course_id, uid, db, email)


@router.post("/{course_id}/enroll", response_model=EnrollmentApplicationResponse, status_code=status.HTTP_200_OK)
async def enroll_in_course_with_resume(
    course_id: str,
    background_tasks: BackgroundTasks,
    full_name: str = Form(..., description="Full Name"),
    dob: str = Form(..., description="Date of Birth"),
    college: str = Form(..., description="College or Institute"),
    year: str = Form(..., description="Graduation Year / Academic Year"),
    resume: UploadFile = File(..., description="Resume in PDF or DOCX format"),
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(get_current_user),
):
    return await service_enroll_user_with_ai(
        course_id=course_id,
        full_name=full_name,
        dob=dob,
        college=college,
        year=year,
        resume_file=resume,
        current_user=current_user,
        background_tasks=background_tasks,
        db=db,
    )
