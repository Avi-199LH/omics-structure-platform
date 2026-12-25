"""Version 1 API router.

Routes are mounted here and nowhere else, so the full surface of the API can be
read in one screen. Modules are added as each phase lands; a route only appears
once the service behind it genuinely works.
"""

from fastapi import APIRouter

from app.api.v1.routes import analyses, health, ligands, omics, pathways, proteins

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(analyses.router)
api_router.include_router(omics.router)
api_router.include_router(pathways.router)
api_router.include_router(proteins.router)
api_router.include_router(ligands.router)

# Mounted in later phases, as each module's service layer is implemented:
#   ligands.router     - Module E, PubChem and RDKit
#   docking.router     - Module F, AutoDock Vina jobs
#   reports.router     - Module H, PDF and CSV export
