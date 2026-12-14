# utils/repair_memory.py
"""Episodic Agent Memory (RAG) for self-repair loop using ChromaDB.

Stores past successful 'Error Trace -> Code Fix' incident pairs.
Queries the vector database when new errors are encountered to inject
proven past solutions into the repair prompt.
"""

import os
import uuid
import time
import hashlib
import numpy as np
from typing import Optional, Dict, Any

_client = None
_collection = None


def _get_embedding_class():
    from chromadb.api.types import EmbeddingFunction

    class FastIncidentEmbeddingFunction(EmbeddingFunction):
        def __init__(self):
            pass

        @staticmethod
        def name() -> str:
            return "fast_incident_embedding"

        def get_config(self) -> dict:
            return {"name": "fast_incident_embedding"}

        @staticmethod
        def build_from_config(config: dict):
            return FastIncidentEmbeddingFunction()

        def __call__(self, input: list) -> list:
            vectors = []
            for text in input:
                vec = np.zeros(128, dtype=np.float32)
                tokens = str(text).lower().split()
                for t in tokens:
                    digest = hashlib.md5(t.encode("utf-8")).hexdigest()
                    idx = int(digest[:8], 16) % 128
                    vec[idx] += 1.0
                norm = np.linalg.norm(vec)
                if norm > 0:
                    vec /= norm
                vectors.append(vec.tolist())
            return vectors

    return FastIncidentEmbeddingFunction


def get_memory_collection():
    """Lazily initialize persistent ChromaDB collection in outputs/repair_memory_db."""
    global _client, _collection
    if _collection is not None:
        return _collection

    db_dir = os.path.join("outputs", "repair_memory_db")
    os.makedirs(db_dir, exist_ok=True)

    try:
        import chromadb
        EmbeddingCls = _get_embedding_class()
        _client = chromadb.PersistentClient(path=db_dir)
        _collection = _client.get_or_create_collection(
            name="repair_episodes",
            embedding_function=EmbeddingCls()
        )
        return _collection
    except Exception as e:
        print(f"   [WARN] ChromaDB Episodic Memory notice: {e}")
        return None


def store_repair_solution(error_trace: str, code_fix: str, component: str = "general") -> bool:
    """Embed and store a successful Error -> Fix episode in vector memory."""
    if not error_trace or not code_fix:
        return False

    collection = get_memory_collection()
    if not collection:
        return False

    try:
        episode_id = f"fix_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        collection.add(
            documents=[error_trace.strip()],
            metadatas=[{
                "code_fix": code_fix.strip()[:3000],
                "component": component,
                "timestamp": str(time.time())
            }],
            ids=[episode_id]
        )
        print(f"   [MEMORY] Stored successful repair episode ({episode_id}) into vector memory.")
        return True
    except Exception as e:
        print(f"   [WARN] Failed to store repair episode: {e}")
        return False


def query_repair_solution(error_trace: str, top_k: int = 1) -> Optional[Dict[str, Any]]:
    """Query episodic memory for the most similar past error trace and its fix."""
    if not error_trace:
        return None

    collection = get_memory_collection()
    if not collection:
        return None

    try:
        count = collection.count()
        if count == 0:
            return None

        results = collection.query(
            query_texts=[error_trace.strip()],
            n_results=min(top_k, count)
        )

        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        if documents and metadatas:
            match = {
                "past_error": documents[0],
                "code_fix": metadatas[0].get("code_fix"),
                "component": metadatas[0].get("component"),
                "distance": distances[0] if distances else 0.0
            }
            print(f"   [MEMORY] Retrieved similar past incident for repair context (dist: {match['distance']:.3f}).")
            return match
    except Exception as e:
        print(f"   [WARN] Failed to query episodic memory: {e}")

    return None
