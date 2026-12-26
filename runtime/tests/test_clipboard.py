from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance


class _FakeClipboard:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.closed = False

    def write_text(self, text: str) -> bool:
        self.texts.append(text)
        return True

    def close(self) -> None:
        self.closed = True


def _setup_runtime(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir(parents=True)
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    return app, headers


def test_local_clipboard_bridge_accepts_loopback_and_rejects_remote(tmp_path: Path) -> None:
    app, headers = _setup_runtime(tmp_path)
    fake = _FakeClipboard()
    app.state.clipboard = fake
    with TestClient(app, client=("127.0.0.1", 50123)) as client:
        result = client.post(
            "/api/v1/clipboard", headers=headers, json={"text": "复制回答测试\n第二行"}
        )
        assert result.status_code == 200, result.text
        assert result.json() == {"ok": True}
        assert fake.texts == ["复制回答测试\n第二行"]

    remote_app, remote_headers = _setup_runtime(tmp_path / "remote")
    remote_fake = _FakeClipboard()
    remote_app.state.clipboard = remote_fake
    with TestClient(remote_app, client=("192.168.1.50", 50123)) as client:
        rejected = client.post("/api/v1/clipboard", headers=remote_headers, json={"text": "nope"})
        assert rejected.status_code == 403
        assert rejected.json()["error"]["code"] == "forbidden"
        assert remote_fake.texts == []


def test_local_clipboard_bridge_reports_unavailable(tmp_path: Path) -> None:
    class _UnavailableClipboard:
        def write_text(self, _text: str) -> bool:
            return False

        def close(self) -> None:
            pass

    app, headers = _setup_runtime(tmp_path)
    app.state.clipboard = _UnavailableClipboard()
    with TestClient(app, client=("127.0.0.1", 50123)) as client:
        result = client.post("/api/v1/clipboard", headers=headers, json={"text": "nope"})
        assert result.status_code == 503
        assert result.json()["error"]["code"] == "clipboard.unavailable"
