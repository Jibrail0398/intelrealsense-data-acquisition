"""Additive schema changes for databases created by an older version.

``create_all`` creates missing tables but never adds columns to a table that
already exists, so a database from before a column was introduced would fail
on the first query. Each entry here adds one column, only when it is missing;
existing rows keep their data.
"""

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

log = logging.getLogger(__name__)

# table -> [(column, SQLite column definition)]
_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "projects": [
        ("subject_mode", "BOOLEAN NOT NULL DEFAULT 0"),
    ],
    "captures": [
        ("subject_id", "INTEGER REFERENCES project_subjects(id) ON DELETE SET NULL"),
        ("subject_name", "VARCHAR(120)"),
    ],
}

_INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_captures_subject_id ON captures (subject_id)",
]


def add_missing_columns(engine: Engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in _COLUMNS.items():
            if table not in tables:
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, definition in columns:
                if name not in existing:
                    log.info("Migrating database: adding %s.%s", table, name)
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
        for statement in _INDEXES:
            conn.execute(text(statement))
