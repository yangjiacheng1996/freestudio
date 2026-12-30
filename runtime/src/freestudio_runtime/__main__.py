from __future__ import annotations

import argparse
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
from .config import ensure_storage, pointer_path
from .instance import load_or_create_instance
from .log_security import SecretRedactingFilter
from .network import DEFAULT_RUNTIME_PORT, bind_available_socket

RESTART_FILE_ENV = "FREESTUDIO_RESTART_FILE"
RESTART_DELAY_SECONDS = 0.75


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

        # Let the migration response reach the browser before closing the
        # listening socket. The supervisor waits for this process to exit.
        timer = threading.Timer(RESTART_DELAY_SECONDS, shutdown)
        timer.daemon = True
        timer.start()

    try:
        app = create_app(
            storage_root=args.storage_dir,
            runtime_host=args.host,
            runtime_port=bound_port,
            on_storage_migrated=request_restart if restart_file is not None else None,
        )
        _configure_file_logging(
            app.state.storage_paths.logs,
            max_bytes=app.state.cleanup.config.log_max_bytes,
            backup_count=app.state.cleanup.config.log_backup_count,
        )
        server = uvicorn.Server(
            uvicorn.Config(app, host=args.host, port=bound_port, log_level="info")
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="freestudio-runtime")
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
