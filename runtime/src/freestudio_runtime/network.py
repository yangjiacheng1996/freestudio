"""Local runtime port selection."""

from __future__ import annotations

import os
import socket

DEFAULT_RUNTIME_PORT = 20001
PORT_SCAN_LIMIT = 100


class PortBindError(RuntimeError):
    """Raised when no free localhost port can be bound."""


def bind_available_socket(
    host: str, start_port: int = DEFAULT_RUNTIME_PORT, max_attempts: int = PORT_SCAN_LIMIT
) -> tuple[socket.socket, int]:
    """Bind and listen on the first free port starting at ``start_port``."""
    if not isinstance(start_port, int) or not (1 <= start_port <= 65535):
        raise ValueError("start_port must be within 1..65535")
    last_error: OSError | None = None
    for port in range(start_port, min(start_port + max_attempts, 65536)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
            sock.listen(128)
            return sock, port
        except OSError as exc:
            last_error = exc
            sock.close()
    raise PortBindError(
        f"无法在 {host}:{start_port}-{start_port + max_attempts - 1} 找到可用端口"
    ) from last_error
