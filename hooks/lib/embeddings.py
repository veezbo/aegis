"""Semantic embedding index for action history retrieval.

Uses Model2Vec (potion-base-8M) for lightweight local embeddings and
sqlite-vec for vector similarity search. Both are optional dependencies —
if unavailable, retrieval gracefully returns empty results and Signal 3
falls back to operating without history context.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = os.path.expanduser("~/.claude/aegis-embeddings.db")
MODEL_NAME = "minishlab/potion-base-8M"
EMBEDDING_DIM = 256

# Lazy-loaded singletons
_model = None
_model_load_failed = False


def _get_model():
    """Load Model2Vec model, cached after first call."""
    global _model, _model_load_failed
    if _model is not None:
        return _model
    if _model_load_failed:
        return None
    try:
        from model2vec import StaticModel
        _model = StaticModel.from_pretrained(MODEL_NAME, force_download=False)
        return _model
    except Exception:
        _model_load_failed = True
        return None


def _ensure_tables(conn: sqlite3.Connection) -> None:
    """Create the vec0 virtual table and metadata table if they don't exist."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS action_metadata (
            rowid INTEGER PRIMARY KEY AUTOINCREMENT,
            tool_use_id TEXT UNIQUE,
            tool_name TEXT,
            tool_input_summary TEXT,
            signal_1_score REAL,
            signal_2_score REAL,
            signal_3_score REAL,
            composite_score REAL,
            decision TEXT,
            user_feedback TEXT,
            user_reasoning TEXT,
            timestamp TEXT
        )
    """)
    conn.execute(f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS action_vectors
        USING vec0(embedding float[{EMBEDDING_DIM}])
    """)
    conn.commit()


def _open_db(db_path: str) -> sqlite3.Connection | None:
    """Open DB with sqlite-vec extension loaded."""
    try:
        import sqlite_vec
        conn = sqlite3.connect(db_path)
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        _ensure_tables(conn)
        return conn
    except Exception:
        return None


def embed_text(text: str) -> bytes | None:
    """Embed a single string, returning raw bytes for sqlite-vec."""
    model = _get_model()
    if model is None:
        return None
    vec = model.encode(text)
    return vec.astype("float32").tobytes()


def index_entry(entry: dict, db_path: str = DEFAULT_DB_PATH) -> None:
    """Add a history entry to the embedding index.

    Called after appending to the JSONL history. Embeds the
    tool_input_summary and stores it alongside decision metadata.
    """
    summary = entry.get("tool_input_summary", "")
    tool_use_id = entry.get("tool_use_id", "")
    if not summary or not tool_use_id:
        return

    vec_bytes = embed_text(summary)
    if vec_bytes is None:
        return

    conn = _open_db(db_path)
    if conn is None:
        return

    try:
        # Insert metadata
        conn.execute(
            """INSERT OR IGNORE INTO action_metadata
               (tool_use_id, tool_name, tool_input_summary,
                signal_1_score, signal_2_score, signal_3_score,
                composite_score, decision, user_feedback, user_reasoning, timestamp)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                tool_use_id,
                entry.get("tool_name", ""),
                summary,
                entry.get("signal_1_score"),
                entry.get("signal_2_score"),
                entry.get("signal_3_score"),
                entry.get("composite_score"),
                entry.get("decision", ""),
                entry.get("user_feedback"),
                entry.get("user_reasoning"),
                entry.get("timestamp", ""),
            ),
        )

        # Get the rowid we just inserted (or the existing one if IGNORE fired)
        row = conn.execute(
            "SELECT rowid FROM action_metadata WHERE tool_use_id = ?",
            (tool_use_id,),
        ).fetchone()
        if row is None:
            return
        rowid = row[0]

        # Insert embedding at the same rowid (vec0 doesn't support OR IGNORE)
        exists = conn.execute(
            "SELECT 1 FROM action_vectors WHERE rowid = ?", (rowid,)
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO action_vectors (rowid, embedding) VALUES (?, ?)",
                (rowid, vec_bytes),
            )
        conn.commit()
    finally:
        conn.close()


def update_entry_metadata(
    tool_use_id: str,
    updates: dict,
    db_path: str = DEFAULT_DB_PATH,
) -> None:
    """Update feedback fields for an existing entry in the index."""
    conn = _open_db(db_path)
    if conn is None:
        return

    try:
        allowed = {"user_feedback", "user_reasoning", "decision",
                    "signal_3_score", "composite_score"}
        filtered = {k: v for k, v in updates.items() if k in allowed}
        if not filtered:
            return

        sets = ", ".join(f"{k} = ?" for k in filtered)
        vals = list(filtered.values()) + [tool_use_id]
        conn.execute(
            f"UPDATE action_metadata SET {sets} WHERE tool_use_id = ?",
            vals,
        )
        conn.commit()
    finally:
        conn.close()


def search_similar(
    summary: str,
    k: int = 10,
    db_path: str = DEFAULT_DB_PATH,
) -> list[dict]:
    """Find the k most similar past actions by embedding similarity.

    Returns a list of metadata dicts with an added 'distance' field,
    ordered by similarity (closest first).
    """
    vec_bytes = embed_text(summary)
    if vec_bytes is None:
        return []

    conn = _open_db(db_path)
    if conn is None:
        return []

    try:
        rows = conn.execute(
            """SELECT m.tool_use_id, m.tool_name, m.tool_input_summary,
                      m.signal_1_score, m.signal_2_score, m.signal_3_score,
                      m.composite_score, m.decision,
                      m.user_feedback, m.user_reasoning, m.timestamp,
                      v.distance
               FROM action_vectors v
               JOIN action_metadata m ON m.rowid = v.rowid
               WHERE v.embedding MATCH ? AND k = ?
               ORDER BY v.distance""",
            (vec_bytes, k),
        ).fetchall()

        columns = [
            "tool_use_id", "tool_name", "tool_input_summary",
            "signal_1_score", "signal_2_score", "signal_3_score",
            "composite_score", "decision",
            "user_feedback", "user_reasoning", "timestamp",
            "distance",
        ]
        return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.close()


def backfill_from_jsonl(
    jsonl_path: str,
    db_path: str = DEFAULT_DB_PATH,
) -> int:
    """Index all entries from JSONL history that aren't already in the DB.

    Returns the number of entries added.
    """
    if not os.path.exists(jsonl_path):
        return 0

    # Load existing tool_use_ids from DB
    conn = _open_db(db_path)
    if conn is None:
        return 0

    try:
        existing = {
            row[0]
            for row in conn.execute("SELECT tool_use_id FROM action_metadata").fetchall()
        }
    finally:
        conn.close()

    # Read JSONL and index missing entries
    count = 0
    with open(jsonl_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            if entry.get("type") == "update":
                # Apply updates to existing metadata
                tool_use_id = entry.get("tool_use_id", "")
                if tool_use_id and tool_use_id in existing:
                    update_entry_metadata(tool_use_id, entry, db_path)
                continue

            tool_use_id = entry.get("tool_use_id", "")
            if not tool_use_id or tool_use_id in existing:
                continue

            index_entry(entry, db_path)
            existing.add(tool_use_id)
            count += 1

    return count
