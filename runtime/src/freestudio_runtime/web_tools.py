"""Direct HTTP web_fetch and configurable web_search providers.

The implementation uses only the Python standard library and reuses freestudio's
credential cipher for search provider API keys.
"""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Literal

from freechain.tools import Tool, ToolException, tool

from .config import StoragePaths
from .credentials import CredentialCipher, CredentialError

WEB_CONFIG_FILENAME = "web.json"
WEB_CONFIG_SCHEMA_VERSION = 1
_ENCRYPTED_PREFIX = "enc:"
_MASK = "***"
DEFAULT_FETCH_TIMEOUT = 20.0
DEFAULT_FETCH_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_FETCH_MAX_CHARS = 20_000
DEFAULT_SEARCH_TIMEOUT = 15.0
DEFAULT_SEARCH_MAX_RESULTS = 5
DEFAULT_SEARCH_RATE_LIMIT = 30
WEB_SEARCH_PROVIDERS: tuple[str, ...] = ("duckduckgo", "brave", "tavily", "searxng")

DEFAULT_WEB_CONFIG: dict[str, Any] = {
    "schemaVersion": WEB_CONFIG_SCHEMA_VERSION,
    "web_search_enabled": True,
    "search_provider": "duckduckgo",
    "search_base_url": "",
    "search_timeout_seconds": DEFAULT_SEARCH_TIMEOUT,
    "search_max_results": DEFAULT_SEARCH_MAX_RESULTS,
    "search_rate_limit_per_minute": DEFAULT_SEARCH_RATE_LIMIT,
    "fetch_timeout_seconds": DEFAULT_FETCH_TIMEOUT,
    "fetch_max_bytes": DEFAULT_FETCH_MAX_BYTES,
    "fetch_max_chars": DEFAULT_FETCH_MAX_CHARS,
}


class _ReadableHTMLParser(HTMLParser):
    """Small HTML -> readable markdown/text converter with no third-party deps."""

    _BLOCK_TAGS = {
        "p",
        "div",
        "section",
        "article",
        "header",
        "footer",
        "main",
        "aside",
        "nav",
        "table",
        "tr",
        "blockquote",
        "pre",
        "ul",
        "ol",
        "form",
    }
    _SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "canvas"}

    def __init__(self, *, markdown: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.markdown = markdown
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False
        self._href_stack: list[str | None] = []
        self._list_stack: list[tuple[str, int]] = []
        self._pre_depth = 0
        self._bold_depth = 0
        self._italic_depth = 0
        self._link_text_start: int | None = None

    def _append_newline(self) -> None:
        if self.parts and not self.parts[-1].endswith("\n"):
            self.parts.append("\n")
        if (
            self.markdown
            and len(self.parts) >= 2
            and self.parts[-1] == "\n"
            and self.parts[-2] == "\n"
        ):
            return

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {key.lower(): (value or "") for key, value in attrs}
        if tag == "title":
            self._in_title = True
            return
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._append_newline()
            if self.markdown:
                self.parts.append(f"\n{'#' * int(tag[1])} ")
        elif tag in self._BLOCK_TAGS:
            self._append_newline()
        elif tag == "br":
            self.parts.append("\n")
        elif tag == "li":
            self._append_newline()
            if self._list_stack:
                kind, index = self._list_stack[-1]
                self._list_stack[-1] = (kind, index + 1)
                prefix = f"{index}. " if kind == "ol" else "- "
            else:
                prefix = "- "
            self.parts.append(prefix)
        elif tag in {"ul", "ol"}:
            self._append_newline()
            self._list_stack.append((tag, 0))
        elif tag == "a":
            self._href_stack.append(attr_map.get("href") or None)
            self._link_text_start = len(self.parts)
            if self.markdown and self._href_stack[-1]:
                self.parts.append("[")
        elif tag == "img":
            alt = attr_map.get("alt", "").strip()
            src = attr_map.get("src", "").strip()
            if alt or src:
                self.parts.append(f"![{alt}]({src})" if self.markdown else f" {alt} ")
        elif tag in {"strong", "b"} and self.markdown:
            self.parts.append("**")
            self._bold_depth += 1
        elif tag in {"em", "i"} and self.markdown:
            self.parts.append("*")
            self._italic_depth += 1
        elif tag in {"code", "tt"} and self.markdown:
            self.parts.append("`")
        elif tag == "pre":
            self._append_newline()
            self.parts.append("\n```\n")
            self._pre_depth += 1
        elif tag in {"td", "th"}:
            self.parts.append(" | ")
        elif tag == "hr":
            self._append_newline()
            if self.markdown:
                self.parts.append("\n---\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
            return
        if tag in self._SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} or tag in self._BLOCK_TAGS:
            self._append_newline()
        elif tag in {"ul", "ol"}:
            if self._list_stack:
                self._list_stack.pop()
            self._append_newline()
        elif tag == "a":
            href = self._href_stack.pop() if self._href_stack else None
            if self.markdown and href:
                self.parts.append(f"]({href})")
            self._link_text_start = None
        elif tag in {"strong", "b"} and self.markdown:
            if self._bold_depth:
                self._bold_depth -= 1
                self.parts.append("**")
        elif tag in {"em", "i"} and self.markdown:
            if self._italic_depth:
                self._italic_depth -= 1
                self.parts.append("*")
        elif tag in {"code", "tt"} and self.markdown:
            self.parts.append("`")
        elif tag == "pre":
            self._pre_depth = max(0, self._pre_depth - 1)
            self.parts.append("\n```\n")
        elif tag in {"td", "th"}:
            self.parts.append(" ")
        elif tag == "tr":
            self._append_newline()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._skip_depth:
            return
        if self._pre_depth:
            self.parts.append(data)
            return
        text = re.sub(r"\s+", " ", data)
        if not text.strip():
            if self.parts and self.parts[-1].endswith(" "):
                return
            self.parts.append(" ")
            return
        self.parts.append(text)

    def result(self) -> tuple[str, str]:
        title = re.sub(r"\s+", " ", "".join(self.title_parts)).strip()
        raw = "".join(self.parts)
        if not self.markdown:
            text = raw.replace("\r", "")
            lines = [line.strip() for line in text.splitlines()]
            cleaned: list[str] = []
            for line in lines:
                if line:
                    cleaned.append(line)
                elif cleaned and cleaned[-1] != "":
                    cleaned.append("")
            text = "\n".join(cleaned).strip()
            while "\n\n\n" in text:
                text = text.replace("\n\n\n", "\n\n")
            return title, text
        # Clean markdown output: collapse excessive spaces per line, keep code blocks.
        in_code = False
        lines: list[str] = []
        for raw_line in raw.replace("\r", "").splitlines():
            if raw_line.strip().startswith("```"):
                in_code = not in_code
                lines.append(raw_line.strip())
                continue
            if in_code:
                lines.append(raw_line)
                continue
            line = re.sub(r"[ \t]+", " ", raw_line).strip()
            if line:
                line = re.sub(r"^#\s*#", "#", line)
                lines.append(line)
            elif lines and lines[-1] != "":
                lines.append("")
        text = "\n".join(lines).strip()
        text = re.sub(r"\n{3,}", "\n\n", text)
        return title, text


def html_to_readable(html: str, *, markdown: bool) -> tuple[str, str]:
    parser = _ReadableHTMLParser(markdown=markdown)
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001
        return "", re.sub(r"<[^>]+>", " ", html)
    return parser.result()


def _decrypt_key(cipher: CredentialCipher, value: Any) -> str:
    if not isinstance(value, str) or not value:
        return ""
    if value.startswith(_ENCRYPTED_PREFIX):
        try:
            return cipher.decrypt(value[len(_ENCRYPTED_PREFIX) :].encode("ascii"))
        except (CredentialError, ValueError):
            return ""
    return value


def _encrypt_key(cipher: CredentialCipher, value: str) -> str:
    if not value:
        return ""
    if value.startswith(_ENCRYPTED_PREFIX):
        return value
    return _ENCRYPTED_PREFIX + cipher.encrypt(value).decode("ascii")


def _clamp_float(value: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


class WebSettingsService:
    """Persist non-secret web settings and encrypted search provider credentials."""

    def __init__(self, paths: StoragePaths, cipher: CredentialCipher) -> None:
        self.paths = paths
        self.cipher = cipher
        self.config_path = paths.config / WEB_CONFIG_FILENAME
        self._lock = threading.RLock()
        self._search_calls: deque[float] = deque()
        self._ensure_file()

    def _ensure_file(self) -> None:
        if self.config_path.exists():
            return
        self.paths.config.mkdir(parents=True, exist_ok=True)
        self._write_config(copy.deepcopy(DEFAULT_WEB_CONFIG))

    def _read_config(self) -> dict[str, Any]:
        if not self.config_path.exists():
            return copy.deepcopy(DEFAULT_WEB_CONFIG)
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return copy.deepcopy(DEFAULT_WEB_CONFIG)
        if not isinstance(data, dict):
            return copy.deepcopy(DEFAULT_WEB_CONFIG)
        result = copy.deepcopy(DEFAULT_WEB_CONFIG)
        result.update(
            {key: value for key, value in data.items() if key in result or key == "api_key"}
        )
        result["schemaVersion"] = WEB_CONFIG_SCHEMA_VERSION
        return result

    def _write_config(self, data: dict[str, Any]) -> None:
        self.paths.config.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self.paths.config), prefix=".web-", suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            os.chmod(tmp_path, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
            os.replace(tmp_path, self.config_path)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise

    def public(self) -> dict[str, Any]:
        with self._lock:
            data = self._read_config()
        return {
            "schemaVersion": WEB_CONFIG_SCHEMA_VERSION,
            "web_search_enabled": bool(data.get("web_search_enabled", True)),
            "search_provider": str(data.get("search_provider") or "duckduckgo"),
            "search_base_url": str(data.get("search_base_url") or ""),
            "search_timeout_seconds": float(
                data.get("search_timeout_seconds", DEFAULT_SEARCH_TIMEOUT)
            ),
            "search_max_results": int(data.get("search_max_results", DEFAULT_SEARCH_MAX_RESULTS)),
            "search_rate_limit_per_minute": int(
                data.get("search_rate_limit_per_minute", DEFAULT_SEARCH_RATE_LIMIT)
            ),
            "fetch_timeout_seconds": float(
                data.get("fetch_timeout_seconds", DEFAULT_FETCH_TIMEOUT)
            ),
            "fetch_max_bytes": int(data.get("fetch_max_bytes", DEFAULT_FETCH_MAX_BYTES)),
            "fetch_max_chars": int(data.get("fetch_max_chars", DEFAULT_FETCH_MAX_CHARS)),
            "has_search_api_key": bool(_decrypt_key(self.cipher, data.get("api_key"))),
        }

    def runtime_config(self) -> dict[str, Any]:
        with self._lock:
            data = self._read_config()
        public = self.public()
        public["api_key"] = _decrypt_key(self.cipher, data.get("api_key"))
        return public

    def update(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            current = self._read_config()
            next_data = dict(current)
            if "web_search_enabled" in payload and payload["web_search_enabled"] is not None:
                next_data["web_search_enabled"] = bool(payload["web_search_enabled"])
            if "search_provider" in payload and payload["search_provider"] is not None:
                provider = str(payload["search_provider"]).strip().lower()
                if provider not in WEB_SEARCH_PROVIDERS:
                    raise ValueError(f"不支持的搜索 provider: {provider}")
                next_data["search_provider"] = provider
            if "search_base_url" in payload and payload["search_base_url"] is not None:
                base_url = str(payload["search_base_url"]).strip().rstrip("/")
                if base_url and not base_url.startswith(("http://", "https://")):
                    raise ValueError("搜索 Base URL 必须以 http:// 或 https:// 开头")
                next_data["search_base_url"] = base_url
            if (
                "search_timeout_seconds" in payload
                and payload["search_timeout_seconds"] is not None
            ):
                next_data["search_timeout_seconds"] = _clamp_float(
                    payload["search_timeout_seconds"], DEFAULT_SEARCH_TIMEOUT, 1.0, 120.0
                )
            if "search_max_results" in payload and payload["search_max_results"] is not None:
                next_data["search_max_results"] = _clamp_int(
                    payload["search_max_results"], DEFAULT_SEARCH_MAX_RESULTS, 1, 20
                )
            if (
                "search_rate_limit_per_minute" in payload
                and payload["search_rate_limit_per_minute"] is not None
            ):
                next_data["search_rate_limit_per_minute"] = _clamp_int(
                    payload["search_rate_limit_per_minute"], DEFAULT_SEARCH_RATE_LIMIT, 1, 300
                )
            if "fetch_timeout_seconds" in payload and payload["fetch_timeout_seconds"] is not None:
                next_data["fetch_timeout_seconds"] = _clamp_float(
                    payload["fetch_timeout_seconds"], DEFAULT_FETCH_TIMEOUT, 1.0, 120.0
                )
            if "fetch_max_bytes" in payload and payload["fetch_max_bytes"] is not None:
                next_data["fetch_max_bytes"] = _clamp_int(
                    payload["fetch_max_bytes"], DEFAULT_FETCH_MAX_BYTES, 1024, 20 * 1024 * 1024
                )
            if "fetch_max_chars" in payload and payload["fetch_max_chars"] is not None:
                next_data["fetch_max_chars"] = _clamp_int(
                    payload["fetch_max_chars"], DEFAULT_FETCH_MAX_CHARS, 1000, 100_000
                )
            if "api_key" in payload and payload["api_key"] is not None:
                raw = str(payload["api_key"])
                if raw == _MASK:
                    pass
                elif raw == "":
                    next_data.pop("api_key", None)
                else:
                    next_data["api_key"] = _encrypt_key(self.cipher, raw)
            next_data["schemaVersion"] = WEB_CONFIG_SCHEMA_VERSION
            self._write_config(next_data)
        return self.public()

    def acquire_search_slot(self) -> None:
        config = self.runtime_config()
        limit = int(config.get("search_rate_limit_per_minute", DEFAULT_SEARCH_RATE_LIMIT))
        now = time.monotonic()
        with self._lock:
            while self._search_calls and now - self._search_calls[0] > 60.0:
                self._search_calls.popleft()
            if len(self._search_calls) >= limit:
                wait = max(0.0, 60.0 - (now - self._search_calls[0]))
                raise ToolException(
                    f"web_search rate limit exceeded ({limit}/minute); retry in {wait:.1f}s"
                )
            self._search_calls.append(now)


def _http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 20.0,
    max_bytes: int = 5 * 1024 * 1024,
) -> tuple[bytes, dict[str, str], int, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ToolException("only http(s) URLs are supported")
    request_headers = {
        "User-Agent": "Mozilla/5.0 (compatible; freestudio/0.2; +https://github.com/freestudio)",
        "Accept": "*/*",
    }
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, data=body, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=min(timeout, 120.0)) as response:  # noqa: S310
            status = int(getattr(response, "status", 200) or 200)
            response_headers = {key.lower(): value for key, value in response.headers.items()}
            raw = response.read(max_bytes + 1)
            return raw, response_headers, status, response.geturl()
    except urllib.error.HTTPError as exc:
        raise ToolException(f"HTTP {exc.code} fetching {url}") from exc
    except urllib.error.URLError as exc:
        raise ToolException(f"failed to fetch {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ToolException(f"request timed out fetching {url}") from exc
    except OSError as exc:
        raise ToolException(f"request failed fetching {url}: {type(exc).__name__}") from exc


def _decode_body(raw: bytes, headers: dict[str, str]) -> str:
    content_type = headers.get("content-type", "")
    charset = ""
    match = re.search(r"charset=([^\s;]+)", content_type, re.IGNORECASE)
    if match:
        charset = match.group(1).strip("\"'")
    for encoding in (charset, "utf-8", "gb18030", "latin-1"):
        if not encoding:
            continue
        try:
            return raw.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_duckduckgo(html: str, max_results: int) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    # Result anchors look like <a rel="nofollow" class="result__a" href="...">Title</a>
    anchor_re = re.compile(
        r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        re.IGNORECASE | re.DOTALL,
    )
    snippet_re = re.compile(
        r'<a[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL
    )
    snippets = [re.sub(r"<[^>]+>", "", item) for item in snippet_re.findall(html)]

    def clean(text: str) -> str:
        text = re.sub(r"<[^>]+>", "", text)
        return re.sub(r"\s+", " ", text).strip()

    for index, match in enumerate(anchor_re.finditer(html)):
        if len(results) >= max_results:
            break
        href = match.group(1).replace("&amp;", "&")
        title = clean(match.group(2))
        # DuckDuckGo wraps some links in /l/?uddg=<encoded>.
        urllib_q = urllib.parse.urlparse(href)
        if "uddg" in urllib.parse.parse_qs(urllib_q.query):
            target = urllib.parse.parse_qs(urllib_q.query).get("uddg", [""])[0]
            if target:
                href = target
        results.append(
            {
                "title": title,
                "url": href,
                "snippet": clean(snippets[index]) if index < len(snippets) else "",
            }
        )
    return results


def _search_duckduckgo(query: str, config: dict[str, Any]) -> list[dict[str, str]]:
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
    raw, headers, _status, _final = _http_request(
        url, timeout=float(config.get("search_timeout_seconds", DEFAULT_SEARCH_TIMEOUT))
    )
    return _parse_duckduckgo(_decode_body(raw, headers), int(config["search_max_results"]))


def _search_brave(query: str, config: dict[str, Any]) -> list[dict[str, str]]:
    api_key = str(config.get("api_key") or "")
    if not api_key:
        raise ToolException("Brave Search provider requires an API key in web settings")
    max_results = int(config["search_max_results"])
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(
        {"q": query, "count": max_results}
    )
    raw, _headers, _status, _final = _http_request(
        url,
        headers={"Accept": "application/json", "X-Subscription-Token": api_key},
        timeout=float(config.get("search_timeout_seconds", DEFAULT_SEARCH_TIMEOUT)),
    )
    payload = json.loads(raw.decode("utf-8", errors="replace"))
    items = (payload.get("web") or {}).get("results") or []
    results: list[dict[str, str]] = []
    for item in items[:max_results]:
        if not isinstance(item, dict):
            continue
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": str(item.get("description") or ""),
            }
        )
    return results


def _search_tavily(query: str, config: dict[str, Any]) -> list[dict[str, str]]:
    api_key = str(config.get("api_key") or "")
    if not api_key:
        raise ToolException("Tavily Search provider requires an API key in web settings")
    max_results = int(config["search_max_results"])
    base_url = str(config.get("search_base_url") or "https://api.tavily.com").rstrip("/")
    endpoint = base_url if base_url.endswith("/search") else f"{base_url}/search"
    payload = json.dumps(
        {"api_key": api_key, "query": query, "max_results": max_results, "search_depth": "basic"},
        ensure_ascii=False,
    ).encode("utf-8")
    raw, _headers, _status, _final = _http_request(
        endpoint,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        body=payload,
        timeout=float(config.get("search_timeout_seconds", DEFAULT_SEARCH_TIMEOUT)),
    )
    data = json.loads(raw.decode("utf-8", errors="replace"))
    results: list[dict[str, str]] = []
    for item in (data.get("results") or [])[:max_results]:
        if not isinstance(item, dict):
            continue
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": str(item.get("content") or ""),
            }
        )
    return results


def _search_searxng(query: str, config: dict[str, Any]) -> list[dict[str, str]]:
    base_url = str(config.get("search_base_url") or "").rstrip("/")
    if not base_url:
        raise ToolException("SearxNG provider requires a Base URL in web settings")
    max_results = int(config["search_max_results"])
    url = f"{base_url}/search?" + urllib.parse.urlencode(
        {"q": query, "format": "json", "language": "auto"}
    )
    headers: dict[str, str] = {"Accept": "application/json"}
    api_key = str(config.get("api_key") or "")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    raw, _response_headers, _status, _final = _http_request(
        url,
        headers=headers,
        timeout=float(config.get("search_timeout_seconds", DEFAULT_SEARCH_TIMEOUT)),
    )
    data = json.loads(raw.decode("utf-8", errors="replace"))
    results: list[dict[str, str]] = []
    for item in (data.get("results") or [])[:max_results]:
        if not isinstance(item, dict):
            continue
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": str(item.get("content") or ""),
            }
        )
    return results


def make_web_tools(settings: WebSettingsService | None = None) -> list[Tool]:
    """Create ``web_fetch`` and ``web_search`` tools bound to current settings."""

    def current() -> dict[str, Any]:
        if settings is None:
            return {
                **copy.deepcopy(DEFAULT_WEB_CONFIG),
                "api_key": "",
            }
        return settings.runtime_config()

    @tool
    def web_fetch(
        url: str,
        format: Literal["markdown", "text", "html"] = "markdown",
        timeout: float | None = None,
    ) -> str:
        """Fetch an HTTP(S) page directly and return markdown, text or HTML."""
        config = current()
        if format not in ("markdown", "text", "html"):
            raise ToolException("format must be markdown, text or html")
        effective_timeout = _clamp_float(
            timeout if timeout is not None else config.get("fetch_timeout_seconds"),
            DEFAULT_FETCH_TIMEOUT,
            1.0,
            120.0,
        )
        max_bytes = int(config.get("fetch_max_bytes", DEFAULT_FETCH_MAX_BYTES))
        raw, headers, status, final_url = _http_request(
            url, timeout=effective_timeout, max_bytes=max_bytes
        )
        truncated = len(raw) > max_bytes
        if truncated:
            raw = raw[:max_bytes]
        content_type = headers.get("content-type", "text/html")
        if content_type and not any(
            item in content_type.lower()
            for item in ("text/", "html", "xml", "json", "javascript", "x-www-form-urlencoded")
        ):
            raise ToolException(f"unsupported content type for web_fetch: {content_type}")
        decoded = _decode_body(raw, headers)
        title = ""
        if format == "html":
            parser = _ReadableHTMLParser(markdown=False)
            match = re.search(r"<title[^>]*>(.*?)</title>", decoded, re.IGNORECASE | re.DOTALL)
            if match:
                title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", match.group(1))).strip()
            content = decoded
            del parser
        elif format == "text":
            title, content = html_to_readable(decoded, markdown=False)
        else:
            if "html" in content_type.lower() or "<html" in decoded[:1000].lower():
                title, content = html_to_readable(decoded, markdown=True)
            else:
                title, content = "", decoded.strip()
        max_chars = int(config.get("fetch_max_chars", DEFAULT_FETCH_MAX_CHARS))
        if len(content) > max_chars:
            content = content[:max_chars]
            truncated = True
        return json.dumps(
            {
                "url": final_url,
                "status": status,
                "content_type": content_type,
                "title": title,
                "format": format,
                "truncated": truncated,
                "content": content,
            },
            ensure_ascii=False,
        )

    @tool
    def web_search(query: str, max_results: int | None = None) -> str:
        """Search the web using the configured provider; returns titles, URLs and snippets."""
        config = current()
        if not bool(config.get("web_search_enabled", True)):
            raise ToolException("web_search is disabled in web settings")
        if not query or not query.strip():
            raise ToolException("query must not be empty")
        if settings is not None:
            settings.acquire_search_slot()
        result_count = _clamp_int(
            max_results if max_results is not None else config.get("search_max_results"),
            DEFAULT_SEARCH_MAX_RESULTS,
            1,
            20,
        )
        effective = dict(config)
        effective["search_max_results"] = result_count
        provider = str(effective.get("search_provider") or "duckduckgo").lower()
        try:
            if provider == "duckduckgo":
                results = _search_duckduckgo(query, effective)
            elif provider == "brave":
                results = _search_brave(query, effective)
            elif provider == "tavily":
                results = _search_tavily(query, effective)
            elif provider == "searxng":
                results = _search_searxng(query, effective)
            elif provider == "custom":
                raise ToolException("custom search provider is not implemented")
            else:
                raise ToolException(f"unsupported search provider: {provider}")
        except (json.JSONDecodeError, ValueError) as exc:
            raise ToolException(f"invalid search provider response: {exc}") from exc
        return json.dumps(
            {
                "provider": provider,
                "query": query,
                "results": results[:result_count],
            },
            ensure_ascii=False,
        )

    return [web_fetch, web_search]
