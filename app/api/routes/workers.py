from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.job import WorkerResponse
from app.services.job_store import list_workers

router = APIRouter(prefix="/workers", tags=["workers"])


@router.get("", response_model=list[WorkerResponse])
def read_workers(
    db: Session = Depends(get_db),
) -> list[WorkerResponse]:
    workers = list_workers(db)
    return [
        WorkerResponse.model_validate(worker)
        for worker in workers
    ]
