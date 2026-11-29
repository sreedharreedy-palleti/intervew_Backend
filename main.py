"""
Root application entrypoint delegating to Backend/main.py.
Allows Uvicorn and deployment platforms (like Render) to run cleanly from repo root.
"""
import os
import sys
from pathlib import Path

# Resolve Backend directory and ensure it is at the front of sys.path
backend_dir = Path(__file__).resolve().parent / "Backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

# Switch working directory to Backend so relative asset paths resolve properly
os.chdir(str(backend_dir))

# Import FastAPI application
from main import app  # noqa: F401
