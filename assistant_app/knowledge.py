"""PostgreSQL evidence storage shared by the ingestion job, API and MCP process."""
import json
import os
import re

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

def search(query, project, encoder):
    vector = vector_text(next(encoder.embed([query])))
    terms = " OR ".join(re.findall(r"[a-z0-9]+",query.lower()))
    with connect() as db:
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
    import hashlib
    from .retrieval import REV
    with connect() as db:
        db.execute(SCHEMA)
        db.execute("SELECT pg_advisory_xact_lock(71174911)")
        old = dict(db.execute("SELECT id,fingerprint FROM portfolio_records"))
        changed = []
        for doc in records:
            digest = hashlib.sha256((REV+json.dumps(doc,sort_keys=True)).encode()).hexdigest()
            if old.get(doc["id"]) != digest:
                changed.append((doc,digest))
        if changed:
            vectors = encoder.embed([d["title"]+". "+d["text"] for d,_ in changed])
            for (doc,digest),v in zip(changed,vectors,strict=True):
                db.execute("""INSERT INTO portfolio_records VALUES (%s,%s,%s,%s,%s::vector,DEFAULT)
                    ON CONFLICT(id) DO UPDATE SET parent=excluded.parent,doc=excluded.doc,
                    fingerprint=excluded.fingerprint,embedding=excluded.embedding""",
                    (doc["id"],doc.get("parent",doc["id"]),Jsonb(doc),digest,vector_text(v)))
        db.execute("DELETE FROM portfolio_records WHERE NOT (id=ANY(%s))",([d["id"] for d in records],))
        db.execute("INSERT INTO portfolio_sync(version,records) VALUES (%s,%s) ON CONFLICT(version) DO UPDATE SET completed_at=now()", (version,len(records)))
    return len(changed)

