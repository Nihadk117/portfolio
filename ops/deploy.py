"""Release a curated Docker Space build context, then test the deployed revision."""

import json
import os
import shutil
import tempfile
import time
from pathlib import Path
import httpx
from huggingface_hub import HfApi


def main():
    space = os.environ["HF_SPACE_ID"]
    sha = os.environ["RELEASE_SHA"]
    base = os.environ["PUBLIC_CHAT_API_URL"].rstrip("/")
    if not base.startswith("https://") or not base.endswith(".hf.space"):
        raise ValueError("Set PUBLIC_CHAT_API_URL to the production Space HTTPS origin")
    api = HfApi(token=os.environ["HF_TOKEN"])
    with tempfile.TemporaryDirectory() as name:
        dest = Path(name)
        for file in ["Dockerfile", "pyproject.toml", "uv.lock"]:
            shutil.copy(file, dest / file)
        for folder in ["assistant_app", "content"]:
            shutil.copytree(
                folder, dest / folder, ignore=shutil.ignore_patterns("__pycache__")
            )
        (dest / "README.md").write_text(
            "---\ntitle: Nihad Portfolio Assistant\nsdk: docker\napp_port: 7860\n---\n",
            encoding="utf8",
        )
        docker = dest / "Dockerfile"
        docker.write_text(
            docker.read_text().replace(
                "EXPOSE 7860", f"ENV RELEASE_SHA={sha}\nEXPOSE 7860"
            )
        )
        api.upload_folder(
            repo_id=space,
            repo_type="space",
            folder_path=name,
            commit_message="Release " + sha,
        )
    for _ in range(80):
        try:
            resp = httpx.get(base + "/ready", timeout=15)
            if resp.is_success and resp.json().get("release") == sha:
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(10)
    else:
        raise RuntimeError("New Space revision did not become ready")
    # The first question can include model warm-up. Record both samples for review.
    for sample in ("first_after_release", "repeat"):
        started = time.monotonic()
        reply = httpx.post(
            base + "/api/chat",
            json={"question": "Which database does VK AutoMobiles use?",
                  "project": "repo-vk-automobiles"},
            timeout=45,
        )
        reply.raise_for_status()
        result = reply.json()
        supported = any(source["id"] == "repo-vk-automobiles" or
                        "/vk-automobiles/blob/" in (source.get("url") or "").lower()
                        for source in result["sources"])
        if result["outcome"] != "answered" or "sqlite" not in result["answer"].lower() or not supported:
            raise RuntimeError("Deployed model failed the SQLite answer and citation check")
        print(json.dumps({"sample": sample, "request_id": result["request_id"],
                          "elapsed_ms": round((time.monotonic() - started) * 1000)}))


if __name__ == "__main__":
    main()
