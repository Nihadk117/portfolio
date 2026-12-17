import json

import httpx
from fastapi.testclient import TestClient

from assistant_app.api import app
from assistant_app.streaming import complete_stream


def sse(value):
    return f"data: {json.dumps(value)}\n\n"


async def test_provider_stream_accumulates_tool_arguments_and_usage():
    first = {"tool_calls": [{"index": 0, "id": "call_1", "function": {"name": "search_portfolio", "arguments": "{"}}]}
    second = {"tool_calls": [{"index": 0, "function": {"arguments": '"query":"sqlite"}'}}]}
    response = httpx.Response(200, text=sse({"choices":[{"delta":first}]}) +
        sse({"choices":[{"delta":second,"finish_reason":"tool_calls"}]}) +
        sse({"choices":[],"usage":{"prompt_tokens":22}}) + "data: [DONE]\n\n")
    message, usage = await complete_stream(response, lambda *_: None, False)
    call = message["tool_calls"][0]
    assert call["id"] == "call_1"
    assert json.loads(call["function"]["arguments"]) == {"query":"sqlite"}
    assert usage == {"prompt_tokens":22}


async def test_provider_stream_emits_only_answer_text():
    parts = ['{"answer":"Uses ', 'SQLite.', '","sources":["source"]}']
    response = httpx.Response(200, text="".join(
        sse({"choices":[{"delta":{"content":part}}]}) for part in parts
    ) + "data: [DONE]\n\n")
    events = []
    message, _ = await complete_stream(response, lambda name, data: events.append([name,data]), True)
    assert events == [["delta",{"text":"Uses "}],["delta",{"text":"SQLite."}]]
    assert json.loads(message["content"])["sources"] == ["source"]


def test_greeting_stream_sends_a_complete_reply_without_model_calls(monkeypatch):
    monkeypatch.setenv("CF_ACCOUNT_ID","test")
    monkeypatch.setenv("CF_API_TOKEN","test")
    with TestClient(app) as client:
        response = client.post("/api/chat/stream", json={"question":"hi"})
    assert response.headers["content-type"].startswith("text/event-stream")
    frames = response.text.strip().split("\n\n")
    assert frames[0].startswith("event: start")
    assert frames[-1].startswith("event: done")
    assert json.loads(frames[-1].splitlines()[1][6:])["outcome"] == "conversation"
