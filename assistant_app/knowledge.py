"""PostgreSQL evidence storage shared by the ingestion job, API and MCP process."""
import json
import os
import re
from contextlib import nullcontext

import psycopg
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS portfolio_records (
 id text PRIMARY KEY, parent text NOT NULL, doc jsonb NOT NULL,
 fingerprint text NOT NULL, embedding vector(384) NOT NULL,
 words tsvector GENERATED ALWAYS AS
 (to_tsvector('english', coalesce(doc->>'title','') || ' ' || coalesce(doc->>'text',''))) STORED
);
CREATE INDEX IF NOT EXISTS portfolio_words ON portfolio_records USING gin(words);
CREATE INDEX IF NOT EXISTS portfolio_parent ON portfolio_records(parent);
CREATE TABLE IF NOT EXISTS portfolio_sync (
 version text PRIMARY KEY, completed_at timestamptz NOT NULL DEFAULT now(), records integer NOT NULL
);
ALTER TABLE portfolio_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE portfolio_sync ENABLE ROW LEVEL SECURITY;
"""

def enabled():
    return bool(os.getenv("DATABASE_URL"))

def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10, prepare_threshold=None)

# Read provenance and content in the same SQL statement so they share one snapshot.
PROVENANCE = """jsonb_build_object(
    'fingerprint', fingerprint,
    'snapshot', (SELECT version FROM portfolio_sync ORDER BY completed_at DESC LIMIT 1)
)"""

def source(key):
    with connect() as db:
        row = db.execute(f"SELECT doc || {PROVENANCE} FROM portfolio_records WHERE id=%s",(key,)).fetchone()
    return row[0] if row else None

def sources(ids):
    with connect() as db:
        by_id = dict(db.execute("SELECT id, doc FROM portfolio_records WHERE id=ANY(%s)",(ids,)))
    return [by_id[key] for key in ids if key in by_id]

def inventory():
    with connect() as db:
        return [row[0] for row in db.execute(f"SELECT doc || {PROVENANCE} FROM portfolio_records WHERE doc ? 'repo' ORDER BY lower(doc->>'repo')")]

def vector_text(v):
    return json.dumps(v.tolist(),separators=(",",":"))

def search(query, project, encoder, connection=None):
    vector = vector_text(next(encoder.embed([query])))
    terms = " OR ".join(re.findall(r"[a-z0-9]+",query.lower()))
    with (nullcontext(connection) if connection is not None else connect()) as db:
        rows = db.execute(f"""
            WITH candidates AS (
                SELECT doc || {PROVENANCE} AS doc, ts_rank_cd(words,websearch_to_tsquery('english',%s)) +
                    2 * ts_rank_cd(to_tsvector('english',doc->>'title'),websearch_to_tsquery('english',%s)) AS lexical,
                       embedding <=> %s::vector AS distance
                FROM portfolio_records WHERE (%s = '' OR parent = %s)
            ), ranks AS (
                SELECT *, row_number() OVER (ORDER BY lexical DESC, doc->>'id') AS kw,
                          row_number() OVER (ORDER BY distance, doc->>'id') AS sem
                FROM candidates
            )
            SELECT doc, (CASE WHEN lexical>0 THEN 1.0/(10+kw) ELSE 0 END
                        + 1.0/(10+sem)) AS score
            FROM ranks ORDER BY (doc->>'id' = %s AND doc ? 'repo') DESC, score DESC, distance LIMIT 4
        """,(terms,terms,vector,project,project,project)).fetchall()
    return [dict(doc,score=float(score)) for doc,score in rows]

def replace_snapshot(records, encoder, version):
    if len({record["id"] for record in records}) != len(records) or not records:
        raise ValueError("Snapshot must contain unique evidence records")
    import hashlib
    from .retrieval import REV
    model_key = REV + ":"
    with connect() as db:
        db.execute(SCHEMA)
        db.execute("SELECT pg_advisory_xact_lock(71174911)")
        old = {row[0]: row[1:] for row in db.execute(
            "SELECT id, fingerprint, doc->>'title', doc->>'text', embedding::text FROM portfolio_records"
        )}
        changed = []
        needs_embedding = []
        for doc in records:
            digest = model_key + hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
            existing = old.get(doc["id"])
            if existing and existing[0] == digest:
                continue
            changed.append((doc, digest, existing))
            if not existing or existing[1:3] != (doc["title"], doc["text"]) or not existing[0].startswith(model_key):
                needs_embedding.append(doc)

        vectors = {doc["id"]: vector_text(vector) for doc, vector in zip(
            needs_embedding, encoder.embed([doc["title"] + ". " + doc["text"] for doc in needs_embedding]),
            strict=True,
        )} if needs_embedding else {}
        for doc, digest, existing in changed:
            vector = vectors.get(doc["id"])
            if vector is None:
                vector = existing[3]
            db.execute("""INSERT INTO portfolio_records VALUES (%s,%s,%s,%s,%s::vector,DEFAULT)
                ON CONFLICT(id) DO UPDATE SET parent=excluded.parent,doc=excluded.doc,
                fingerprint=excluded.fingerprint,embedding=excluded.embedding""",
                (doc["id"], doc.get("parent", doc["id"]), Jsonb(doc), digest, vector))
        db.execute("DELETE FROM portfolio_records WHERE NOT (id=ANY(%s))",([d["id"] for d in records],))
        db.execute("INSERT INTO portfolio_sync(version,records) VALUES (%s,%s) ON CONFLICT(version) DO UPDATE SET completed_at=now()", (version,len(records)))
        expected = {record["id"] for record in records if record.get("repo")}
        actual = {row[0] for row in db.execute("SELECT id FROM portfolio_records WHERE doc ? 'repo'")}
        if actual != expected:
            raise RuntimeError("Candidate snapshot inventory failed validation")
        evidence = search("Which database stores billing and inventory?", "repo-vk-automobiles",
                          encoder, connection=db)
        if not any("sqlite" in row["text"].lower() and row["snapshot"] == version for row in evidence):
            raise RuntimeError("Candidate snapshot failed the VK AutoMobiles evidence check")
    return len(changed)

