"""Context budget tracking, compaction middleware and streaming model proxy."""

from __future__ import annotations

import copy
import json
import logging
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from freechain.agents.middleware import (
    AgentMiddleware,
    ClearToolUsesEdit,
    ContextEditingMiddleware,
    SummarizationMiddleware,
    count_tokens_approximately,
)
from freechain.agents.middleware.base import ModelRequest
from freechain.chat_models import BaseChatModel
from freechain.chat_models.errors import ModelError
from freechain.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    SystemMessage,
    aggregate_message_chunks,
)

from .cancellation import RunCancelled

logger = logging.getLogger("freestudio.runtime.context")

DEFAULT_WARNING_RATIO = 0.70
DEFAULT_COMPACT_RATIO = 0.85
DEFAULT_KEEP_RECENT_MESSAGES = 10
DEFAULT_KEEP_TOOL_RESULTS = 3
DEFAULT_OUTPUT_RESERVE_RATIO = 0.20
DEFAULT_MIN_OUTPUT_RESERVE = 512
TOOL_PLACEHOLDER = "[旧工具输出已裁剪以节省上下文]"
THINK_OPEN = "<thinking>"
THINK_CLOSE = "</thinking>"


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class ContextPolicy:
    warning_ratio: float = DEFAULT_WARNING_RATIO
    compact_ratio: float = DEFAULT_COMPACT_RATIO
    keep_recent_messages: int = DEFAULT_KEEP_RECENT_MESSAGES
    keep_tool_results: int = DEFAULT_KEEP_TOOL_RESULTS
    output_reserve_ratio: float = DEFAULT_OUTPUT_RESERVE_RATIO
    min_output_reserve: int = DEFAULT_MIN_OUTPUT_RESERVE

    @classmethod
    def from_agent_config(cls, config: Mapping[str, Any]) -> ContextPolicy:
        raw = config.get("context_policy")
        if not isinstance(raw, Mapping):
            return cls()
        warning = _ratio(raw.get("warning_ratio"), DEFAULT_WARNING_RATIO)
        compact = _ratio(raw.get("compact_ratio"), DEFAULT_COMPACT_RATIO)
        if compact <= warning:
            compact = min(0.95, warning + 0.15)
        keep_messages = _positive_int(
            raw.get("keep_recent_messages"), DEFAULT_KEEP_RECENT_MESSAGES, minimum=2
        )
        keep_tools = _positive_int(
            raw.get("keep_tool_results"), DEFAULT_KEEP_TOOL_RESULTS, minimum=0
        )
        reserve_ratio = _ratio(raw.get("output_reserve_ratio"), DEFAULT_OUTPUT_RESERVE_RATIO)
        min_reserve = _positive_int(
            raw.get("min_output_reserve"), DEFAULT_MIN_OUTPUT_RESERVE, minimum=0
        )
        return cls(
            warning_ratio=warning,
            compact_ratio=compact,
            keep_recent_messages=keep_messages,
            keep_tool_results=keep_tools,
            output_reserve_ratio=reserve_ratio,
            min_output_reserve=min_reserve,
        )


def _ratio(value: Any, default: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    if not 0.05 <= parsed <= 0.98:
        return default
    return parsed


def _positive_int(value: Any, default: int, *, minimum: int = 1) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if parsed < minimum:
        return default
    return parsed


@dataclass(frozen=True)
class ContextBudget:
    context_length: int
    max_output: int | None
    usable_tokens: int
    warning_tokens: int
    compact_tokens: int


def compute_budget(model_row: Any, policy: ContextPolicy) -> ContextBudget:
    context_length = max(256, int(model_row["context_length"]))
    raw_max_output = model_row["max_output"]
    max_output = int(raw_max_output) if raw_max_output else None
    if max_output is not None and max_output > 0:
        reserve = min(max_output, max(256, context_length // 2))
    else:
        reserve = max(policy.min_output_reserve, int(context_length * policy.output_reserve_ratio))
        reserve = min(reserve, max(256, context_length // 2))
    usable = max(128, context_length - reserve)
    warning_tokens = max(1, int(usable * policy.warning_ratio))
    compact_tokens = min(usable, max(warning_tokens + 1, int(usable * policy.compact_ratio)))
    return ContextBudget(
        context_length=context_length,
        max_output=max_output,
        usable_tokens=usable,
        warning_tokens=warning_tokens,
        compact_tokens=compact_tokens,
    )


def _estimate_tool_tokens(tools: Sequence[Any]) -> int:
    if not tools:
        return 0
    try:
        schemas = [tool.tool_schema() for tool in tools if hasattr(tool, "tool_schema")]
        raw = json.dumps(schemas, ensure_ascii=False, default=str)
    except Exception:
        return 0
    return max(1, len(raw) // 4)


BREAKDOWN_KEYS = ("system", "tools", "user", "assistant", "tool_outputs", "summary", "other")


def empty_breakdown() -> dict[str, int]:
    return {key: 0 for key in BREAKDOWN_KEYS}


def estimate_breakdown(
    messages: Sequence[BaseMessage],
    *,
    tool_tokens: int = 0,
    system_tokens_est: int = 0,
) -> dict[str, int]:
    breakdown = empty_breakdown()
    for message in messages:
        role = getattr(message, "type", None)
        tokens = count_tokens_approximately([message])
        if role == "system":
            breakdown["system"] += tokens
        elif role == "human":
            kwargs = getattr(message, "additional_kwargs", None) or {}
            content = getattr(message, "content", "")
            if kwargs.get("freechain_source") == "summarization" or (
                isinstance(content, str)
                and content.startswith("Here is a summary of the conversation to date:")
            ):
                breakdown["summary"] += tokens
            else:
                breakdown["user"] += tokens
        elif role in ("ai", "AIMessageChunk"):
            breakdown["assistant"] += tokens
        elif role in ("tool", "ToolMessageChunk"):
            breakdown["tool_outputs"] += tokens
        else:
            breakdown["other"] += tokens
    breakdown["tools"] += max(0, int(tool_tokens))
    if breakdown["system"] == 0 and system_tokens_est > 0:
        breakdown["system"] = int(system_tokens_est)
    return breakdown


def scale_breakdown(breakdown: Mapping[str, Any], target_total: int) -> dict[str, int]:
    values = {
        str(key): max(0, int(value))
        for key, value in breakdown.items()
        if isinstance(value, (int, float)) and int(value) > 0
    }
    if target_total <= 0:
        return {}
    total = sum(values.values())
    if total <= 0:
        return {"other": int(target_total)}
    scaled = {key: int(round(value * target_total / total)) for key, value in values.items()}
    difference = int(target_total) - sum(scaled.values())
    if difference:
        largest = max(scaled, key=lambda key: scaled[key])
        scaled[largest] += difference
    return {key: value for key, value in scaled.items() if value > 0}


def _strip_thinking_from_content(content: Any) -> tuple[Any, str]:
    """Return content with <thinking> blocks removed, plus extracted reasoning."""
    if not isinstance(content, str):
        return content, ""
    if THINK_OPEN not in content.lower() and THINK_CLOSE not in content.lower():
        return content, ""
    splitter = _ThinkingSplitter()
    visible_parts: list[str] = []
    reasoning_parts: list[str] = []
    lower = content.lower()
    index = 0
    while index < len(content):
        open_index = lower.find(THINK_OPEN, index)
        if open_index == -1:
            visible = content[index:]
            if THINK_CLOSE in visible.lower():
                suffix = splitter.feed(visible)
                visible_parts.append(suffix[0])
                reasoning_parts.append(suffix[1])
            else:
                visible_parts.append(visible)
            break
        visible_parts.append(content[index:open_index])
        close_index = lower.find(THINK_CLOSE, open_index + len(THINK_OPEN))
        if close_index == -1:
            reasoning_parts.append(content[open_index + len(THINK_OPEN) :])
            break
        reasoning_parts.append(content[open_index + len(THINK_OPEN) : close_index])
        index = close_index + len(THINK_CLOSE)
    reasoning = "".join(reasoning_parts).strip()
    return "".join(visible_parts), reasoning


class _ThinkingSplitter:
    """Split literal <thinking>...</thinking> blocks out of streamed text."""

    def __init__(self) -> None:
        self.in_thinking = False
        self.pending = ""

    @staticmethod
    def _partial_tail(text: str, tag: str) -> int:
        lowered = text.lower()
        max_len = min(len(lowered), len(tag) - 1)
        for length in range(max_len, 0, -1):
            if lowered.endswith(tag[:length]):
                return length
        return 0

    def feed(self, text: str) -> tuple[str, str]:
        data = self.pending + text
        self.pending = ""
        visible: list[str] = []
        reasoning: list[str] = []
        index = 0
        while index < len(data):
            if self.in_thinking:
                close = data.lower().find(THINK_CLOSE, index)
                if close == -1:
                    keep = self._partial_tail(data[index:], THINK_CLOSE)
                    end = len(data) - keep
                    reasoning.append(data[index:end])
                    self.pending = data[end:]
                    return "".join(visible), "".join(reasoning)
                reasoning.append(data[index:close])
                index = close + len(THINK_CLOSE)
                self.in_thinking = False
            else:
                open_index = data.lower().find(THINK_OPEN, index)
                if open_index == -1:
                    keep = self._partial_tail(data[index:], THINK_OPEN)
                    end = len(data) - keep
                    visible.append(data[index:end])
                    self.pending = data[end:]
                    return "".join(visible), "".join(reasoning)
                visible.append(data[index:open_index])
                index = open_index + len(THINK_OPEN)
                self.in_thinking = True
        return "".join(visible), "".join(reasoning)

    def flush(self) -> tuple[str, str]:
        tail = self.pending
        self.pending = ""
        if not tail:
            return "", ""
        if self.in_thinking:
            return "", tail
        return tail, ""


@dataclass
class RunTracker:
    session_id: str
    run_id: str
    emit: Callable[[str, dict[str, Any]], None]
    persist: Callable[[dict[str, Any]], None]
    on_compacted: Callable[[dict[str, Any]], None] | None = None
    cancel_event: threading.Event | None = None
    policy: ContextPolicy = field(default_factory=ContextPolicy)
    model_pk: str | None = None
    model_id: str | None = None
    context_length: int = 0
    usable_tokens: int = 0
    warning_tokens: int = 0
    compact_tokens: int = 0
    max_output: int | None = None
    system_tokens_est: int = 0
    tool_tokens_est: int = 0
    overhead_tokens: int = 0
    breakdown: dict[str, int] = field(default_factory=dict)
    last_request_breakdown: dict[str, int] = field(default_factory=dict)
    used_tokens: int = 0
    last_input_tokens: int | None = None
    last_output_tokens: int | None = None
    last_total_tokens: int | None = None
    estimated: bool = True
    source: Literal["provider", "estimate"] = "estimate"
    compactions: int = 0
    model_calls: int = 0
    reasoning: str = ""
    updated_at: str | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def configure(
        self,
        *,
        model_row: Any,
        agent_config: Mapping[str, Any],
        system_prompt: str,
        tools: Sequence[Any],
    ) -> ContextBudget:
        self.policy = ContextPolicy.from_agent_config(agent_config)
        budget = compute_budget(model_row, self.policy)
        self.model_pk = str(model_row["id"]) if model_row["id"] is not None else None
        self.model_id = str(model_row["model_id"]) if model_row["model_id"] is not None else None
        self.context_length = budget.context_length
        self.usable_tokens = budget.usable_tokens
        self.warning_tokens = budget.warning_tokens
        self.compact_tokens = budget.compact_tokens
        self.max_output = budget.max_output
        system_tokens = (
            count_tokens_approximately([SystemMessage(system_prompt)]) if system_prompt else 0
        )
        tool_tokens = _estimate_tool_tokens(tools)
        self.system_tokens_est = system_tokens
        self.tool_tokens_est = tool_tokens
        self.overhead_tokens = system_tokens + tool_tokens
        return budget

    def check_cancel(self) -> None:
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise RunCancelled("Run cancelled by user")

    def next_model_call(self) -> int:
        with self._lock:
            self.model_calls += 1
            return self.model_calls

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            context_length = max(1, self.context_length)
            used = max(0, int(self.used_tokens))
            percent = round(min(100.0, used / context_length * 100.0), 1)
            remaining = max(0, context_length - used)
            if self.used_tokens >= self.compact_tokens:
                level = "critical"
            elif self.used_tokens >= self.warning_tokens:
                level = "warning"
            else:
                level = "ok"
            return {
                "session_id": self.session_id,
                "model_pk": self.model_pk,
                "model_id": self.model_id,
                "context_length": context_length,
                "usable_tokens": self.usable_tokens,
                "used_tokens": used,
                "remaining_tokens": remaining,
                "percent": percent,
                "estimated": self.estimated,
                "source": self.source,
                "warning_ratio": self.policy.warning_ratio,
                "compact_ratio": self.policy.compact_ratio,
                "warning_tokens": self.warning_tokens,
                "compact_tokens": self.compact_tokens,
                "level": level,
                "compactions": self.compactions,
                "breakdown": dict(self.breakdown),
                "updated_at": self.updated_at,
            }

    def _publish(self, *, persist: bool = False) -> dict[str, Any]:
        self.updated_at = _now()
        snapshot = self.snapshot()
        self.emit("context.usage", snapshot)
        if persist:
            self.persist(snapshot)
        return snapshot

    def notify_activity(self, phase: str, label: str, **extra: Any) -> None:
        payload: dict[str, Any] = {
            "run_id": self.run_id,
            "phase": phase,
            "label": label,
        }
        payload.update({key: value for key, value in extra.items() if value is not None})
        self.emit("run.activity", payload)

    def record_request_estimate(
        self, messages: Sequence[BaseMessage], *, include_overhead: bool
    ) -> None:
        if include_overhead:
            breakdown = estimate_breakdown(
                messages,
                tool_tokens=self.tool_tokens_est,
                system_tokens_est=self.system_tokens_est,
            )
        else:
            breakdown = estimate_breakdown(messages, tool_tokens=self.tool_tokens_est)
            if breakdown["system"] == 0 and self.system_tokens_est > 0:
                breakdown["system"] = self.system_tokens_est
        breakdown = {key: value for key, value in breakdown.items() if value > 0}
        estimated_input = max(1, sum(breakdown.values()))
        with self._lock:
            self.used_tokens = estimated_input
            self.breakdown = dict(breakdown)
            self.last_request_breakdown = dict(breakdown)
            self.estimated = True
            self.source = "estimate"
        self._publish(persist=False)

    def record_model_response(
        self,
        response: AIMessage,
        request_messages: Sequence[BaseMessage],
        *,
        output_estimate_messages: Sequence[BaseMessage] | None = None,
    ) -> None:
        usage = getattr(response, "usage_metadata", None)
        input_tokens: int | None = None
        output_tokens: int | None = None
        total_tokens: int | None = None
        if isinstance(usage, Mapping):
            raw_input = usage.get("input_tokens")
            raw_output = usage.get("output_tokens")
            raw_total = usage.get("total_tokens")
            if isinstance(raw_input, int) and raw_input > 0:
                input_tokens = raw_input
            if isinstance(raw_output, int) and raw_output >= 0:
                output_tokens = raw_output
            if isinstance(raw_total, int) and raw_total >= 0:
                total_tokens = raw_total
        base_breakdown = self.last_request_breakdown or self.breakdown
        with self._lock:
            if input_tokens is not None:
                self.last_input_tokens = input_tokens
                self.last_output_tokens = output_tokens if output_tokens is not None else 0
                self.last_total_tokens = total_tokens
                breakdown = scale_breakdown(base_breakdown, input_tokens)
                if output_tokens:
                    breakdown["assistant"] = breakdown.get("assistant", 0) + output_tokens
                self.breakdown = breakdown
                self.used_tokens = input_tokens + (output_tokens or 0)
                self.estimated = False
                self.source = "provider"
            else:
                breakdown = dict(base_breakdown)
                response_messages = list(output_estimate_messages or [response])
                output_estimate = count_tokens_approximately(response_messages)
                breakdown["assistant"] = breakdown.get("assistant", 0) + output_estimate
                self.breakdown = {key: value for key, value in breakdown.items() if value > 0}
                self.used_tokens = max(1, sum(self.breakdown.values()))
                self.estimated = True
                self.source = "estimate"
        self._publish(persist=True)

    def record_compaction(
        self,
        *,
        summary: str,
        before_tokens: int,
        after_tokens: int,
        breakdown: Mapping[str, Any] | None = None,
    ) -> None:
        if breakdown is not None:
            new_breakdown = scale_breakdown(breakdown, after_tokens)
        else:
            summary_tokens = max(1, len(summary) // 4 + 4)
            system_tokens = min(self.system_tokens_est, max(0, after_tokens - summary_tokens))
            tool_budget = max(0, after_tokens - summary_tokens - system_tokens)
            tools_tokens = min(self.tool_tokens_est, tool_budget)
            remaining = max(0, after_tokens - summary_tokens - system_tokens - tools_tokens)
            new_breakdown = {
                "system": system_tokens,
                "tools": tools_tokens,
                "summary": summary_tokens,
                "user": remaining,
            }
            new_breakdown = {key: value for key, value in new_breakdown.items() if value > 0}
        with self._lock:
            self.compactions += 1
            self.used_tokens = max(1, after_tokens)
            self.breakdown = dict(new_breakdown)
            self.last_request_breakdown = dict(new_breakdown)
            self.estimated = True
            self.source = "estimate"
        info = {
            "run_id": self.run_id,
            "summary": summary,
            "before_tokens": before_tokens,
            "after_tokens": after_tokens,
            "compactions": self.compactions,
            "timestamp": _now(),
        }
        if self.on_compacted is not None:
            self.on_compacted(info)
        self.emit("context.compacted", info)
        self._publish(persist=True)


class StreamingModelProxy:
    """Wraps a chat model, streams chunks into events and aggregates the result."""

    def __init__(
        self,
        model: BaseChatModel,
        tracker: RunTracker,
        *,
        segment: int | None = None,
    ) -> None:
        self._model = model
        self._tracker = tracker
        self._segment = segment
        self._phase = "thinking"
        self._pending_text: list[str] = []
        self._pending_reasoning: list[str] = []
        self._last_flush = time.monotonic()
        self._last_flush_len = 0

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> StreamingModelProxy:
        bound = self._model.bind_tools(tools, **kwargs)
        return StreamingModelProxy(bound, self._tracker, segment=self._segment)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._model, name)

    def _emit_activity(self, phase: str, label: str, **extra: Any) -> None:
        if self._phase == phase:
            return
        self._phase = phase
        self._tracker.notify_activity(phase, label, **extra)

    def _flush(self, *, force: bool = False) -> None:
        now = time.monotonic()
        pending_len = sum(len(item) for item in self._pending_text) + sum(
            len(item) for item in self._pending_reasoning
        )
        if not force and now - self._last_flush < 0.08 and pending_len - self._last_flush_len < 80:
            return
        segment = self._segment or 0
        if self._pending_text:
            delta = "".join(self._pending_text)
            self._pending_text.clear()
            self._tracker.emit(
                "message.delta",
                {"run_id": self._tracker.run_id, "segment": segment, "delta": delta},
            )
        if self._pending_reasoning:
            delta = "".join(self._pending_reasoning)
            self._pending_reasoning.clear()
            self._tracker.emit(
                "reasoning.delta",
                {"run_id": self._tracker.run_id, "segment": segment, "delta": delta},
            )
        self._last_flush = now
        self._last_flush_len = 0

    @staticmethod
    def _chunk_reasoning(chunk: AIMessageChunk) -> str:
        parts: list[str] = []
        metadata = getattr(chunk, "response_metadata", None) or {}
        reasoning = metadata.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning:
            parts.append(reasoning)
        content = getattr(chunk, "content", None)
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "reasoning":
                    value = block.get("reasoning") or block.get("text")
                    if isinstance(value, str) and value:
                        parts.append(value)
        return "".join(parts)

    def _consume_chunk(
        self,
        chunk: AIMessageChunk,
        splitter: _ThinkingSplitter,
        text_parts: list[str],
        reasoning_parts: list[str],
    ) -> None:
        self._tracker.check_cancel()
        reasoning_delta = self._chunk_reasoning(chunk)
        if reasoning_delta:
            reasoning_parts.append(reasoning_delta)
            self._pending_reasoning.append(reasoning_delta)
            self._emit_activity("thinking", "思考中")
        text_delta = getattr(chunk, "text", "") or ""
        if isinstance(text_delta, str) and text_delta:
            visible, reasoning = splitter.feed(text_delta)
            if reasoning:
                reasoning_parts.append(reasoning)
                self._pending_reasoning.append(reasoning)
            if visible:
                text_parts.append(visible)
                self._pending_text.append(visible)
                self._emit_activity("generating", "正在回复")
        self._last_flush_len += len(reasoning_delta) + len(text_delta)
        self._flush()

    def _stream_chunks(
        self,
        messages: Sequence[BaseMessage],
        kwargs: Mapping[str, Any],
    ) -> Iterator[AIMessageChunk]:
        added_usage_option = "stream_options" not in kwargs
        stream_kwargs = (
            {**kwargs, "stream_options": {"include_usage": True}}
            if added_usage_option
            else dict(kwargs)
        )
        yielded = False
        try:
            for chunk in self._model.stream(messages, **stream_kwargs):
                yielded = True
                yield chunk
        except ModelError as exc:
            if (
                added_usage_option
                and not yielded
                and getattr(exc, "status_code", None) in (400, 404, 422)
            ):
                yield from self._model.stream(messages, **dict(kwargs))
                return
            raise

    def invoke(self, messages: Sequence[BaseMessage], **kwargs: Any) -> AIMessage:
        self._tracker.check_cancel()
        default_segment = self._tracker.next_model_call()
        if self._segment is None:
            self._segment = default_segment
        segment = self._segment
        self._tracker.notify_activity("thinking", "思考中", model_call=segment)
        self._tracker.record_request_estimate(messages, include_overhead=False)
        profile = getattr(self._model, "profile", None)
        if profile is not None and getattr(profile, "supports_streaming", True) is False:
            response = self._model.invoke(messages, **kwargs)
            raw_content = getattr(response, "content", "")
            cleaned_content, stripped_reasoning = _strip_thinking_from_content(raw_content)
            reasoning_meta = self._chunk_reasoning(response)
            reasoning = "".join(
                item for item in (reasoning_meta, stripped_reasoning) if item
            ).strip()
            visible = getattr(response, "text", "")
            if not isinstance(visible, str):
                visible = str(visible)
            if stripped_reasoning and visible:
                visible = visible.replace(stripped_reasoning, "").strip()
            if reasoning:
                self._tracker.reasoning = reasoning
                self._tracker.emit(
                    "reasoning.delta",
                    {"run_id": self._tracker.run_id, "segment": segment, "delta": reasoning},
                )
            if visible:
                self._tracker.notify_activity("generating", "正在回复")
                self._tracker.emit(
                    "message.delta",
                    {"run_id": self._tracker.run_id, "segment": segment, "delta": visible},
                )
            if cleaned_content != raw_content:
                response = response.model_copy(update={"content": cleaned_content})
            if getattr(response, "tool_calls", None):
                self._tracker.notify_activity("working", "准备调用工具")
            self._tracker.record_model_response(
                response,
                messages,
                output_estimate_messages=[response],
            )
            return response
        splitter = _ThinkingSplitter()
        text_parts: list[str] = []
        reasoning_parts: list[str] = []
        chunks: list[AIMessageChunk] = []
        response: AIMessage | None = None
        try:
            for chunk in self._stream_chunks(messages, kwargs):
                chunks.append(chunk)
                self._consume_chunk(chunk, splitter, text_parts, reasoning_parts)
            if chunks:
                response = aggregate_message_chunks(chunks)
                if not response.tool_calls:
                    for chunk in reversed(chunks):
                        direct_calls = getattr(chunk, "tool_calls", None)
                        if direct_calls:
                            response = response.model_copy(
                                update={
                                    "tool_calls": direct_calls,
                                    "invalid_tool_calls": getattr(chunk, "invalid_tool_calls", []),
                                }
                            )
                            break
        except NotImplementedError:
            response = self._model.invoke(messages, **kwargs)
            reasoning_meta = self._chunk_reasoning(response)
            if reasoning_meta:
                reasoning_parts.append(reasoning_meta)
                self._pending_reasoning.append(reasoning_meta)
            content = getattr(response, "content", "")
            if isinstance(content, str) and content:
                visible, hidden = splitter.feed(content)
                if hidden:
                    reasoning_parts.append(hidden)
                    self._pending_reasoning.append(hidden)
                if visible:
                    text_parts.append(visible)
                    self._pending_text.append(visible)
                    self._emit_activity("generating", "正在回复")
        except ModelError:
            raise
        if response is None:
            raise RuntimeError("model produced no response")

        visible_tail, reasoning_tail = splitter.flush()
        if reasoning_tail:
            reasoning_parts.append(reasoning_tail)
            self._pending_reasoning.append(reasoning_tail)
        if visible_tail:
            text_parts.append(visible_tail)
            self._pending_text.append(visible_tail)
        self._flush(force=True)

        # Strip literal <thinking> blocks from the persisted final answer.
        cleaned_content, stripped_reasoning = _strip_thinking_from_content(
            getattr(response, "content", "")
        )
        if stripped_reasoning and not reasoning_parts:
            reasoning_parts.append(stripped_reasoning)
        if cleaned_content != getattr(response, "content", ""):
            response = response.model_copy(update={"content": cleaned_content})

        self._tracker.reasoning = "".join(reasoning_parts).strip()
        if getattr(response, "tool_calls", None):
            self._tracker.notify_activity("working", "准备调用工具")
        self._tracker.record_model_response(
            response,
            messages,
            output_estimate_messages=[response],
        )
        return response


class RunActivityMiddleware(AgentMiddleware):
    """Emit live loop activity and stream model deltas through RunTracker."""

    def __init__(self, tracker: RunTracker) -> None:
        self.tracker = tracker

    def wrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], AIMessage],
    ) -> AIMessage:
        self.tracker.check_cancel()
        model = request.model
        if model is None:
            return handler(request)
        proxy = StreamingModelProxy(model, self.tracker)
        response = handler(request.override(model=proxy))
        self.tracker.check_cancel()
        return response

    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        self.tracker.check_cancel()
        tool_call = getattr(request, "tool_call", None)
        name = "tool"
        if isinstance(tool_call, Mapping):
            raw_name = tool_call.get("name")
            if isinstance(raw_name, str) and raw_name:
                name = raw_name
        self.tracker.notify_activity("tool", f"调用工具 {name}", tool=name)
        result = handler(request)
        self.tracker.check_cancel()
        self.tracker.notify_activity("working", "整理工具结果", tool=name)
        return result


class ContextCompactionMiddleware(SummarizationMiddleware):
    """Clear old tool outputs first, then summarize history when still over budget."""

    def __init__(
        self,
        model: BaseChatModel,
        *,
        compact_tokens: int,
        policy: ContextPolicy,
        tracker: RunTracker,
    ) -> None:
        super().__init__(
            model,
            trigger=("tokens", max(1, compact_tokens)),
            keep=("messages", policy.keep_recent_messages),
            token_counter=count_tokens_approximately,
        )
        self.compact_tokens = max(1, compact_tokens)
        self.policy = policy
        self.tracker = tracker
        self._tool_edit = ClearToolUsesEdit(
            trigger=max(1, compact_tokens - tracker.overhead_tokens),
            keep=policy.keep_tool_results,
            placeholder=TOOL_PLACEHOLDER,
        )

    def before_model(self, state: Mapping[str, Any], runtime: Any) -> dict[str, Any] | None:
        messages = list(state.get("messages", []))
        if not messages:
            return None
        if len(messages) <= self.policy.keep_recent_messages + 1:
            return None
        raw_tokens = count_tokens_approximately(messages) + self.tracker.overhead_tokens
        if raw_tokens < self.compact_tokens:
            return None

        cleared = copy.deepcopy(messages)
        self._tool_edit.apply(cleared, count_tokens=count_tokens_approximately)
        after_clear = count_tokens_approximately(cleared) + self.tracker.overhead_tokens
        if after_clear < self.compact_tokens:
            return None

        cutoff = self._determine_cutoff_index(messages)
        if cutoff <= 0 and len(messages) > 2:
            cutoff = self._find_safe_cutoff_point(messages, max(1, len(messages) - 2))
        if cutoff <= 0:
            return None
        self.tracker.notify_activity("compacting", "压缩上下文中")
        summary = self._create_summary(messages[:cutoff])
        preserved = messages[cutoff:]
        new_messages = [*self._build_new_messages(summary), *preserved]
        after_estimate = count_tokens_approximately(new_messages) + self.tracker.overhead_tokens
        if after_estimate >= raw_tokens:
            return None
        new_breakdown = estimate_breakdown(
            new_messages,
            tool_tokens=self.tracker.tool_tokens_est,
            system_tokens_est=self.tracker.system_tokens_est,
        )
        self.tracker.record_compaction(
            summary=summary,
            before_tokens=raw_tokens,
            after_tokens=after_estimate,
            breakdown=new_breakdown,
        )
        return {
            "messages": [
                _remove_all_messages_sentinel(),
                *new_messages,
            ]
        }


def _remove_all_messages_sentinel() -> Any:
    from freechain.messages import REMOVE_ALL_MESSAGES, RemoveMessage

    return RemoveMessage(id=REMOVE_ALL_MESSAGES)


def build_context_middlewares(
    model: BaseChatModel,
    *,
    tracker: RunTracker,
    budget: ContextBudget,
    policy: ContextPolicy,
) -> list[AgentMiddleware]:
    return [
        ContextEditingMiddleware(
            edits=[
                ClearToolUsesEdit(
                    trigger=budget.compact_tokens,
                    keep=policy.keep_tool_results,
                    placeholder=TOOL_PLACEHOLDER,
                )
            ],
            token_count_method="approximate",
        ),
        ContextCompactionMiddleware(
            model,
            compact_tokens=budget.compact_tokens,
            policy=policy,
            tracker=tracker,
        ),
    ]
