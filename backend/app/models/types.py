"""Column types that work on both PostgreSQL and SQLite.

WHY THIS EXISTS
---------------
The platform stores a fair amount of semi-structured data: the overlapping
genes behind an enrichment result, the software versions a run used, a
ligand's descriptors. On PostgreSQL the right type for that is JSONB, which is
stored in a binary form that can be indexed and queried.

SQLite has no JSONB. It stores JSON as text.

Rather than pick one database and make the other impossible, this module
declares the type once with a per-dialect variant. PostgreSQL gets JSONB,
SQLite gets plain JSON, and no model has to know which database it is running
on.

This matters for a practical reason, not a theoretical one: a student running
this on a laptop should not have to install and configure PostgreSQL before
they can see the application work. SQLite is a single file and needs no
server. PostgreSQL stays the right choice for a real deployment, and nothing
about the schema changes when you switch.

The one behavioural difference worth knowing: on SQLite you cannot query
*inside* these columns efficiently. Nothing in this application does that
today, and if something ever needs to, that is a reason to deploy on
PostgreSQL rather than a reason to change the models.
"""

from __future__ import annotations

from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB

#: JSONB on PostgreSQL, JSON on SQLite. Use this everywhere instead of
#: importing JSONB directly.
JSONColumn = JSONB().with_variant(JSON(), "sqlite")
