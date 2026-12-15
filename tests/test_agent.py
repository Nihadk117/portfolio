from types import SimpleNamespace
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from assistant_app import api
from assistant_app.agent import Provider, run_turn
from assistant_app.catalog import RECORDS
from assistant_app.retrieval import Index
from pathlib import Path


class FakeModel:
    def __init__(self, final="login-page", loops=False):
        self.final = final
        self.loops = loops

    async def complete(self, messages, tools, generation, synthetic):
        if tools and (generation == 1 or self.loops):
            return {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "t",
                        "type": "function",
                        "function": {
                            "name": "get_source",
                            "arguments": json.dumps({"source_id": "login-page"}),
                        },
                    }
                ],
            }
        return {
            "role": "assistant",
            "content": json.dumps(
                {"answer": "An HTML and CSS page.", "sources": [self.final]}
            ),
        }


class FakeTools:
    async def call_tool(self, name, args, **kwargs):
        return SimpleNamespace(isError=False, structuredContent=RECORDS["login-page"])


@pytest.mark.parametrize(
    "final,outcome", [("login-page", "answered"), ("skills", "fallback")]
)
async def test_graph_citations(final, outcome):
    result, calls, tools = await run_turn(
        FakeModel(final), FakeTools(), [{}], "What is it?", [], ""
    )
    assert (calls, tools, result["outcome"]) == (2, 1, outcome)


async def test_bounded_loop():
    _, calls, tools = await run_turn(
        FakeModel(loops=True), FakeTools(), [{}], "Question", [], ""
    )
    assert (calls, tools) == (4, 3)


@pytest.fixture(scope="module")
def index():
    return Index()


def test_retrieval(index):
    cases = json.loads(Path("evals/questions.json").read_text())
    known = [c for c in cases if c[1]]
    hits = [
        c[1] in [r["id"] for r in index.search(c[0], c[2] if len(c) > 2 else "")]
        for c in known
    ]
    assert sum(hits) / len(known) >= 0.9, [c for c, hit in zip(known, hits) if not hit]


def test_api_mcp_and_readiness(monkeypatch):
    monkeypatch.delenv("CF_API_TOKEN", raising=False)
    with TestClient(api.app) as client:
        assert client.get("/health").is_success
        assert client.get("/ready").status_code == 503
        assert client.post("/api/chat", json={"question": "Hello"}).status_code == 503
        assert (
            client.post("/api/chat", json={"question": "x" * 40000}).status_code == 413
        )
        monkeypatch.setenv("CF_API_TOKEN", "test")
        monkeypatch.setenv("CF_ACCOUNT_ID", "test")
        api.app.state.provider = FakeModel()
        response = client.post("/api/chat", json={"question": "Who built this page?"})
        assert response.status_code == 200, response.text
        assert response.json()["sources"][0]["id"] == "login-page"
        assert client.post(
            "/api/timing",
            json={"request_id": response.json()["request_id"], "elapsed_ms": 300},
        ).is_success


async def test_provider_usage(monkeypatch, caplog):
    monkeypatch.setenv("CF_ACCOUNT_ID", "test")
    monkeypatch.setenv("CF_API_TOKEN", "test")

    def reply(request):
        payload = json.loads(request.content)
        assert payload["chat_template_kwargs"] == {"enable_thinking": False}
        assert request.extensions["timeout"]["read"] == 45
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"role": "assistant", "content": "private answer"}}
                ],
                "usage": {"prompt_tokens": 3000, "completion_tokens": 400},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        await Provider(client).complete(
            [{"role": "user", "content": "private question"}], [], 1
        )
    row = json.loads(caplog.records[-1].message)
    assert sum(row["cost_details"].values()) == pytest.approx(0.00042)
    assert "private" not in caplog.text


@pytest.mark.parametrize("final,outcome", [("login-page", "answered"), ("skills", "fallback")])
async def test_fenced_model_json_keeps_citation_validation(final, outcome):
    class FencedModel(FakeModel):
        async def complete(self, *args, **kwargs):
            message = await super().complete(*args, **kwargs)
            if message.get("content"):
                message["content"] = "```json\n" + message["content"] + "\n```"
            return message

    result, calls, tools = await run_turn(
        FencedModel(final), FakeTools(), [{}], "What is it?", [], ""
    )
    assert (calls, tools, result["outcome"]) == (2, 1, outcome)


@pytest.mark.parametrize("question", [
    "hi", "HI!", "hello there", "hey Nihad", "good morning",
    "thanks", "thank you so much!", "bye", "what can you do?", "who are you?",
])
async def test_conversation_needs_no_model_or_evidence(question):
    result, calls, tools = await run_turn(None, None, [], question, [], "")
    assert result["outcome"] == "conversation"
    assert result["sources"] == []
    assert calls == tools == 0
    assert "verify" not in result["answer"]


@pytest.mark.parametrize("question", [
    "Hi, which database does VK AutoMobiles use?",
    "Thanks, what skills does Nihad have?",
    "Who was the login page developed for?",
])
async def test_substantive_questions_keep_evidence_path(question):
    result, calls, tools = await run_turn(
        FakeModel(), FakeTools(), [{}], question, [], ""
    )
    assert result["outcome"] == "answered"
    assert calls == 2 and tools == 1 and result["sources"]
