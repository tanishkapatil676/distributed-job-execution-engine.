import os

APP_NAME: str = os.getenv(
    "APP_NAME",
    "Distributed Job Execution Engine",
)

DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"