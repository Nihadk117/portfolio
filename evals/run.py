"""Run paired synthetic baseline/agent evaluations. Requires Cloudflare credentials."""

import asyncio
import json
import uuid
from pathlib import Path
from assistant_app.api import app, lifespan
from assistant_app.agent import run_turn
from assistant_app import telemetry


async def main():
    async with lifespan(app):
        for case in json.loads(Path("evals/questions.json").read_text()):
            question, expected, *project = case
            for baseline in [True, False]:
                telemetry.trace_id.set(uuid.uuid4().hex)
                with telemetry.observe(
                    "chat",
                    "agent",
                    mode="baseline" if baseline else "agent",
                    synthetic=True,
                ) as span:
                    async with asyncio.timeout(30):
                        answer, calls, tools = await run_turn(
                            app.state.provider,
                            app.state.session,
                            app.state.schemas,
                            question,
                            [],
                            next(iter(project), ""),
                            baseline,
                            synthetic=True,
                        )
                    passed = (
                        expected in answer["sources"]
                        if expected
                        else answer["outcome"] == "fallback"
                    )
                    span.update(
                        expected=expected,
                        cited_ids=answer["sources"],
                        passed=passed,
                        model_calls=calls,
                        tool_calls=tools,
                    )
                    print(
                        json.dumps(
                            {
                                "question": question,
                                "baseline": baseline,
                                "answer": answer,
                                "passed": passed,
                            }
                        )
                    )


if __name__ == "__main__":
    asyncio.run(main())
