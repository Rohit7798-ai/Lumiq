"""Top-level forwarding package for data_cleaning."""

import sys
from pathlib import Path

# Add backend directory to sys.path if not present
backend_dir = Path(__file__).resolve().parent / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from backend.data_cleaning import *
from backend.data_cleaning import __all__
