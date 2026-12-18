"""Streamlit Community Cloud entry point for the standalone repository."""

import os
import sys
from pathlib import Path

scripts = str(Path(__file__).resolve().parent / "scripts")
if scripts not in sys.path:
    sys.path.insert(0, scripts)

from explorer import run  # noqa: E402

run(allow_uploads=os.getenv("ML_COMPASS_ALLOW_UPLOADS") == "1")
