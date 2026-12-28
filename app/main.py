from fastapi import FastAPI

from app.core.config import APP_NAME

app = FastAPI(title=APP_NAME)


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "message": "Distributed Job Execution Engine is running",
        "status": "healthy",
    }
@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}