"""Version 1 API router.

Routes are mounted here and nowhere else, so the full surface of the API can be
read in one screen. Modules are added as each phase lands; a route only appears
once the service behind it genuinely works.
"""

from fastapi import APIRouter

from app.api.v1.routes import analyses, health, omics

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(analyses.router)
api_router.include_router(omics.router)

# Mounted in later phases, as each module's service layer is implemented:
#   pathways.router    - Module C, KGML pathway explorer
#   proteins.router    - Module D, UniProt / RCSB / AlphaFold
#   ligands.router     - Module E, PubChem and RDKit
#   docking.router     - Module F, AutoDock Vina jobs
#   reports.router     - Module H, PDF and CSV export
