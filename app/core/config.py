import os

from dotenv import load_dotenv

load_dotenv()

APP_NAME: str = os.getenv(
    "APP_NAME",
    "Distributed Job Execution Engine",
)

DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"

DATABASE_URL: str = os.getenv("DATABASE_URL", "")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not configured.")

REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
