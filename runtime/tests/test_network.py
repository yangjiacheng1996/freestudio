from __future__ import annotations

import socket
from pathlib import Path

from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.config import pointer_path, read_config_file
from freestudio_runtime.network import bind_available_socket


def test_bind_available_socket_skips_occupied_port() -> None:
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    occupied = blocker.getsockname()[1]
    try:
        bound, port = bind_available_socket("127.0.0.1", start_port=occupied)
        try:
            assert port > occupied
        finally:
            bound.close()
    finally:
        blocker.close()


def test_runtime_port_is_recorded_in_toml(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home, runtime_host="127.0.0.1", runtime_port=20003)
    with TestClient(app) as client:
        ping = client.get("/api/v1/ping")
        assert ping.status_code == 200
    data = read_config_file(home)
    assert data["runtime_host"] == "127.0.0.1"
    assert data["runtime_port"] == "20003"
    assert "instance_id" in data
    assert pointer_path(home).is_file()
