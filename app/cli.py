from __future__ import annotations

import argparse
import getpass
import os
import sqlite3
import sys
import warnings

from app.auth.admin import AdminAlreadyExists, initialize_admin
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
    init_admin_command = commands.add_parser(
        "init-admin", help="initialize the local administrator password"
    )
    init_admin_command.add_argument(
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

    if args.command == "init-admin":
        if not sys.stdin.isatty():
            print("interactive_terminal_required", file=sys.stderr)
            return 2
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("设置管理员密码：")
                confirmation = getpass.getpass("再次输入管理员密码：")
        except (EOFError, getpass.GetPassWarning):
            print("secure_password_prompt_unavailable", file=sys.stderr)
            return 2
        if password != confirmation:
            print("password_confirmation_mismatch", file=sys.stderr)
            return 2

        connection = open_database(args.db)
        try:
            has_admin_table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='admin_accounts'"
            ).fetchone()
            if not has_admin_table:
                print("database_not_migrated", file=sys.stderr)
                return 2
            initialize_admin(connection, password)
        except AdminAlreadyExists:
            print("administrator_already_initialized", file=sys.stderr)
            return 2
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        finally:
            connection.close()
        print("administrator_initialized")
        return 0

    raise AssertionError("argparse accepted an unknown command")


if __name__ == "__main__":
    raise SystemExit(main())
