import os
from pathlib import Path
from typing import Final, Optional

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.constants import ALEMBIC_INI

LEGACY_HEAD: Final[str] = "0046"
LEGACY_REVISIONS: Final[frozenset[str]] = frozenset(f"{number:04d}" for number in range(1, 47))
# the custom fork's hybrid chain: upstream 0001-0025, fork 0026, renumbered
# upstream 0026b, upstream 0027-0039, fork 0040-0047, renumbered upstream 0048,
# fork 0049-0062. Its schema is a superset of vanilla ~0040, so the vanilla
# legacy upgrade must NEVER run on it (revision ids 0040-0046 mean other things).
FORK_HEAD: Final[str] = "0062"
FORK_REVISIONS: Final[frozenset[str]] = frozenset(
    [f"{number:04d}" for number in range(1, 27)]
    + ["0026b"]
    + [f"{number:04d}" for number in range(27, 63)]
)
_MIGRATIONS_DIR: Final[Path] = Path(__file__).parent / "migrations"
# kept on the old schema: the revision the old image ran on, before our upgrade to LEGACY_HEAD
_ORIGIN_PREFIX: Final[str] = "remnashop-legacy-origin:"
_FORK_ORIGIN_PREFIX: Final[str] = "remnashop-fork-origin:"


def fork_mode() -> bool:
    """LEGACY_FORK_MODE=true: convert the custom fork's database, not vanilla 0.8.x."""
    return os.environ.get("LEGACY_FORK_MODE", "").strip().lower() == "true"


def accepted_revisions() -> frozenset[str]:
    return FORK_REVISIONS if fork_mode() else LEGACY_REVISIONS


def expected_head() -> str:
    return FORK_HEAD if fork_mode() else LEGACY_HEAD


def new_chain_revisions() -> frozenset[str]:
    """Every revision of this image's own chain, the head and those before it."""
    script = ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))
    return frozenset(revision.revision for revision in script.walk_revisions())


def upgrade_legacy(connection: Connection, revision: str = LEGACY_HEAD) -> None:
    """Commits after each migration, so the connection must have no open transaction."""
    if fork_mode():
        raise RuntimeError(
            "upgrade_legacy must not run on the fork chain: its revision ids collide "
            "with the vanilla ones. The fork schema is already at its head."
        )
    if connection.in_transaction():
        raise RuntimeError("upgrade_legacy needs a connection with no open transaction")
    config = Config()
    config.set_main_option("script_location", str(_MIGRATIONS_DIR))
    config.attributes["connection"] = connection
    command.upgrade(config, revision)


async def current_revision(connection: AsyncConnection, schema: str = "public") -> Optional[str]:
    exists = await connection.scalar(
        text("SELECT to_regclass(:name)"), {"name": f"{schema}.alembic_version"}
    )
    if exists is None:
        return None
    version: Optional[str] = await connection.scalar(
        text(f'SELECT version_num FROM "{schema}".alembic_version')
    )
    return version


async def recorded_origin(connection: AsyncConnection, schema: str) -> Optional[str]:
    comment: Optional[str] = await connection.scalar(
        text("SELECT obj_description(to_regnamespace(:schema), 'pg_namespace')"),
        {"schema": schema},
    )
    if comment is None:
        return None
    for prefix in (_ORIGIN_PREFIX, _FORK_ORIGIN_PREFIX):
        if comment.startswith(prefix):
            return comment.removeprefix(prefix)
    return None


async def record_origin(connection: AsyncConnection, schema: str, revision: str) -> None:
    if revision not in accepted_revisions():
        raise ValueError(f"Not an old-version revision: {revision!r}")
    prefix = _FORK_ORIGIN_PREFIX if fork_mode() else _ORIGIN_PREFIX
    # COMMENT takes no bind parameters; the revision is checked above
    await connection.execute(
        text(f"COMMENT ON SCHEMA \"{schema}\" IS '{prefix}{revision}'")
    )
