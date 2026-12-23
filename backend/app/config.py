import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


def database_url() -> str:
    load_dotenv(ROOT / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise ValueError("DATABASE_URL is required.")
    return url


def dataset_path() -> Path:
    load_dotenv(ROOT / ".env")
    configured = os.environ.get("TWIGGY_DATASET_PATH", "data/twiggy_genie_v1")
    return ROOT / configured
