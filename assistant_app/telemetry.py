"""Only pass allowlisted metadata here. Public prompts, tool arguments and answers stay out of traces."""

import contextlib
import contextvars
import json
import logging
import os
import time
from collections import deque
from langfuse import Langfuse

log = logging.getLogger("portfolio")
log.setLevel(logging.INFO)
if not log.handlers:
    log.addHandler(logging.StreamHandler())
trace_id = contextvars.ContextVar("trace_id", default="")
client = None
accounting = contextvars.ContextVar("accounting", default=None)
failures = deque(maxlen=3)


def account(i, o, local=False):
    totals = accounting.get()
    if totals is not None:
        totals["metered_calls"] += 1
        totals["input_tokens"] += i
        totals["output_tokens"] += o
        if not local:
            totals["estimated_usd"] += (i * 0.10 + o * 0.30) / 1e6


def alert(outcome):
    if outcome in {"provider_error", "provider_quota", "assistant_error", "timeout"}:
        failures.append(time.monotonic())
        if outcome == "provider_quota" or (
            len(failures) == 3 and failures[-1] - failures[0] < 300
        ):
            event("operations_alert", severity="error", reason=outcome)


def setup():
    global client
    if os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"):
        client = Langfuse(
            environment=os.getenv("APP_ENV", "production"),
            release=os.getenv("RELEASE_SHA") or os.getenv("RENDER_GIT_COMMIT", "local"),
            should_export_span=lambda span: span.instrumentation_scope.name.startswith(
                "langfuse"
            ),
        )


def event(name, **fields):
    log.info(
        json.dumps(
            dict(
                event=name, timestamp=time.time(), request_id=trace_id.get(), **fields
            ),
            default=str,
        )
    )


@contextlib.contextmanager
def observe(name, kind="span", model=None, parent=None, **meta):
    start = time.monotonic()
    fields = {}
    with contextlib.ExitStack() as stack:
        obs = None
        if client:
            try:
                obs = stack.enter_context(
                    client.start_as_current_observation(
                        name=name,
                        as_type=kind,
                        model=model,
                        metadata=meta,
                        trace_context=parent
                        or ({"trace_id": trace_id.get()} if name == "chat" else None),
                    )
                )
            except Exception:
                event("telemetry_error")
        try:
            yield fields
        except BaseException as error:
            fields["error"] = type(error).__name__
            raise
        finally:
            if obs:
                try:
                    updates = {
                        k: fields[k]
                        for k in ("usage_details", "cost_details", "input", "output")
                        if k in fields
                    }
                    obs.update(
                        **updates,
                        metadata={
                            **meta,
                            **{k: v for k, v in fields.items() if k not in updates},
                        },
                        level="ERROR" if "error" in fields else "DEFAULT",
                    )
                except Exception:
                    event("telemetry_error")
            # Prevent exception messages containing inputs from entering SDK exception events.
            try:
                stack.close()
            except Exception:
                event("telemetry_error")
            event(
                name,
                elapsed_ms=round((time.monotonic() - start) * 1000),
                **meta,
                **{k: v for k, v in fields.items() if k not in {"input", "output"}},
            )


def mcp_meta():
    ctx = {"trace_id": trace_id.get()}
    if client and client.get_current_observation_id():
        ctx["parent_span_id"] = client.get_current_observation_id()
    return {"portfolio_trace": ctx} if ctx["trace_id"] else {}
