"""FastAPI application entry point.

Run in development with:
    uvicorn app.main:app --reload --port 8000

Interactive API documentation is then at http://localhost:8000/docs — FastAPI
generates it from the Pydantic schemas, which is one of the main reasons this
project uses FastAPI rather than Flask. The documentation cannot drift from the
code, because it *is* the code.
"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.config import get_settings
from app.database import create_tables_if_missing
from app.errors import register_error_handlers
from app.logging_conf import configure_logging

configure_logging()
logger = logging.getLogger(__name__)

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description=(
        "Integrated platform linking omics interpretation with KEGG pathway "
        "enrichment, protein structure retrieval and molecular docking.\n\n"
        "**Scientific note.** Enrichment statistics are computed with a "
        "hypergeometric over-representation test and Benjamini-Hochberg FDR "
        "correction; the background set used is recorded on every run. "
        "Structures are labelled as experimentally determined or computationally "
        "predicted and are never presented as equivalent. Docking scores are "
        "scoring-function estimates, not measured binding affinities."
    ),
    docs_url="/docs",
    openapi_url="/openapi.json",
)

# CORS is needed only because the Vite dev server runs on a different port
# during development. In a deployed build the frontend is served from the same
# origin and this list is empty.
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

register_error_handlers(app)
app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.on_event("startup")
async def _on_startup() -> None:
    logger.info(
        "application starting",
        extra={
            "ctx_environment": settings.environment,
            "ctx_api_prefix": settings.api_v1_prefix,
        },
    )
    # On SQLite this creates the schema so the application starts on a fresh
    # machine with nothing installed. On PostgreSQL it does nothing, because
    # that path runs Alembic migrations. See app/database.py.
    create_tables_if_missing()
