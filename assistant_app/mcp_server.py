from functools import lru_cache
from mcp.server.fastmcp import Context, FastMCP
from pydantic import BaseModel, Field
from typing import Annotated
from .catalog import RECORDS
from .retrieval import Index
from . import telemetry
from . import knowledge
from .retrieval import encoder

server = FastMCP("portfolio-evidence")
index = lru_cache(maxsize=1)(Index)
query_encoder = lru_cache(maxsize=1)(encoder)


class Evidence(BaseModel):
    result: list[dict]


def instrument(ctx, name):
    meta = ctx.request_context.meta
    parent = getattr(meta, "portfolio_trace", None)
    if parent:
        telemetry.trace_id.set(parent["trace_id"])
    return telemetry.observe(name, "retriever", parent=parent)


def provenance(rows):
    return [{key: row[key] for key in ("id", "revision", "fingerprint", "snapshot") if key in row}
            for row in rows]


@server.tool()
def search_portfolio(
    query: Annotated[str, Field(min_length=1, max_length=1200)],
    ctx: Context,
    project_id: str = "",
) -> Evidence:
    """Retrieve relevant public portfolio passages and their stable source IDs."""
    with instrument(ctx, "hybrid_search") as span:
        rows = knowledge.search(query, project_id, query_encoder()) if knowledge.enabled() else index().search(query, project_id)
        span["evidence_versions"] = provenance(rows)
        span["source_ids"] = [r["id"] for r in rows]
        return Evidence(result=rows)


@server.tool()
def get_source(source_id: str, ctx: Context) -> Evidence:
    """Read the public portfolio section identified by its exact source ID."""
    with instrument(ctx, "source_lookup") as span:
        row = knowledge.source(source_id) if knowledge.enabled() else RECORDS.get(source_id)
        span["evidence_versions"] = provenance([row] if row else [])
        return Evidence(result=[row] if row else [])


if __name__ == "__main__":
    telemetry.setup()
    index()
    server.run(transport="stdio")
