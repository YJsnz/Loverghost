from __future__ import annotations

import argparse
import os

from app.storage.db import migrate, open_database


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lifeagent")
    commands = parser.add_subparsers(dest="command", required=True)
    migrate_command = commands.add_parser("migrate", help="apply SQLite schema migrations")
    migrate_command.add_argument(
        "--db",
        default=os.environ.get("LIFEAGENT_DB", "./data/lifeagent.db"),
        help="SQLite database path (default: LIFEAGENT_DB or ./data/lifeagent.db)",
    )
    args = parser.parse_args(argv)

    if args.command == "migrate":
        connection = open_database(args.db)
        try:
            applied = migrate(connection)
        finally:
            connection.close()
        print("migration_applied" if applied else "schema_up_to_date")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
