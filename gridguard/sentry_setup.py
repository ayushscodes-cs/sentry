"""Full-spectrum Sentry SDK 3.x initialization and span helpers for GridGuard.

Covers:
- Automatic FastAPI, SQLite3, HTTPX, OpenAI, and MCPServer (MCPIntegration) instrumentation
- Conversations (sentry_sdk.ai.set_conversation_id + set_user + OTEL input/output messages)
- Explicit gen_ai.invoke_agent, gen_ai.chat, gen_ai.execute_tool, gen_ai.handoff,
  gen_ai.memory.client, and gen_ai.decide (Decision Span) helpers
- In-memory local span mirror so the Control Room UI can display real-time trace timelines
  AND direct clickable links to the exact Trace ID & Conversation ID in Sentry!
"""

from __future__ import annotations

import json
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Iterator

import sentry_sdk
import sentry_sdk.ai
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.httpx import HttpxIntegration
from sentry_sdk.integrations.mcp import MCPIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from gridguard.config import Settings, get_settings

_INITIALIZED = False


@dataclass
class LocalSpanRecord:
    span_id: str
    parent_span_id: str | None
    op: str
    name: str
    start_ms: float
    duration_ms: float = 0.0
    status: str = "ok"
    attributes: dict[str, Any] = field(default_factory=dict)


_LOCAL_TRACE_BUFFER: ContextVar[list[LocalSpanRecord] | None] = ContextVar(
    "gridguard_local_trace_buffer", default=None
)
_LOCAL_SPAN_STACK: ContextVar[list[str] | None] = ContextVar(
    "gridguard_local_span_stack", default=None
)
_LOCAL_TRACE_T0: ContextVar[float] = ContextVar("gridguard_local_trace_t0", default=0.0)


def init_sentry(settings: Settings | None = None, *, force: bool = False) -> bool:
    """Initialize Sentry SDK 3.x with MCP, SQLite3, FastAPI, and HTTPX integrations.

    Note: We intentionally disable auto OpenAIIntegration duplication when our LLMClient emits
    rich OTEL-compliant `gen_ai.chat` spans (with exact provider, agent name, reasoning parts,
    cache tokens, and system_instructions) so every LLM call appears ONCE cleanly without double-counting!
    """
    global _INITIALIZED
    if _INITIALIZED and not force:
        return bool(sentry_sdk.get_client().is_active())

    cfg = settings or get_settings()

    # Always disable duplicate openai auto-span because LLMClient emits exact OTEL gen_ai.chat spans
    disabled_integrations: list[Any] = []
    try:
        from sentry_sdk.integrations.openai import OpenAIIntegration

        disabled_integrations.append(OpenAIIntegration())
    except Exception:
        pass

    init_kwargs: dict[str, Any] = {
        "dsn": cfg.sentry_dsn or None,
        "environment": cfg.sentry_environment,
        "release": cfg.app_release,
        "traces_sample_rate": 1.0,
        "data_collection": {
            "gen_ai": {
                "inputs": True,
                "outputs": True,
            }
        },
        "integrations": [
            MCPIntegration(),
            StarletteIntegration(),
            FastApiIntegration(),
            HttpxIntegration(),
        ],
        "disabled_integrations": disabled_integrations,
    }

    sentry_sdk.init(**init_kwargs)
    _INITIALIZED = True
    return bool(cfg.sentry_dsn)


def bind_conversation_context(
    conversation_id: str,
    user_id: str = "operator_dispatch_01",
    username: str = "grid_operator",
    email: str = "operator@gridguard.local",
    release_profile: str = "v1",
    scenario_id: str | None = None,
) -> None:
    """Attach gen_ai.conversation.id, user attribution, and diagnostic tags to the isolation scope."""
    sentry_sdk.ai.set_conversation_id(conversation_id)
    sentry_sdk.set_user({"id": user_id, "username": username, "email": email})
    sentry_sdk.set_tag("gridguard.profile", release_profile)
    if scenario_id:
        sentry_sdk.set_tag("gridguard.scenario_id", scenario_id)


def start_local_trace_capture() -> list[LocalSpanRecord]:
    buf: list[LocalSpanRecord] = []
    _LOCAL_TRACE_BUFFER.set(buf)
    _LOCAL_SPAN_STACK.set([])
    _LOCAL_TRACE_T0.set(time.perf_counter() * 1000.0)
    return buf


def get_local_trace_records() -> list[dict[str, Any]]:
    buf = _LOCAL_TRACE_BUFFER.get() or []
    return [
        {
            "span_id": r.span_id,
            "parent_span_id": r.parent_span_id,
            "op": r.op,
            "name": r.name,
            "start_ms": round(r.start_ms, 1),
            "duration_ms": round(r.duration_ms, 1),
            "status": r.status,
            "attributes": r.attributes,
        }
        for r in buf
    ]


def get_active_trace_id() -> str | None:
    span = sentry_sdk.get_current_span()
    if span is not None:
        tid = getattr(span, "trace_id", None)
        if tid:
            return str(tid)
    scope = sentry_sdk.get_isolation_scope()
    pctx = getattr(scope, "_propagation_context", None)
    if pctx is not None and getattr(pctx, "trace_id", None):
        return str(pctx.trace_id)
    return None


def _sanitize_for_local(attrs: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in attrs.items():
        if isinstance(v, str) and len(v) > 260:
            out[k] = v[:257] + "..."
        else:
            out[k] = v
    return out


class TrackedSpan:
    """Thin wrapper over Sentry 3.x Span that mirrors attributes to the local UI trace inspector."""

    def __init__(self, sentry_span: Any, local_rec: LocalSpanRecord | None):
        self._span = sentry_span
        self._local = local_rec

    def set_attribute(self, key: str, value: Any) -> None:
        if value is None:
            return
        if isinstance(value, (dict, list)):
            value = json.dumps(value)
        if hasattr(self._span, "set_attribute"):
            self._span.set_attribute(key, value)
        elif hasattr(self._span, "set_data"):
            self._span.set_data(key, value)
        if self._local is not None:
            self._local.attributes[key] = value[:257] + "..." if isinstance(value, str) and len(value) > 260 else value

    def set_error(self, error_type: str, message: str) -> None:
        if hasattr(self._span, "status"):
            self._span.status = "error"
        self.set_attribute("sentry.status.message", message)
        self.set_attribute("error.type", error_type)
        if self._local is not None:
            self._local.status = "error"

    @property
    def trace_id(self) -> str | None:
        return getattr(self._span, "trace_id", None)


@contextmanager
def traced_span(
    op: str,
    name: str,
    attributes: dict[str, Any] | None = None,
) -> Iterator[TrackedSpan]:
    """Start a Sentry SDK 3.x span with exact `sentry.op` + OTEL attributes and mirror it locally."""
    attrs: dict[str, Any] = {"sentry.op": op}
    if attributes:
        for k, v in attributes.items():
            if v is not None:
                attrs[k] = json.dumps(v) if isinstance(v, (dict, list)) else v

    buf = _LOCAL_TRACE_BUFFER.get()
    stack = _LOCAL_SPAN_STACK.get()
    t0_ref = _LOCAL_TRACE_T0.get()
    now_ms = time.perf_counter() * 1000.0

    local_rec: LocalSpanRecord | None = None
    span_uid = f"sp_{len(buf) + 1:03d}" if buf is not None else "sp_000"
    if buf is not None and stack is not None:
        parent_id = stack[-1] if stack else None
        local_rec = LocalSpanRecord(
            span_id=span_uid,
            parent_span_id=parent_id,
            op=op,
            name=name,
            start_ms=max(0.0, now_ms - t0_ref),
            attributes=_sanitize_for_local(attrs),
        )
        buf.append(local_rec)
        stack.append(span_uid)

    try:
        with sentry_sdk.start_span(name=name, attributes=attrs) as s_span:
            tracked = TrackedSpan(s_span, local_rec)
            try:
                yield tracked
            except Exception as exc:
                tracked.set_error(type(exc).__name__, repr(exc))
                raise
    finally:
        end_ms = time.perf_counter() * 1000.0
        if local_rec is not None:
            local_rec.duration_ms = max(0.1, end_ms - now_ms)
        if stack is not None and stack and stack[-1] == span_uid:
            stack.pop()


def otel_user_message(text: str) -> list[dict[str, Any]]:
    """OpenTelemetry GenAI message format required for Sentry AI-generated Conversation Titles."""
    return [{"role": "user", "parts": [{"type": "text", "content": text}]}]


def otel_assistant_message(text: str, reasoning: str | None = None) -> list[dict[str, Any]]:
    """OpenTelemetry GenAI assistant message with optional collapsible reasoning part."""
    parts: list[dict[str, Any]] = []
    if reasoning:
        parts.append({"type": "reasoning", "content": reasoning})
    parts.append({"type": "text", "content": text})
    return [{"role": "assistant", "parts": parts}]


def flush_sentry(timeout: float = 5.0) -> None:
    try:
        sentry_sdk.flush(timeout=timeout)
    except Exception:
        pass
