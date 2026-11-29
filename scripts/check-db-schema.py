from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.storage.db import SCHEMA_VERSION


def main() -> int:
    if len(sys.argv) != 2:
        print(json.dumps({"error": "invalid_arguments"}))
        return 2

    database_path = Path(sys.argv[1]).expanduser().resolve()
    result = {
        "exists": database_path.is_file(),
        "version": 0,
        "required": SCHEMA_VERSION,
    }
    if result["exists"]:
        try:
            with sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True) as connection:
                row = connection.execute(
                    "SELECT MAX(version) FROM schema_migrations"
                ).fetchone()
            result["version"] = int(row[0] or 0)
        except sqlite3.Error:
            print(json.dumps({"error": "database_schema_unreadable"}))
            return 2

    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
