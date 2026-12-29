from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

from . import LOCKED_FREECHAIN_VERSION, __version__
from .app import create_app
from .config import ensure_storage, pointer_path
from .instance import load_or_create_instance
from .network import DEFAULT_RUNTIME_PORT, bind_available_socket


def _configure_file_logging(logs_dir: Path) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = (logs_dir / "runtime.log").resolve()
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for handler in root.handlers:
        if isinstance(handler, RotatingFileHandler) and Path(handler.baseFilename) == log_path:
            return
    handler = RotatingFileHandler(
        log_path,
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)


def main(argv: list[str] | None = None) -> None:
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
        return
    if args.command == "serve":
        sock, bound_port = bind_available_socket(args.host, args.port)
        if bound_port != args.port:
            print(f"port {args.port} is busy, using {bound_port}", file=sys.stderr)
        try:
            bridge_host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
            app = create_app(
                storage_root=args.storage_dir,
                runtime_host=args.host,
                runtime_port=bound_port,
                browser_bridge_url=f"http://{bridge_host}:{bound_port}",
            )
            _configure_file_logging(app.state.storage_paths.logs)
            server = uvicorn.Server(
                uvicorn.Config(app, host=args.host, port=bound_port, log_level="info")
            )
            server.run(sockets=[sock])
        finally:
            sock.close()
        return
    parser.print_help()
    sys.exit(2)


if __name__ == "__main__":
    main()
