"""Entrypoint for ChatNovella V3 on a separate test Amvera project.

It safeguards the persistent V3 storage directory and never uses Lite
session data. No API token is required.
"""
from __future__ import annotations

import os
from pathlib import Path

# V3 sessions must survive service rebuilds, in their own persistent Data.
os.environ.setdefault("CHATNOVELLA_V3_DATA_DIR", "/data/chatnovella-v3")
directory = Path(os.environ["CHATNOVELLA_V3_DATA_DIR"]).resolve()
unsafe = (Path("/data"), Path("/data/chatnovella-lite"),
          Path("/data/chatnovella"), Path("/data/chatnovella-v2"), Path("/app"))
if not directory.is_absolute() or any(
    directory == item or item in directory.parents for item in unsafe[1:]):
    raise RuntimeError("V3 requires its own absolute persistent data directory")
if directory == unsafe[0]:
    raise RuntimeError("Do not use the shared /data root directly for V3 sessions")
if not str(directory).startswith("/data/"):
    raise RuntimeError("For Amvera V3, data must live beneath the persistent /data mount")

from .api import app  # noqa: E402 (check storage isolation before initializing engine)
