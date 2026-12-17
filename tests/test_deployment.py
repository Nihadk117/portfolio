"""Release checks must verify the exact commit and protect the deploy-hook secret."""

import httpx
import pytest

from ops import deploy as release


SHA = "a" * 40
BASE = "https://nihad-portfolio-api.onrender.com"
HOOK = "https://api.render.com/deploy/srv-test?key=private-test-key"


def chat_stream(answer):
    import json

    result = {"answer": answer, "outcome": "answered",
              "sources": [{"id": "repo-vk-automobiles"}], "request_id": "test"}
    return httpx.Response(200,
        headers={"access-control-allow-origin": "https://nihadk117.github.io"},
        text='event: delta\ndata: {"text":"VK"}\n\nevent: done\ndata: ' + json.dumps(result) + "\n\n",
    )


def test_waits_for_exact_revision_before_testing_chat(monkeypatch):
    monkeypatch.setattr(release.time, "sleep", lambda seconds: None)
    ready_calls = 0
    chat_calls = 0

    def handler(request):
        nonlocal ready_calls, chat_calls
        if request.url.host == "api.render.com":
            assert request.url.params["key"] == "private-test-key"
            assert request.url.params["ref"] == SHA
            return httpx.Response(200, json={"job": {"id": "deploy-test"}})
        if request.url.path == "/ready":
            ready_calls += 1
            return httpx.Response(200, json={"release": "old" if ready_calls == 1 else SHA})
        assert ready_calls == 2
        chat_calls += 1
        assert request.url.path == "/api/chat/stream"
        return chat_stream("VK AutoMobiles uses SQLite.")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        release.deploy(client, HOOK, BASE, SHA)
    assert chat_calls == 1


def test_hook_failure_keeps_secret_out_of_exception():
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(401)
    )) as client:
        with pytest.raises(RuntimeError) as caught:
            release.deploy(client, HOOK, BASE, SHA)
    assert "private-test-key" not in str(caught.value)
    assert caught.value.__suppress_context__


def test_release_rejects_answer_without_database_fact():
    def handler(request):
        if request.url.host == "api.render.com":
            return httpx.Response(200)
        if request.url.path == "/ready":
            return httpx.Response(200, json={"release": SHA})
        return chat_stream("It has a database.")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match="SQLite"):
            release.deploy(client, HOOK, BASE, SHA)


def test_readiness_identifies_render_revision(monkeypatch):
    from assistant_app.api import app, ready
    monkeypatch.delenv("RELEASE_SHA", raising=False)
    monkeypatch.setenv("RENDER_GIT_COMMIT", SHA)
    monkeypatch.setenv("CF_ACCOUNT_ID", "test")
    monkeypatch.setenv("CF_API_TOKEN", "test")
    monkeypatch.setattr(app.state, "session", object(), raising=False)
    import json
    assert json.loads(ready().body)["release"] == SHA
