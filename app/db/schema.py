from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text


def migrate(engine: Engine) -> None:
    """Run the same revision chain used by the deployment CLI, under one PG lock."""
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    with engine.begin() as connection:
        if engine.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(482749103)"))
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
