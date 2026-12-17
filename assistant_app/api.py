import asyncio
from collections import OrderedDict, deque
from contextlib import AsyncExitStack, asynccontextmanager
import hashlib
import json
import os
import secrets
import sys
import time
import uuid
from typing import Literal

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel, Field

from . import telemetry
from . import knowledge
from .agent import Provider, run_turn
from .catalog import RECORDS, VERSION


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1200)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1200, pattern=r"\S")
    project: str = Field(default="", max_length=64)
    history: list[Message] = Field(default_factory=list, max_length=4)
    session_id: str = Field(default="", pattern=r"^[0-9a-f]{32}$")


class Timing(BaseModel):
    request_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    elapsed_ms: int = Field(ge=0, le=180000)


@asynccontextmanager
async def tool_session():
    if knowledge.enabled():
        from mcp.shared.memory import create_connected_server_and_client_session
        from .mcp_server import server
        async with create_connected_server_and_client_session(server) as session:
            yield session
        return
    async with AsyncExitStack() as stack:
        streams = await stack.enter_async_context(
            stdio_client(
                StdioServerParameters(
                    command=sys.executable,
                    args=["-m", "assistant_app.mcp_server"],
                    env={
                        k: v
                        for k, v in os.environ.items()
                        if k.startswith("LANGFUSE_") or k in {"APP_ENV", "RELEASE_SHA"}
                    },
                )
            )
        )
        session = await stack.enter_async_context(ClientSession(*streams))
        await session.initialize()
        yield session


@asynccontextmanager
async def lifespan(app):
    telemetry.setup()
    async with AsyncExitStack() as stack:
        session = await stack.enter_async_context(tool_session())
        tools = (await session.list_tools()).tools
        app.state.schemas = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.inputSchema,
                },
            }
            for t in tools
        ]
        app.state.session = session
        app.state.provider = Provider(
            await stack.enter_async_context(httpx.AsyncClient(timeout=20))
        )
        yield
    if telemetry.client:
        telemetry.client.shutdown()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("SITE_ORIGINS", "https://nihadk117.github.io").split(","),
    allow_methods=["POST", "GET"],
    allow_headers=["Content-Type"],
)
gate = asyncio.Semaphore(4)
visits = OrderedDict()
timings = OrderedDict()
salt = secrets.token_bytes(16)
first_turn = True


@app.middleware("http")
async def body_limit(request: Request, call_next):
    if request.method == "POST":
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 32768:
                return JSONResponse({"detail": "Request too large"}, 413)
            body.extend(chunk)
        request._body = bytes(body)
    return await call_next(request)


@app.get("/health")
def health():
    return {"status": "ok", "index": VERSION}


@app.get("/ready")
def ready():
    ok = bool(
        getattr(app.state, "session", None)
        and (os.getenv("PORTFOLIO_LOCAL_LLM") == "1" or (os.getenv("CF_API_TOKEN") and os.getenv("CF_ACCOUNT_ID")))
        and os.getenv("CHAT_ENABLED", "1") == "1"
    )
    return JSONResponse(
        {"ready": ok, "release": os.getenv("RELEASE_SHA") or os.getenv("RENDER_GIT_COMMIT", "local")}, 200 if ok else 503
    )


@app.post("/api/chat")
async def chat(q: Question, request: Request):
    return await chat_turn(q, request)


@app.post("/api/chat/stream")
async def chat_stream(q: Question, request: Request):
    async def events():
        queue = asyncio.Queue()

        async def produce():
            try:
                response = await chat_turn(q, request, queue.put_nowait)
                if isinstance(response, JSONResponse):
                    queue.put_nowait(("error", json.loads(response.body)))
                else:
                    queue.put_nowait(("done", response))
            except Exception:
                queue.put_nowait(("error", {"detail": "assistant_error"}))

        task = asyncio.create_task(produce())
        try:
            while True:
                event, data = await queue.get()
                yield f"event: {event}\ndata: {json.dumps(data)}\n\n"
                if event in {"error", "done"}:
                    break
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform",
                                      "X-Accel-Buffering": "no"})


async def chat_turn(q, request, enqueue=None):
    global first_turn
    rid = uuid.uuid4().hex
    token = telemetry.trace_id.set(rid)
    totals = dict(
        attempted_calls=0,
        metered_calls=0,
        input_tokens=0,
        output_tokens=0,
        estimated_usd=0.0,
    )
    usage_token = telemetry.accounting.set(totals)
    try:
        with telemetry.observe(
            "chat",
            "agent",
            index_version=VERSION,
            first_after_start=first_turn,
            release=os.getenv("RELEASE_SHA") or os.getenv("RENDER_GIT_COMMIT", "local"),
            session_id=q.session_id,
        ) as span:
            first_turn = False
            started = time.monotonic()

            def emit(event, data):
                if event == "delta" and "first_answer_ms" not in span:
                    span["first_answer_ms"] = round((time.monotonic() - started) * 1000)
                enqueue((event, data))

            if enqueue:
                emit("start", {"request_id": rid})

            def failure(code, why):
                span["outcome"] = why
                span.update(totals)
                telemetry.alert(why)
                return JSONResponse({"request_id": rid, "detail": why}, code)

            if q.project and q.project not in RECORDS:
                return failure(422, "unknown_project")
            if ready().status_code != 200:
                return failure(503, "offline")
            peer = hashlib.blake2s(request.client.host.encode(), key=salt).hexdigest()
            now = time.monotonic()
            recent = visits.setdefault(peer, deque())
            visits.move_to_end(peer)
            while recent and now - recent[0] >= 60:
                recent.popleft()
            if len(visits) > 4096:
                visits.popitem(last=False)
            if len(recent) >= 6 or gate.locked():
                return failure(429, "rate_limited")
            recent.append(now)
            async with gate:
                try:
                    local = os.getenv("PORTFOLIO_LOCAL_LLM") == "1"
                    async with asyncio.timeout(85 if local else 75):
                        result, calls, tools = await run_turn(
                            app.state.provider,
                            app.state.session,
                            app.state.schemas,
                            q.question,
                            [m.model_dump() for m in q.history],
                            q.project,
                            baseline=local,
                            emit=emit if enqueue else None,
                        )
                except asyncio.CancelledError:
                    span.update(outcome="cancelled", **totals)
                    raise
                except httpx.HTTPStatusError as error:
                    return failure(
                        503,
                        "provider_quota"
                        if error.response.status_code == 429
                        else "provider_error",
                    )
                except (TimeoutError, httpx.TimeoutException):
                    return failure(504, "timeout")
                except Exception as error:
                    span["error_type"] = type(error).__name__
                    return failure(503, "assistant_error")
            span.update(
                outcome=result["outcome"],
                model_calls=calls,
                tool_calls=tools,
                cited_ids=result["sources"],
            )
            span.update(totals)
            timings[rid] = now
            if len(timings) > 2048:
                timings.popitem(last=False)
            return {
                **result,
                "model": ("Qwen2.5-1.5B-Instruct · local" if local else "Gemma 4 · Cloudflare") if calls and result["outcome"] == "answered" else None,
                "sources": [
                    {"id": row["id"], "title": row["title"], "url": row.get("url") or row.get("repoUrl")}
                    for row in (await asyncio.to_thread(knowledge.sources, result["sources"])
                                if knowledge.enabled() else [RECORDS[i] for i in result["sources"]])
                ],
                "request_id": rid,
            }
    finally:
        telemetry.accounting.reset(usage_token)
        telemetry.trace_id.reset(token)


@app.post("/api/timing")
async def timing(data: Timing):
    started = timings.pop(data.request_id, None)
    if started is not None and time.monotonic() - started < 180:
        telemetry.log.info(
            '{"event":"browser_timing","request_id":"%s","elapsed_ms":%d}',
            data.request_id,
            data.elapsed_ms,
        )
    return {"ok": True}
