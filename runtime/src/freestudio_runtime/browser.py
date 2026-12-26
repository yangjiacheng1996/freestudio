"""Browser/network tools backed by the Electron Chromium BrowserBridge."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

import httpx
from freechain.tools import Tool, ToolException, tool

BRIDGE_URL_ENV = "FREESTUDIO_BRIDGE_URL"
BRIDGE_TOKEN_ENV = "FREESTUDIO_BRIDGE_TOKEN"


def _bridge_call(action: str, params: dict[str, Any] | None = None) -> Any:
    bridge_url = os.environ.get(BRIDGE_URL_ENV, "").strip()
    bridge_token = os.environ.get(BRIDGE_TOKEN_ENV, "").strip()
    if not bridge_url or not bridge_token:
        raise ToolException("浏览器能力不可用：未检测到 Electron BrowserBridge（请在桌面端运行）")
    try:
        response = httpx.post(
            f"{bridge_url.rstrip('/')}/command",
            json={"action": action, "params": params or {}},
            headers={"Authorization": f"Bearer {bridge_token}"},
            timeout=90.0,
        )
    except httpx.HTTPError as exc:
        raise ToolException(f"浏览器桥接请求失败: {type(exc).__name__}") from exc
    try:
        payload = response.json()
    except ValueError as exc:
        raise ToolException(f"浏览器桥接返回非法响应 (HTTP {response.status_code})") from exc
    if response.status_code >= 400 or not payload.get("ok"):
        message = payload.get("error") or payload.get("message") or "未知错误"
        raise ToolException(f"浏览器操作失败: {message}")
    return payload.get("result")


def _as_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def make_browser_tools(workspace: Path) -> list[Tool]:
    """Create the per-agent browser/web tool set."""

    workspace_root = workspace.resolve()

    @tool
    def browser_open(url: str) -> str:
        """Open an HTTP(S) URL in the visible agent Chromium browser window."""
        result = _bridge_call("open", {"url": url})
        return _as_json(result)

    @tool
    def browser_snapshot() -> str:
        """Read current page title, URL, visible text and interactive elements."""
        result = _bridge_call("snapshot")
        return _as_json(result)

    @tool
    def browser_click(selector: str) -> str:
        """Click an element by CSS selector (use selectors from browser_snapshot)."""
        result = _bridge_call("click", {"selector": selector})
        return _as_json(result)

    @tool
    def browser_type(selector: str, text: str, submit: bool = False) -> str:
        """Type text into an input/textarea element by CSS selector."""
        result = _bridge_call("type", {"selector": selector, "text": text, "submit": submit})
        return _as_json(result)

    @tool
    def browser_scroll(delta_y: int = 600) -> str:
        """Scroll the current page vertically by delta_y pixels."""
        result = _bridge_call("scroll", {"delta_y": delta_y})
        return _as_json(result)

    @tool
    def browser_screenshot(path: str = "browser_screenshot.png") -> str:
        """Capture a PNG screenshot of the current page into the workspace."""
        result = _bridge_call("screenshot")
        if not isinstance(result, dict) or not isinstance(result.get("png_base64"), str):
            raise ToolException("截图响应缺少图像数据")
        target = (workspace_root / path).resolve()
        try:
            target.relative_to(workspace_root)
        except ValueError as exc:
            raise ToolException("截图路径必须位于工作区内") from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(result["png_base64"]))
        return f"截图已保存到 {target.relative_to(workspace_root).as_posix()}"

    @tool
    def web_fetch(url: str) -> str:
        """Fetch an HTTP(S) page with Chromium and return readable content."""
        result = _bridge_call("fetch", {"url": url})
        if isinstance(result, dict):
            result = {
                "url": result.get("url"),
                "title": result.get("title"),
                "text": str(result.get("text", ""))[:12000],
            }
        return _as_json(result)

    @tool
    def web_search(query: str) -> str:
        """Run a web search through Chromium and return readable results."""
        result = _bridge_call("search", {"query": query})
        if isinstance(result, dict):
            result = {
                "url": result.get("url"),
                "title": result.get("title"),
                "text": str(result.get("text", ""))[:12000],
            }
        return _as_json(result)

    return [
        browser_open,
        browser_snapshot,
        browser_click,
        browser_type,
        browser_scroll,
        browser_screenshot,
        web_fetch,
        web_search,
    ]
