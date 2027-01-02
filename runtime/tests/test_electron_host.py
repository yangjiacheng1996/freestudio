from __future__ import annotations

import sys
import textwrap
from pathlib import Path

from freestudio_runtime.electron_host import ElectronBrowserHost


def test_electron_host_automatically_starts_calls_and_closes(tmp_path: Path) -> None:
    script = tmp_path / "fake_electron_host.py"
    script.write_text(
        textwrap.dedent(
            """
            import json
            import os
            import socketserver
            from http.server import BaseHTTPRequestHandler, HTTPServer
            from pathlib import Path

            class FastHTTPServer(HTTPServer):
                def server_bind(self):
                    socketserver.TCPServer.server_bind(self)
                    self.server_name = "127.0.0.1"
                    self.server_port = self.server_address[1]

            class Handler(BaseHTTPRequestHandler):
                def do_POST(self):
                    length = int(self.headers.get("Content-Length", "0"))
                    payload = json.loads(self.rfile.read(length))
                    body = json.dumps({
                        "ok": True,
                        "result": {
                            "action": payload["action"],
                            "sessionId": payload["params"]["sessionId"],
                        },
                    }).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *args):
                    pass

            server = FastHTTPServer(("127.0.0.1", 0), Handler)
            Path(os.environ["FREESTUDIO_BROWSER_HOST_READY"]).write_text(
                json.dumps({"port": server.server_address[1]}), encoding="utf-8"
            )
            server.serve_forever()
            """
        ),
        encoding="utf-8",
    )
    host = ElectronBrowserHost(
        tmp_path,
        electron_bin=sys.executable,
        entry=str(script),
        startup_timeout_seconds=10,
    )
    try:
        result = host.call("open", {"url": "http://127.0.0.1:5173"}, session_id="ses_a")
        assert result["action"] == "open"
        assert result["sessionId"] == "ses_a"
        port = host._port
        host.ensure_started()
        assert host._port == port
    finally:
        host.close()
    assert host._process is None


def test_explicit_packaged_electron_binary_and_helper_entry(tmp_path: Path) -> None:
    binary = tmp_path / "freestudio"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    entry = tmp_path / "resources" / "browser-host" / "browser_host_main.js"
    entry.parent.mkdir(parents=True)
    entry.write_text("console.log('helper')\n", encoding="utf-8")
    host = ElectronBrowserHost(
        tmp_path / "tmp",
        electron_bin=str(binary),
        entry=str(entry),
    )
    assert host._command() == (str(binary), str(entry))
