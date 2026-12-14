# utils/model_router.py
"""Dynamic Model Router for D-MAC Engine.

Routes tasks dynamically based on cognitive complexity:
- FAST tier: Low-latency, high-throughput models (default: openai/gpt-oss-20b) for extraction, routes, and standard schemas.
- REASONING tier: Deep reasoning models (default: openai/gpt-oss-120b) for architecture planning, controllers, and repair.
"""

import os
from enum import Enum
from dotenv import load_dotenv

load_dotenv()


class ModelTier(str, Enum):
    FAST = "fast"
    REASONING = "reasoning"


def resolve_model(tier: ModelTier = ModelTier.FAST) -> str:
    """Resolve model ID from environment or return optimized tier defaults."""
    default_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    if tier == ModelTier.FAST:
        return os.getenv("GROQ_FAST_MODEL", "openai/gpt-oss-20b")
    elif tier == ModelTier.REASONING:
        return os.getenv("GROQ_REASONING_MODEL", default_model)
    return default_model
