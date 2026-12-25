"""Every model must be imported here.

Alembic autogenerates migrations by comparing the database to
`Base.metadata`, and a model class that was never imported is not in that
metadata. Forgetting to add one here is the classic cause of "my migration is
empty".
"""

from app.models.analysis import (
    Analysis,
    InputIdentifier,
    InputSet,
    MappingStatus,
    OmicsType,
)
from app.models.enrichment import (
    BackgroundMode,
    EnrichmentResult,
    EnrichmentRun,
    EnrichmentSource,
)
from app.models.structure import (
    DockingJob,
    JobStatus,
    LigandRecord,
    ProteinRecord,
    StructureKind,
    StructureRef,
)

__all__ = [
    "Analysis",
    "BackgroundMode",
    "DockingJob",
    "EnrichmentResult",
    "EnrichmentRun",
    "EnrichmentSource",
    "InputIdentifier",
    "InputSet",
    "JobStatus",
    "LigandRecord",
    "MappingStatus",
    "OmicsType",
    "ProteinRecord",
    "StructureKind",
    "StructureRef",
]
