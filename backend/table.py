"""Future HishabAI ORM models belong here and must inherit the shared Base.

No business models are defined during environment setup. Alembic imports this
module to register future model metadata before inspecting Base.metadata.
"""

from database import Base

__all__ = ["Base"]
