from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import tomllib
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import uvicorn

from . import LOCKED_FREECHAIN_VERSION, __version__
from .app import create_app
from .config import StorageConfigError, ensure_storage, pointer_path
from .credential_audit import audit_credentials
from .credentials import CredentialCipher, CredentialError
from .errors import ApiError
from .instance import load_or_create_instance
from .log_security import SecretRedactingFilter
from .network import DEFAULT_RUNTIME_PORT, bind_available_socket
from .providers import ProviderService
from .schemas import ProviderUpdate
from .storage_lifecycle import StorageLifecycle

RESTART_FILE_ENV = "FREESTUDIO_RESTART_FILE"
RESTART_DELAY_SECONDS = 0.75
RESTART_GRACE_SECONDS = 5.0


def _configure_file_logging(
    logs_dir: Path, *, max_bytes: int = 2 * 1024 * 1024, backup_count: int = 3
) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = (logs_dir / "runtime.log").resolve()
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    handler: RotatingFileHandler | None = None
    for existing in root.handlers:
        if isinstance(existing, RotatingFileHandler) and Path(existing.baseFilename) == log_path:
            handler = existing
            break
    if handler is None:
        handler = RotatingFileHandler(
            log_path,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(handler)
    handler.maxBytes = max_bytes
    handler.backupCount = backup_count
    for existing in root.handlers:
        if not any(isinstance(item, SecretRedactingFilter) for item in existing.filters):
            existing.addFilter(SecretRedactingFilter())


def _read_runtime_port(home: Path, fallback: int) -> int:
    """Read the port persisted by the child without exposing instance credentials."""
    try:
        data = tomllib.loads(pointer_path(home).read_text(encoding="utf-8"))
        port = int(data.get("runtime_port", fallback))
    except (OSError, TypeError, ValueError, tomllib.TOMLDecodeError):
        return fallback
    return port if 1 <= port <= 65535 else fallback


def _child_command(
    args: argparse.Namespace, port: int, include_storage_override: bool
) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "freestudio_runtime",
        "serve",
        "--host",
        args.host,
        "--port",
        str(port),
        "--child",
    ]
    # A restart must follow the updated pointer. Reusing the original override
    # would incorrectly load the storage directory that was just moved away.
    if include_storage_override and args.storage_dir is not None:
        command.extend(["--storage-dir", str(args.storage_dir)])
    return command


def _stop_child(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def _serve_child(args: argparse.Namespace, restart_file: Path | None) -> int:
    sock, bound_port = bind_available_socket(args.host, args.port)
    if bound_port != args.port:
        print(f"port {args.port} is busy, using {bound_port}", file=sys.stderr)
    server: uvicorn.Server | None = None
    restart_requested = False

    def request_restart() -> None:
        nonlocal restart_requested
        if restart_file is None or restart_requested:
            return
        try:
            restart_file.write_text('{"restart": true}\n', encoding="utf-8")
            os.chmod(restart_file, 0o600)
        except OSError as exc:
            raise RuntimeError(f"无法记录 runtime 重启请求: {exc}") from exc
        restart_requested = True

        def shutdown() -> None:
            if server is not None:
                server.should_exit = True

        def force_shutdown() -> None:
            if server is not None:
                server.force_exit = True

        # Let the migration response reach the browser before closing the
        # listening socket. If SSE or another long-lived connection prevents
        # graceful shutdown, force exit after a bounded grace period.
        timer = threading.Timer(RESTART_DELAY_SECONDS, shutdown)
        timer.daemon = True
        timer.start()
        force_timer = threading.Timer(RESTART_DELAY_SECONDS + RESTART_GRACE_SECONDS, force_shutdown)
        force_timer.daemon = True
        force_timer.start()

    try:
        bridge_host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
        app = create_app(
            storage_root=args.storage_dir,
            runtime_host=args.host,
            runtime_port=bound_port,
            browser_bridge_url=f"http://{bridge_host}:{bound_port}",
            on_storage_migrated=request_restart if restart_file is not None else None,
        )
        _configure_file_logging(
            app.state.storage_paths.logs,
            max_bytes=app.state.cleanup.config.log_max_bytes,
            backup_count=app.state.cleanup.config.log_backup_count,
        )
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=args.host,
                port=bound_port,
                log_level="info",
                timeout_graceful_shutdown=int(RESTART_GRACE_SECONDS),
            )
        )
        server.run(sockets=[sock])
    finally:
        sock.close()
    return 0


def _serve_supervised(args: argparse.Namespace) -> int:
    """Keep a parent process alive while replacing the runtime child after migration."""
    home = Path.home().expanduser()
    restart_file = home / f".freestudio-restart-{uuid.uuid4().hex}.json"
    env = os.environ.copy()
    env[RESTART_FILE_ENV] = str(restart_file)
    port = args.port
    include_storage_override = True
    child: subprocess.Popen[bytes] | None = None

    def stop_child() -> None:
        if child is not None:
            _stop_child(child)

    def handle_signal(signum: int, _frame: Any) -> None:
        stop_child()
        raise SystemExit(128 + signum)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, handle_signal)
        except (OSError, ValueError):
            # Some embedded Windows hosts do not support signal handlers.
            pass

    try:
        while True:
            child = subprocess.Popen(
                _child_command(args, port, include_storage_override),
                env=env,
            )
            include_storage_override = False
            while True:
                try:
                    returncode = child.wait(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if not restart_file.exists():
                return returncode
            try:
                restart_file.unlink()
            except FileNotFoundError:
                pass
            port = _read_runtime_port(home, port)
    finally:
        stop_child()
        try:
            restart_file.unlink()
        except OSError:
            pass


def _run_auth(args: argparse.Namespace) -> int:
    """Manage credentials without ever printing their plaintext values."""
    db = None
    try:
        home = Path.home().expanduser()
        paths = ensure_storage(home)
        identity = load_or_create_instance(home)
        lifecycle = StorageLifecycle(paths, instance_id=identity.instance_id)
        db = lifecycle.open_database()
        cipher = CredentialCipher(identity.token)
        if cipher.warning:
            print(cipher.warning, file=sys.stderr)
        providers = ProviderService(db, cipher)

        if args.auth_command == "add":
            if args.api_key is not None and args.stdin:
                print("auth add: 请二选一使用 --api-key 或 --stdin", file=sys.stderr)
                return 2
            api_key = args.api_key
            if api_key is None:
                api_key = sys.stdin.read().strip() if args.stdin else getpass.getpass("API Key: ")
            if not api_key:
                print("auth add: 凭据不能为空", file=sys.stderr)
                return 2
            if args.api_key is not None:
                print("auth add: 建议改用 --stdin 或交互提示，避免 shell 历史记录", file=sys.stderr)
            providers.update_provider(args.provider, ProviderUpdate(api_key=api_key))
            result = {"ok": True, "providerId": args.provider, "storageMode": cipher.storage_mode}
            if args.json:
                print(json.dumps(result, ensure_ascii=False))
            else:
                print(f"已加密保存凭据：{args.provider}（{cipher.storage_mode}）")
            return 0

        if args.auth_command == "list":
            result = [
                {"id": item.id, "name": item.name, "hasCredential": item.has_credential}
                for item in providers.list_providers()
            ]
            if args.json:
                print(json.dumps(result, ensure_ascii=False))
            else:
                for item in result:
                    state = "已保存" if item["hasCredential"] else "未配置"
                    print(f"{item['id']}  {item['name']}  {state}")
            return 0

        if args.auth_command == "remove":
            providers.remove_credential(args.provider)
            result = {"ok": True, "providerId": args.provider, "removed": True}
            if args.json:
                print(json.dumps(result, ensure_ascii=False))
            else:
                print(f"已移除凭据：{args.provider}")
            return 0

        if args.auth_command == "status":
            result = audit_credentials(db, paths, cipher)
            if args.json:
                print(json.dumps(result, ensure_ascii=False))
            else:
                print(f"存储模式：{result['mode']}")
                if result["warning"]:
                    print(result["warning"])
                print(
                    f"加密记录：{result['credentials']}；旧密文：{result['legacyEncrypted']}；"
                    f"潜在明文请求头：{result['plaintextHeaders']}；潜在明文文件：{result['plaintextFiles']}"
                )
            return 0
        return 2
    except (ApiError, CredentialError, StorageConfigError, OSError) as exc:
        print(f"auth failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if db is not None:
            db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="freestudio")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="start the local runtime HTTP server")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument(
        "--port",
        type=int,
        default=DEFAULT_RUNTIME_PORT,
        help="starting port; increments until a free port is found",
    )
    serve.add_argument("--storage-dir", type=Path, default=None)
    serve.add_argument("--child", action="store_true", help=argparse.SUPPRESS)

    auth = sub.add_parser("auth", help="manage encrypted credentials")
    auth_sub = auth.add_subparsers(dest="auth_command")
    auth_add = auth_sub.add_parser("add", help="add or replace a provider API key")
    auth_add.add_argument("--provider", required=True)
    auth_add.add_argument("--api-key", default=None)
    auth_add.add_argument("--stdin", action="store_true")
    auth_add.add_argument("--json", action="store_true")
    auth_list = auth_sub.add_parser("list", help="list providers without secrets")
    auth_list.add_argument("--json", action="store_true")
    auth_remove = auth_sub.add_parser("remove", help="remove a provider API key")
    auth_remove.add_argument("--provider", required=True)
    auth_remove.add_argument("--json", action="store_true")
    auth_status = auth_sub.add_parser("status", help="audit credential storage")
    auth_status.add_argument("--json", action="store_true")

    sub.add_parser("info", help="show runtime storage and instance info")

    args = parser.parse_args(argv)
    if args.command == "info":
        home = Path.home()
        paths = ensure_storage(home)
        identity = load_or_create_instance(home)
        print(f"freestudio-runtime {__version__} (freechain {LOCKED_FREECHAIN_VERSION})")
        print(f"instance_id: {identity.instance_id}")
        print(f"storage_dir: {paths.root}")
        print(f"pointer_file: {pointer_path(home)}")
        return 0
    if args.command == "auth":
        return _run_auth(args)
    if args.command == "serve":
        if args.child:
            restart_file = (
                Path(os.environ[RESTART_FILE_ENV]).expanduser()
                if os.environ.get(RESTART_FILE_ENV)
                else None
            )
            return _serve_child(args, restart_file)
        return _serve_supervised(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
