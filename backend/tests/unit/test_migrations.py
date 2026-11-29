"""A database created before subjects existed is upgraded in place, keeping its rows."""

from sqlalchemy import create_engine, inspect, text

from app.db.session import init_db

# The schema of projects and captures as shipped before subjects were added.
_OLD_SCHEMA = [
    """CREATE TABLE projects (id INTEGER PRIMARY KEY, name VARCHAR(120) UNIQUE NOT NULL,
       destination_dir VARCHAR(1024) NOT NULL, formats JSON NOT NULL,
       created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)""",
    """CREATE TABLE project_classes (id INTEGER PRIMARY KEY,
       project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
       name VARCHAR(120) NOT NULL, position INTEGER NOT NULL, created_at DATETIME NOT NULL,
       UNIQUE (project_id, name))""",
    """CREATE TABLE captures (id INTEGER PRIMARY KEY,
       project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
       class_id INTEGER REFERENCES project_classes(id) ON DELETE SET NULL,
       class_name VARCHAR(120) NOT NULL, image_name VARCHAR(160) NOT NULL, "index" INTEGER NOT NULL,
       files JSON NOT NULL, burst_id VARCHAR(32) NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
       depth_scale FLOAT NOT NULL, meta JSON NOT NULL, captured_at DATETIME NOT NULL)""",
    """INSERT INTO projects VALUES (1, 'Aceh', '/data/aceh', '["png"]', '2026-11-01', '2026-11-01')""",
    """INSERT INTO project_classes VALUES (1, 1, 'stunting', 0, '2026-11-01')""",
    """INSERT INTO captures VALUES (1, 1, 1, 'stunting', 'stunting-0001', 1, '{}', 'b1', 640, 480, 0.001,
       '{}', '2026-11-01')""",
]


def test_old_database_gains_subject_columns(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        for statement in _OLD_SCHEMA:
            conn.execute(text(statement))

    init_db(engine)
    init_db(engine)  # running it again is a no-op

    columns = {t: {c["name"] for c in inspect(engine).get_columns(t)} for t in ("projects", "captures")}
    assert "subject_mode" in columns["projects"]
    assert {"subject_id", "subject_name"} <= columns["captures"]
    assert "project_subjects" in inspect(engine).get_table_names()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT name, subject_mode FROM projects")).one() == ("Aceh", 0)
        assert conn.execute(text("SELECT image_name, subject_id FROM captures")).one() == ("stunting-0001", None)
