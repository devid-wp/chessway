"""Import every module's ORM models so Alembic sees the full metadata.

Add an import here whenever a module gains its first model.
"""

from app.db.base import Base

__all__ = ["Base"]
