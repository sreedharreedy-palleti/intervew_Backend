from fastapi import APIRouter, Depends
from motor.motor_asyncio import AsyncIOMotorDatabase
from database import get_database
from auth.services.security_service import get_current_user
from Users.services.user_profile_service import service_get_user_profile
from .user_course_routes import router as user_course_routes

users_router = APIRouter()


@users_router.get("/profile", tags=["User Profile"])
async def get_candidate_profile(
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(get_current_user),
):
    """Returns aggregated candidate profile stats, ATS history, badges, and activity."""
    return await service_get_user_profile(current_user, db)


users_router.include_router(user_course_routes, prefix="/courses", tags=["User Courses"])
