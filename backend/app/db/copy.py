"""Copy a whole JobAppliesTracker database into a fresh SQLite file.

Used when an existing installation moves from PostgreSQL (or an older SQLite
file) to the local SQLite setup. The target keeps its schema from Alembic; this
module only moves rows, in foreign-key order, inside one transaction, so a
failure leaves the target empty and the source untouched.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.engine import Engine

from app.core.database import Base

# Seeded by migrations, not owned by the user: rows are matched by name and
# never duplicated or overwritten.
SEEDED_TABLES = {"platform_template"}


def _table_rows(source_connection, source_table, target_table) -> list[dict]:
    columns = [column for column in target_table.columns if column.name in source_table.columns]
    if not columns:
        return []
    rows = source_connection.execute(
        sa.select(*[source_table.c[column.name] for column in columns])
    ).mappings()
    return [{column.name: row[column.name] for column in columns} for row in rows]


def copy_database(source: Engine, target: Engine) -> dict[str, int]:
    """Copy every model table from ``source`` to ``target``.

    Rows already present in the target (same primary key) are skipped, and a
    column that exists only in the target is left to its default. Returns rows
    copied per table, including tables that had no rows.
    """
    source_metadata = sa.MetaData()
    source_metadata.reflect(bind=source)

    report: dict[str, int] = {}
    with source.connect() as source_connection, target.begin() as target_connection:
        for table in Base.metadata.sorted_tables:
            source_table = source_metadata.tables.get(table.name)
            if source_table is None:
                report[table.name] = 0
                continue

            payload = _table_rows(source_connection, source_table, table)
            if table.name in SEEDED_TABLES and "name" in table.columns:
                existing = set(
                    target_connection.execute(sa.select(table.c.name)).scalars().all()
                )
                payload = [{key: value for key, value in row.items() if key != "id"} for row in payload if row.get("name") not in existing]
            elif table.primary_key.columns:
                key_columns = [table.c[column.name] for column in table.primary_key.columns]
                existing = {
                    tuple(row)
                    for row in target_connection.execute(sa.select(*key_columns)).all()
                }
                payload = [
                    row
                    for row in payload
                    if tuple(row[column.name] for column in table.primary_key.columns) not in existing
                ]

            if payload:
                target_connection.execute(table.insert(), payload)
            report[table.name] = len(payload)
    return report
