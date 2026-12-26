"""Cooperative cancellation middleware for agent runs."""

from __future__ import annotations

import threading
from typing import Any

from freechain.agents.middleware.base import AgentMiddleware


class RunCancelled(Exception):
    """Raised inside the agent graph when the user cancels a run."""


class CancellationMiddleware(AgentMiddleware):
    """Check a per-session cancel event at model/tool boundaries."""

    def __init__(self, cancel_event: threading.Event) -> None:
        self._event = cancel_event

    def _check(self) -> None:
        if self._event.is_set():
            raise RunCancelled("Run cancelled by user")

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        self._check()
        return None

    def after_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        self._check()
        return None

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        self._check()
        response = handler(request)
        self._check()
        return response

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        self._check()
        result = handler(request)
        self._check()
        return result

    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        self._check()
        return None

    async def aafter_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        self._check()
        return None

    async def awrap_model_call(self, request: Any, handler: Any) -> Any:
        self._check()
        response = await handler(request)
        self._check()
        return response

    async def awrap_tool_call(self, request: Any, handler: Any) -> Any:
        self._check()
        result = await handler(request)
        self._check()
        return result
