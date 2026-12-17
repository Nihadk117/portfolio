"""Deploy the tested Git revision to Render and verify a cited answer."""

import json
import os
import re
import time

import httpx


def deploy(client, hook, base, sha, wait_seconds=900):
    hook_url = httpx.URL(hook)
    base_url = httpx.URL(base)
    if (
        hook_url.scheme != "https"
        or hook_url.host != "api.render.com"
        or not hook_url.path.startswith("/deploy/srv-")
        or not hook_url.params.get("key")
    ):
        raise ValueError("Configure a Render deploy hook in RENDER_DEPLOY_HOOK_URL")
    if (
        base_url.scheme != "https"
        or not base_url.host.endswith(".onrender.com")
        or base_url.path not in ("", "/")
        or base_url.query
    ):
        raise ValueError("Set PUBLIC_CHAT_API_URL to the Render HTTPS origin")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("RELEASE_SHA must identify the exact Git commit")
    # Keep the hook key in the URL, but never print it in logs or exceptions.
    try:
        response = client.post(hook_url.copy_merge_params({"ref": sha}))
        response.raise_for_status()
    except httpx.HTTPError:
        raise RuntimeError("Render rejected the deployment request") from None

    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        try:
            response = client.get(base + "/ready")
            if response.is_success and response.json().get("release") == sha:
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(10)
    else:
        raise RuntimeError("The requested Render revision did not become ready")

    started = time.monotonic()
    try:
        with client.stream(
            "POST", base + "/api/chat/stream",
            json={"question": "Which database does VK AutoMobiles use?",
                  "project": "repo-vk-automobiles"},
            headers={"Origin": "https://nihadk117.github.io"},
            timeout=95,
        ) as reply:
            reply.raise_for_status()
            if reply.headers.get("access-control-allow-origin") != "https://nihadk117.github.io":
                raise RuntimeError("The deployed stream does not allow the site origin")
            event = ""
            first_delta = None
            result = {}
            for line in reply.iter_lines():
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: ") and event == "delta" and first_delta is None:
                    first_delta = time.monotonic()
                elif line.startswith("data: ") and event == "done":
                    result = json.loads(line[6:])
                    break
    except (httpx.HTTPError, ValueError):
        raise RuntimeError("The deployed chat stream failed its smoke test") from None
    supported = any(
        source["id"] == "repo-vk-automobiles"
        or "/vk-automobiles/blob/" in (source.get("url") or "").lower()
        for source in result.get("sources", [])
    )
    if (first_delta is None or result.get("outcome") != "answered"
        or "sqlite" not in result.get("answer", "").lower() or not supported):
        raise RuntimeError("The deployed stream failed the SQLite answer and citation check")
    print(json.dumps({"request_id": result["request_id"],
                      "first_delta_ms": round((first_delta - started) * 1000),
                      "elapsed_ms": round((time.monotonic() - started) * 1000)}))


def main():
    with httpx.Client(timeout=20) as client:
        deploy(client, os.environ["RENDER_DEPLOY_HOOK_URL"],
               os.environ["PUBLIC_CHAT_API_URL"].rstrip("/"),
               os.environ["RELEASE_SHA"])


if __name__ == "__main__":
    main()
