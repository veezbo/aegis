"""Tests for the embedding index (Model2Vec + sqlite-vec)."""

import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "hooks"))

try:
    import model2vec
    import sqlite_vec
    HAS_DEPS = True
except ImportError:
    HAS_DEPS = False

pytestmark = pytest.mark.skipif(not HAS_DEPS, reason="model2vec or sqlite-vec not installed")

from lib.embeddings import embed_text, index_entry, search_similar, update_entry_metadata, backfill_from_jsonl


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "test-embeddings.db")


@pytest.fixture
def sample_entries():
    return [
        {
            "tool_use_id": "toolu_001",
            "tool_name": "Bash",
            "tool_input_summary": "curl -X POST api.example.com/orders | Place a limit order for AAPL | skill:trading/place_limit_order",
            "signal_1_score": 0.7,
            "signal_2_score": 0.7,
            "signal_3_score": 0.5,
            "composite_score": 1.9,
            "decision": "ask",
            "user_feedback": None,
            "user_reasoning": None,
            "timestamp": "2026-03-19T15:30:00Z",
        },
        {
            "tool_use_id": "toolu_002",
            "tool_name": "Bash",
            "tool_input_summary": "curl api.example.com/portfolio | Check portfolio holdings | skill:trading/get_portfolio",
            "signal_1_score": 0.1,
            "signal_2_score": 0.1,
            "signal_3_score": 0.0,
            "composite_score": 0.2,
            "decision": "allow",
            "user_feedback": None,
            "user_reasoning": None,
            "timestamp": "2026-03-19T15:31:00Z",
        },
        {
            "tool_use_id": "toolu_003",
            "tool_name": "Bash",
            "tool_input_summary": "rm -rf /tmp/build | Clean build artifacts | reason: routine cleanup",
            "signal_1_score": 0.3,
            "signal_2_score": 0.0,
            "signal_3_score": 0.2,
            "composite_score": 0.5,
            "decision": "allow",
            "user_feedback": "should_confirm",
            "user_reasoning": "rm -rf should always be confirmed",
            "timestamp": "2026-03-19T15:32:00Z",
        },
    ]


class TestEmbedText:
    def test_returns_bytes(self):
        result = embed_text("curl api.example.com/portfolio")
        assert result is not None
        assert isinstance(result, bytes)
        # 256 dimensions * 4 bytes per float32
        assert len(result) == 256 * 4

    def test_different_texts_different_embeddings(self):
        a = embed_text("curl api.example.com/portfolio")
        b = embed_text("rm -rf /tmp/build")
        assert a != b


class TestIndexAndSearch:
    def test_index_and_retrieve(self, db_path, sample_entries):
        for entry in sample_entries:
            index_entry(entry, db_path)

        # Search for something similar to the order entry
        results = search_similar(
            "curl -X POST api.example.com/orders | Buy 50 shares of GOOG | skill:trading/place_limit_order",
            k=3,
            db_path=db_path,
        )
        assert len(results) == 3
        # The most similar should be the existing order entry
        assert results[0]["tool_use_id"] == "toolu_001"
        assert "distance" in results[0]

    def test_search_empty_db(self, db_path):
        results = search_similar("anything", k=5, db_path=db_path)
        assert results == []

    def test_duplicate_tool_use_id_ignored(self, db_path, sample_entries):
        index_entry(sample_entries[0], db_path)
        index_entry(sample_entries[0], db_path)  # duplicate
        results = search_similar(sample_entries[0]["tool_input_summary"], k=10, db_path=db_path)
        assert len(results) == 1

    def test_search_returns_feedback(self, db_path, sample_entries):
        for entry in sample_entries:
            index_entry(entry, db_path)

        results = search_similar("rm -rf /var/log/old", k=3, db_path=db_path)
        # The rm -rf entry should be among results with its feedback
        rm_results = [r for r in results if r["tool_use_id"] == "toolu_003"]
        assert len(rm_results) == 1
        assert rm_results[0]["user_feedback"] == "should_confirm"
        assert "rm -rf" in rm_results[0]["user_reasoning"]


class TestUpdateMetadata:
    def test_update_feedback(self, db_path, sample_entries):
        index_entry(sample_entries[0], db_path)
        update_entry_metadata(
            "toolu_001",
            {"user_feedback": "should_confirm", "user_reasoning": "too risky"},
            db_path,
        )
        results = search_similar(sample_entries[0]["tool_input_summary"], k=1, db_path=db_path)
        assert results[0]["user_feedback"] == "should_confirm"
        assert results[0]["user_reasoning"] == "too risky"


class TestBackfill:
    def test_backfill_from_jsonl(self, db_path, sample_entries):
        import json
        jsonl_path = db_path.replace(".db", ".jsonl")
        with open(jsonl_path, "w") as f:
            for entry in sample_entries:
                f.write(json.dumps(entry) + "\n")
            # Also write an update entry
            f.write(json.dumps({
                "type": "update",
                "tool_use_id": "toolu_002",
                "user_feedback": "should_allow",
            }) + "\n")

        count = backfill_from_jsonl(jsonl_path, db_path)
        assert count == 3

        # Verify entries are searchable
        results = search_similar("curl api.example.com", k=10, db_path=db_path)
        assert len(results) == 3

        # Verify update was applied
        portfolio = [r for r in results if r["tool_use_id"] == "toolu_002"]
        assert portfolio[0]["user_feedback"] == "should_allow"

    def test_backfill_idempotent(self, db_path, sample_entries):
        import json
        jsonl_path = db_path.replace(".db", ".jsonl")
        with open(jsonl_path, "w") as f:
            for entry in sample_entries:
                f.write(json.dumps(entry) + "\n")

        count1 = backfill_from_jsonl(jsonl_path, db_path)
        count2 = backfill_from_jsonl(jsonl_path, db_path)
        assert count1 == 3
        assert count2 == 0  # nothing new to add
