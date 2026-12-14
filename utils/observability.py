# utils/observability.py
"""Enterprise Observability & LLMOps wrapper using Langfuse SDK.

Tracks agent traces, latency, token consumption, and model tiers
without blocking the real-time Flask SSE streaming pipeline.
"""

import os
import time
from typing import Optional, Dict, Any
from dotenv import load_dotenv

load_dotenv()

_langfuse_client = None
_client_initialized = False


def get_langfuse_client():
    """Lazily initialize Langfuse client with safe fallback if unconfigured."""
    global _langfuse_client, _client_initialized
    if _client_initialized:
        return _langfuse_client

    _client_initialized = True
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
    secret_key = os.getenv("LANGFUSE_SECRET_KEY")
    host = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")

    if not (public_key and secret_key):
        # Graceful no-op mode if credentials are not configured
        return None

    try:
        from langfuse import Langfuse
        _langfuse_client = Langfuse(
            public_key=public_key,
            secret_key=secret_key,
            host=host
        )
        print("   [OBSERVABILITY] Langfuse LLMOps tracking initialized.")
    except Exception as e:
        print(f"   [WARN] Langfuse initialization notice: {e}")
        _langfuse_client = None

    return _langfuse_client


class AgentSpan:
    """Context manager for tracing agent execution duration and status."""

    def __init__(self, trace, name: str, input_data: Any = None):
        self.trace = trace
        self.name = name
        self.input_data = input_data
        self.span = None
        self.start_time = None

    def __enter__(self):
        self.start_time = time.time()
        if self.trace and hasattr(self.trace, "span"):
            try:
                self.span = self.trace.span(
                    name=self.name,
                    input=self.input_data
                )
            except Exception:
                pass
        return self

    def end(self, output_data: Any = None, error: Optional[str] = None):
        duration = round(time.time() - (self.start_time or time.time()), 3)
        if self.span:
            try:
                self.span.end(
                    output=output_data,
                    level="ERROR" if error else "DEFAULT",
                    status_message=error,
                    metadata={"duration_seconds": duration}
                )
            except Exception:
                pass

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_val:
            self.end(error=str(exc_val))
        else:
            self.end()


def create_pipeline_trace(run_id: str, prompt: str, user_id: str = "dmac_operator"):
    """Create a root trace for a LangGraph generation run."""
    client = get_langfuse_client()
    if not client:
        return None
    try:
        return client.trace(
            id=run_id,
            name="Hybrid-Multi-Agent-Build",
            input={"prompt": prompt},
            user_id=user_id,
            metadata={"system": "Hybrid Multi-Agent Website Builder"}
        )
    except Exception as e:
        print(f"   [WARN] Observability trace creation notice: {e}")
        return None


def record_llm_generation(
    trace,
    name: str,
    model: str,
    prompt: Any,
    output: Any,
    usage: Optional[Dict[str, int]] = None,
    latency_seconds: Optional[float] = None
):
    """Log model generation metadata, token count, and latency."""
    if not trace or not hasattr(trace, "generation"):
        return
    try:
        trace.generation(
            name=name,
            model=model,
            input=prompt,
            output=output,
            usage=usage or {},
            metadata={"latency_seconds": latency_seconds}
        )
    except Exception:
        pass


def flush_observability():
    """Flush pending Langfuse telemetry queues."""
    client = get_langfuse_client()
    if client and hasattr(client, "flush"):
        try:
            client.flush()
        except Exception:
            pass
