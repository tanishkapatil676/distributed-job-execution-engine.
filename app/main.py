from fastapi import FastAPI

from app.api.routes.jobs import router as jobs_router
from app.api.routes.workers import router as workers_router
from app.core.config import APP_NAME

app = FastAPI(title=APP_NAME)

app.include_router(jobs_router)
app.include_router(workers_router)


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "message": "Distributed Job Execution Engine is running",
        "status": "healthy",
    }


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}