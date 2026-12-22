"""Vercel serverless entrypoint for the ResumeX FastAPI backend."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("RESUMEX_CONTEXTUAL_ROADMAP", "1")

from app.api import app

__all__ = ["app"]
