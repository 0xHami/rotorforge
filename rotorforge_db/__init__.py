"""rotorforge_db: SQLAlchemy 2 (async) persistence for Rotorforge, SQLite and Postgres.

Dependency direction (02_ARCHITECTURE): this package imports `rotorforge_engine`; the engine
never imports this package. The engine only ever sees a `Catalogue` object, which
`rotorforge_db.catalogue.from_db` builds from the tables exactly as `Catalogue.load_dir` does
from JSON files.

    make_engine / session_factory        DAT-010   rotorforge_db.engine
    models (every table of 04 §4.5)      DAT-011   rotorforge_db.models, alembic/
    to_db / from_db round trip           DAT-012   rotorforge_db.catalogue
    repositories                         DAT-013…DAT-024   rotorforge_db.repo
    migrations                           python -m rotorforge_db upgrade|downgrade|seed
"""
from .catalogue import from_db, to_db  # noqa: F401
from .engine import DEFAULT_URL, database_url, make_engine, session_factory  # noqa: F401
from .models import Base  # noqa: F401

__all__ = ["Base", "DEFAULT_URL", "database_url", "from_db", "make_engine", "session_factory", "to_db"]
