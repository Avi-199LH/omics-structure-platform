"""Health and capability reporting.

`/health` is the shallow check Docker Compose uses to decide the container is
up. `/health/capabilities` is the interesting one: it reports, honestly, which
parts of the platform this particular deployment can actually perform.

That endpoint is how the "never pretend a feature is complete" rule becomes
something the interface can obey rather than something the developer has to
remember. The frontend reads it at startup and disables what is genuinely
unavailable, with the reason shown, instead of offering a button that fails.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
from typing import Any

from fastapi import APIRouter
from sqlalchemy import text

from app.config import get_settings
from app.database import engine

router = APIRouter(tags=["system"])


@router.get("/health", summary="Liveness check")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/capabilities", summary="What this deployment can actually do")
async def capabilities() -> dict[str, Any]:
    """Report every dependency's real state.

    Each entry is `available` plus, when it is not, a `reason` written for a
    human. No entry is ever optimistic: a module reports available only once
    the thing it needs has been found.
    """
    settings = get_settings()

    return {
        "database": _check_database(),
        "cache": _check_redis(),
        "docking_engine": _check_vina(),
        "chemistry": _check_import(
            "rdkit",
            "RDKit is not installed, so molecular descriptors and 2D structure "
            "rendering are unavailable. Install the 'science' extra.",
        ),
        "ligand_preparation": _check_import(
            "meeko",
            "Meeko is not installed, so ligands cannot be prepared for docking. "
            "Install the 'science' extra.",
        ),
        "structure_parsing": _check_import(
            "Bio",
            "Biopython is not installed, so structure files cannot be parsed "
            "server-side. Install the 'science' extra.",
        ),
        "environment": settings.environment,
    }


def _check_database() -> dict[str, Any]:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"available": True}
    except Exception as exc:
        return {
            "available": False,
            "reason": (
                "The database is not reachable, so analyses cannot be saved. "
                f"({exc.__class__.__name__})"
            ),
        }


def _check_redis() -> dict[str, Any]:
    if not get_settings().redis_url:
        return {
            "available": True,
            "backend": "in_process",
            "reason": "Using in-memory caching. It is cleared when the backend restarts.",
        }
    try:
        import redis

        client = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
        client.ping()
        return {"available": True, "backend": "redis"}
    except Exception:
        # Not a failure. The adapters fall back to an in-process cache, which
        # works but is per-process and lost on restart.
        return {
            "available": True,
            "backend": "in_process",
            "reason": (
                "Redis is not reachable. External database responses are cached "
                "in process memory instead, which is slower across restarts."
            ),
        }


def _check_vina() -> dict[str, Any]:
    """Look for the AutoDock Vina binary.

    We ship and call the official static binary rather than the `vina` Python
    package: that package has no wheel and fails to build from source without
    Boost and SWIG, which was confirmed on this project's own build machine.
    """
    settings = get_settings()
    path = settings.vina_binary_path

    found = path if os.path.isfile(path) and os.access(path, os.X_OK) else shutil.which("vina")

    if not found:
        return {
            "available": False,
            "reason": (
                "AutoDock Vina was not found, so molecular docking cannot run in "
                "this deployment. Docking jobs will be rejected rather than "
                "returning a score. Expected the binary at "
                f"'{path}' or on PATH."
            ),
        }
    return {"available": True, "path": found}


def _check_import(module: str, reason: str) -> dict[str, Any]:
    if importlib.util.find_spec(module) is None:
        return {"available": False, "reason": reason}
    return {"available": True}
