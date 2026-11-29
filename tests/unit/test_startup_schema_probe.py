from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from app.storage.db import SCHEMA_VERSION, migrate, open_database


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROBE = PROJECT_ROOT / "scripts" / "check-db-schema.py"


def _probe(database: Path) -> dict[str, object]:
    result = subprocess.run(
        [sys.executable, str(PROBE), str(database)],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def test_schema_probe_reports_current_and_stale_versions_read_only(tmp_path) -> None:
    stale_database = tmp_path / "stale.db"
    current_database = tmp_path / "current.db"
    for path, target_version in ((stale_database, 19), (current_database, SCHEMA_VERSION)):
        connection = open_database(path)
        try:
            migrate(connection, target_version=target_version)
        finally:
            connection.close()

    assert _probe(stale_database) == {
        "exists": True,
        "version": 19,
        "required": SCHEMA_VERSION,
    }
    assert _probe(current_database) == {
        "exists": True,
        "version": SCHEMA_VERSION,
        "required": SCHEMA_VERSION,
    }


def test_schema_probe_does_not_create_a_missing_database(tmp_path) -> None:
    missing_database = tmp_path / "missing.db"

    assert _probe(missing_database) == {
        "exists": False,
        "version": 0,
        "required": SCHEMA_VERSION,
    }
    assert not missing_database.exists()
