"""Generate a private, standalone dashboard from backend JSON logs (stdin)."""

import html
import json
import math
import sys
from collections import Counter, defaultdict


def percentile(values, fraction):
    return sorted(values)[math.ceil(fraction * len(values)) - 1] if values else "—"


def render(lines):
    groups = defaultdict(list)
    for line in lines:
        try:
            row = json.loads(line)
            if isinstance(row, dict) and row.get("request_id"):
                groups[row["request_id"]].append(row)
        except ValueError:
            continue
    outcomes = Counter()
    latency = defaultdict(list)
    requests = []
    for rid, events in groups.items():
        root = next((e for e in events if e.get("event") == "chat"), {})
        if not root:
            continue
        outcome = root.get("outcome", "evaluation")
        outcomes[outcome] += 1
        latency[
            "First after process start"
            if root.get("first_after_start")
            else "Warm backend"
        ].append(root["elapsed_ms"])
        generations = [e for e in events if e.get("event") in {"gemma","qwen_local"}]
        calls = [
            e
            for e in events
            if e.get("event")
            in {"get_source", "search_portfolio", "baseline_retrieval"}
        ]
        cost = sum(sum(e.get("cost_details", {}).values()) for e in generations)
        complete = all("cost_details" in e for e in generations)
        for e in events:
            if e.get("event") in {
                "gemma",
                "hybrid_search",
                "get_source",
                "search_portfolio",
                "browser_timing",
            }:
                latency[e["event"]].append(e["elapsed_ms"])
        requests.append(
            (
                rid,
                outcome,
                root.get("release", ""),
                root.get("elapsed_ms"),
                len(generations),
                len(calls),
                sum(e.get("usage_details", {}).get("input", 0) for e in generations),
                sum(e.get("usage_details", {}).get("output", 0) for e in generations),
                f"${cost:.6f}" if complete else "incomplete",
                str(root.get("cited_ids", [])),
            )
        )

    def table(headers, rows):
        esc = lambda x: html.escape(str(x))
        return (
            "<table><tr>"
            + "".join("<th>" + esc(h) + "</th>" for h in headers)
            + "</tr>"
            + "".join(
                "<tr>" + "".join("<td>" + esc(v) + "</td>" for v in row) + "</tr>"
                for row in rows
            )
            + "</table>"
        )

    return (
        "<!doctype html><meta charset=utf-8><title>Portfolio operations</title>"
        "<style>body{font:15px system-ui;margin:3em;color:#18382a}table{border-collapse:collapse}td,th{padding:.6em;border:1px solid #ccd8cc;text-align:left}</style>"
        "<h1>Portfolio operations</h1><h2>Request outcomes</h2>"
        + table(["Outcome", "Count"], outcomes.items())
        + "<h2>Latency</h2>"
        + table(
            ["Stage", "Samples", "Median ms", "p95 ms"],
            [
                (k, len(v), percentile(v, 0.5), percentile(v, 0.95))
                for k, v in latency.items()
            ],
        )
        + "<h2>Requests</h2>"
        + table(
            [
                "Trace ID",
                "Outcome",
                "Release",
                "Backend ms",
                "Model calls",
                "Tool calls",
                "Known input tokens",
                "Known output tokens",
                "Estimated inference value",
                "Citations",
            ],
            requests,
        )
    )


if __name__ == "__main__":
    print(render(sys.stdin))
