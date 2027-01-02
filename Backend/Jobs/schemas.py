from typing import List, Optional
from pydantic import BaseModel


class JobItem(BaseModel):
    slug: str
    company_name: str
    title: str
    description: str
    sections: Optional[dict] = None
    remote: bool = False
    url: str
    tags: List[str] = []
    job_types: List[str] = []
    location: str = ""
    created_at: Optional[int] = None


class JobsListResponse(BaseModel):
    search: str
    total: int
    page: int
    jobs: List[JobItem]
