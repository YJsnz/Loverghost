from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import sqlite3
import sys
import tempfile
import warnings
from pathlib import Path

from app.auth.admin import AdminAlreadyExists, initialize_admin
from app.clock import SystemClock
from app.memory.seed_import import (
    SeedImportError,
    import_memory_seed,
    load_memory_seed,
    preview_memory_seed_import,
)
from app.storage.backup import (
    BackupError,
    clear_restore_quarantine,
    create_encrypted_backup,
    restore_encrypted_backup,
)
from app.storage.db import migrate, open_database


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="loverghost")
    commands = parser.add_subparsers(dest="command", required=True)
    migrate_command = commands.add_parser("migrate", help="apply SQLite schema migrations")
    migrate_command.add_argument(
        "--db",
        default=os.environ.get("LIFEAGENT_DB", "./data/loverghost.db"),
        help="SQLite database path (default: LIFEAGENT_DB or ./data/loverghost.db)",
    )
    seed_import_command = commands.add_parser(
        "import-memory-seed",
        help="validate a local memory seed; use --apply to import it transactionally",
    )
    seed_import_command.add_argument("--file", required=True, help="private JSON seed file")
    seed_import_command.add_argument(
        "--db",
        default=os.environ.get("LIFEAGENT_DB", "./data/loverghost.db"),
        help="SQLite database path (default: LIFEAGENT_DB or ./data/loverghost.db)",
    )
    seed_import_command.add_argument(
        "--apply",
        action="store_true",
        help="apply the reviewed import; without this flag only a dry run is performed",
    )
    init_admin_command = commands.add_parser(
        "init-admin", help="initialize the local administrator password"
    )
    init_admin_command.add_argument(
        "--db",
        default=os.environ.get("LIFEAGENT_DB", "./data/loverghost.db"),
        help="SQLite database path (default: LIFEAGENT_DB or ./data/loverghost.db)",
    )
    backup_command = commands.add_parser("backup", help="create an encrypted SQLite backup")
    backup_command.add_argument(
        "--db", default=os.environ.get("LIFEAGENT_DB", "./data/loverghost.db")
    )
    backup_command.add_argument("--output", required=True)
    restore_command = commands.add_parser("restore", help="restore an encrypted backup in isolation")
    restore_command.add_argument("--backup", required=True)
    restore_command.add_argument("--target", required=True)
    restore_command.add_argument("--deletion-journal")
    restore_ack_command = commands.add_parser(
        "restore-ack", help="clear restore quarantine after operator review"
    )
    restore_ack_command.add_argument(
        "--db", default=os.environ.get("LIFEAGENT_DB", "./data/loverghost.db")
    )
    commands.add_parser(
        "evaluate-trajectory",
        help="run the fixed 30-day synthetic memory and life-state evaluation",
    )
    soak_command = commands.add_parser(
        "mock-soak",
        help="run synthetic Mock traffic in an isolated temporary database",
    )
    duration = soak_command.add_mutually_exclusive_group(required=True)
    duration.add_argument("--duration-hours", type=float)
    duration.add_argument("--duration-seconds", type=float)
    soak_command.add_argument("--interval-seconds", type=float, default=60)
    weixin_login_command = commands.add_parser(
        "weixin-login", help="connect a local Weixin AI Bot account with a QR code"
    )
    weixin_login_command.add_argument(
        "--credentials",
        default=os.environ.get("LIFEAGENT_WECHAT_CREDENTIALS", "./data/weixin-account.json"),
        help="local credential file path (default: LIFEAGENT_WECHAT_CREDENTIALS or ./data/weixin-account.json)",
    )
    weixin_login_command.add_argument(
        "--qr-output",
        default=".local/weixin-login.svg",
        help="temporary local SVG path for scanning (default: .local/weixin-login.svg)",
    )
    cognition_status = commands.add_parser('cognition-status', help='inspect local cognitive state without model calls')
    cognition_status.add_argument('--db', default=os.environ.get('LIFEAGENT_DB','./data/loverghost.db'))
    args = parser.parse_args(argv)

    if args.command == 'cognition-status':
        from app.cognition.thought_pool import list_thoughts
        from app.growth.consolidation import latest_consolidation
        if not Path(args.db).is_file():
            print('database_not_found', file=sys.stderr)
            return 2
        connection = open_database(args.db)
        try:
            thoughts = list_thoughts(connection, now=SystemClock().now())
            drives = connection.execute('SELECT * FROM cognitive_drives WHERE id=1').fetchone()
            report = {'thoughts': thoughts, 'drives': dict(drives) if drives else None,
                      'latest_consolidation': latest_consolidation(connection),
                      'external_action_enabled_by_this_command': False}
        except (sqlite3.Error, ValueError):
            print('cognition_status_unavailable_migrate_database_first', file=sys.stderr)
            return 2
        finally:
            connection.close()
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0

    if args.command == "import-memory-seed":
        database_path = Path(args.db).expanduser()
        if not database_path.is_file():
            print("database_not_found", file=sys.stderr)
            return 2
        try:
            seed = load_memory_seed(args.file)
            connection = open_database(database_path)
            try:
                report = (
                    import_memory_seed(connection, seed, now=SystemClock().now())
                    if args.apply
                    else preview_memory_seed_import(connection, seed, now=SystemClock().now())
                )
            finally:
                connection.close()
        except SeedImportError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        except (OSError, sqlite3.Error, ValueError, TypeError):
            print("memory_seed_operation_failed", file=sys.stderr)
            return 2
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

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

    if args.command in {"backup", "restore"}:
        if not sys.stdin.isatty():
            print("interactive_terminal_required", file=sys.stderr)
            return 2
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                passphrase = getpass.getpass("备份加密口令（至少 12 个字符）：")
                if args.command == "backup":
                    confirmation = getpass.getpass("再次输入备份加密口令：")
                    if passphrase != confirmation:
                        print("passphrase_confirmation_mismatch", file=sys.stderr)
                        return 2
        except (EOFError, getpass.GetPassWarning):
            print("secure_password_prompt_unavailable", file=sys.stderr)
            return 2
        try:
            if args.command == "backup":
                result = create_encrypted_backup(args.db, args.output, passphrase=passphrase)
            else:
                result = restore_encrypted_backup(
                    args.backup,
                    args.target,
                    passphrase=passphrase,
                    newer_deletion_journal=args.deletion_journal,
                )
        except (BackupError, OSError, sqlite3.Error, ValueError) as exc:
            print(f"backup_operation_failed: {exc}", file=sys.stderr)
            return 2
        print(" ".join(f"{key}={value}" for key, value in result.items()))
        return 0

    if args.command == "restore-ack":
        confirmation = "我已检查恢复数据并确认解除隔离"
        if not sys.stdin.isatty():
            print("interactive_terminal_required", file=sys.stderr)
            return 2
        print("请确认已检查恢复数据、删除重放和出站队列；解除隔离后仅按当前配置运行。")
        if input(f"输入“{confirmation}”继续：") != confirmation:
            print("restore_quarantine_confirmation_mismatch", file=sys.stderr)
            return 2
        try:
            clear_restore_quarantine(
                args.db,
                now=SystemClock().now().isoformat(timespec="microseconds"),
            )
        except (BackupError, OSError, sqlite3.Error) as exc:
            print(f"restore_quarantine_clear_failed: {exc}", file=sys.stderr)
            return 2
        print("restore_quarantine_cleared_restart_required")
        return 0

    if args.command == "evaluate-trajectory":
        from app.evaluation.trajectory import run_30_day_trajectory

        with tempfile.TemporaryDirectory(prefix="lifeagent-t20-") as temporary_directory:
            report = run_30_day_trajectory(Path(temporary_directory) / "trajectory.db")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "PASS" else 1

    if args.command == "mock-soak":
        from app.evaluation.soak import run_mock_soak

        duration_seconds = (
            args.duration_seconds
            if args.duration_seconds is not None
            else args.duration_hours * 60 * 60
        )
        with tempfile.TemporaryDirectory(prefix="lifeagent-t18-") as temporary_directory:
            report = asyncio.run(
                run_mock_soak(
                    Path(temporary_directory) / "soak.db",
                    duration_seconds=duration_seconds,
                    interval_seconds=args.interval_seconds,
                )
            )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["status"] == "FAIL":
            return 1
        return 0

    if args.command == "weixin-login":
        from app.channels.weixin import WeixinError, login_weixin

        if not sys.stdin.isatty():
            print("interactive_terminal_required", file=sys.stderr)
            return 2

        def display_qr(value: str) -> None:
            try:
                import qrcode
                from qrcode.image.svg import SvgPathImage
            except ImportError:
                print("qrcode_dependency_missing", file=sys.stderr)
                raise
            code = qrcode.QRCode(border=1)
            code.add_data(value)
            code.make(fit=True)
            if args.qr_output:
                qr_path = Path(args.qr_output).expanduser()
                qr_path.parent.mkdir(parents=True, exist_ok=True)
                code.make_image(image_factory=SvgPathImage).save(str(qr_path))
                print("请使用微信扫描本机二维码；登录信息不会显示在终端。")
                print(f"weixin_qr_saved={qr_path.resolve()}")
            else:
                print("请使用微信扫描本机二维码；登录信息不会显示在终端。")
                code.print_ascii(out=sys.stdout, invert=True)

        def prompt_verify_code() -> str:
            return getpass.getpass("请输入微信页面显示的验证码：").strip()

        qr_path = Path(args.qr_output).expanduser() if args.qr_output else None
        try:
            asyncio.run(
                login_weixin(
                    args.credentials,
                    display_qr=display_qr,
                    prompt_verify_code=prompt_verify_code,
                )
            )
        except (WeixinError, OSError, ValueError) as exc:
            print(f"weixin_login_failed: {exc}", file=sys.stderr)
            return 2
        finally:
            if qr_path is not None:
                try:
                    qr_path.unlink(missing_ok=True)
                except OSError:
                    print("weixin_qr_cleanup_failed", file=sys.stderr)
        print("weixin_login_succeeded credentials_saved_locally=true owner_allowlist=true")
        return 0

    raise AssertionError("argparse accepted an unknown command")


if __name__ == "__main__":
    raise SystemExit(main())
