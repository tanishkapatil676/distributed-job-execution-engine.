from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_type: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[a-zA-Z0-9_.-]+$",
    )
    payload: dict[str, Any]
    priority: int = Field(default=5, ge=1, le=10)


class JobResponse(BaseModel):
    id: UUID
    job_type: str
    payload: dict[str, Any]
    priority: int
    status: Literal["QUEUED"]
    created_at: datetime
    