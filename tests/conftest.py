import hashlib
import sys
import types
from pathlib import Path

import numpy as np
import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import kb  # noqa: E402  (needs the path above)
import llm_cache  # noqa: E402


def postgres_is_up():
    try:
        psycopg.connect(kb.DB_URL, connect_timeout=2).close()
        return True
    except psycopg.OperationalError:
        return False


needs_postgres = pytest.mark.skipif(not postgres_is_up(), reason="docker compose up -d postgres")


def fake_vectors(texts):
    """Stand-in embeddings: the same text always gets the same unit vector. No model download in tests."""
    vectors = []
    for text in texts:
        seed = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
        vector = np.random.default_rng(seed).normal(size=kb.DIMENSIONS)
        vectors.append(vector / np.linalg.norm(vector))
    return np.array(vectors, dtype=np.float32)


def fake_chat(replies):
    def chat(messages, tools=None, reasoning=True):
        replies.append(messages[0]["content"])
        message = types.SimpleNamespace(content=f"context {len(replies)}")
        return message, {"cost": 0.0001}
    return chat


def model_is_cached(name):
    """Tests that need a real model run only if it is already downloaded: tests never download."""
    from huggingface_hub import try_to_load_from_cache
    return isinstance(try_to_load_from_cache(name, "config.json"), str)


@pytest.fixture
def kb_schema(monkeypatch, tmp_path):
    """Our own schema and cache folder, so the test never touches the real policy tables or saved answers."""
    monkeypatch.setattr(kb, "embed_documents", fake_vectors)
    monkeypatch.setattr(llm_cache, "CACHE_DIR", tmp_path / "cache")
    conn = kb.connect()
    conn.execute("DROP SCHEMA IF EXISTS kb_test CASCADE")
    conn.execute("CREATE SCHEMA kb_test")
    conn.execute("SET search_path TO kb_test, public")
    yield conn
    conn.execute("DROP SCHEMA kb_test CASCADE")
    conn.close()
