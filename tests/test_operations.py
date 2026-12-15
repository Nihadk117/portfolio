import json
import uuid
from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from langfuse import Langfuse
from assistant_app import telemetry
from assistant_app.api import app
from assistant_app.agent import run_turn
from fastapi.testclient import TestClient
from ops.report import render


def test_local_langfuse_trace_and_privacy(monkeypatch):
    exporter = InMemorySpanExporter()
    # Project-scoped synthetic keys and in-memory span export, with no production service.
    observer = Langfuse(
        public_key="pk-lf-local-test",
        secret_key="sk-lf-local-test",
        base_url="http://127.0.0.1:1",
        span_exporter=exporter,
    )
    monkeypatch.setattr(telemetry, "client", observer)
    trace = uuid.uuid4().hex
    token = telemetry.trace_id.set(trace)
    try:
        with telemetry.observe("chat", "agent"):
            with pytest.raises(ValueError):
                with telemetry.observe("test_tool", "tool"):
                    raise ValueError("private synthetic recruiter message")
        observer.flush()
        spans = exporter.get_finished_spans()
        assert len(spans) == 2
        child, root = spans
        assert format(root.context.trace_id, "032x") == trace
        assert child.parent.span_id == root.context.span_id
        assert "private synthetic" not in str(
            [(s.attributes, [e.attributes for e in s.events]) for s in spans]
        )
    finally:
        telemetry.trace_id.reset(token)
        observer.shutdown()


class BaselineModel:
    async def complete(self, messages, tools, generation, synthetic):
        assert not tools and generation == 1
        assert '"login-page"' in messages[-1]["content"]
        return {
            "role": "assistant",
            "content": json.dumps(
                {"answer": "HTML and CSS.", "sources": ["login-page"]}
            ),
        }


async def test_real_mcp_baseline():
    from assistant_app.api import lifespan

    async with lifespan(app):
        answer, calls, tools = await run_turn(
            BaselineModel(),
            app.state.session,
            app.state.schemas,
            "Which tools does the TinkerHub login page use?",
            [],
            "login-page",
            baseline=True,
        )
        assert answer["sources"] == ["login-page"]
        assert (calls, tools) == (1, 1)


def test_report_partial_cost():
    events = [
        {
            "event": "chat",
            "elapsed_ms": 100,
            "request_id": "123",
            "outcome": "provider_error",
        },
        {
            "event": "gemma",
            "elapsed_ms": 80,
            "request_id": "123",
            "usage_status": "unknown",
        },
    ]
    result = render(map(json.dumps, events))
    assert "incomplete" in result and "provider_error" in result


def test_provider_failure_fallback(monkeypatch):
    import httpx

    class QuotaModel:
        async def complete(self, *args, **kwargs):
            raise httpx.HTTPStatusError(
                "quota",
                request=httpx.Request("POST", "https://example.org"),
                response=httpx.Response(429),
            )

    monkeypatch.setenv("CF_API_TOKEN", "test")
    monkeypatch.setenv("CF_ACCOUNT_ID", "test")
    with TestClient(app) as client:
        app.state.provider = QuotaModel()
        response = client.post("/api/chat", json={"question": "Education?"})
        assert (
            response.status_code == 503
            and response.json()["detail"] == "provider_quota"
        )
        assert len(response.json()["request_id"]) == 32
