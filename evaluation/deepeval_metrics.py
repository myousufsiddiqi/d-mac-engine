# evaluation/deepeval_metrics.py
"""DeepEval metrics and LLM evaluation wrapper for application assessment."""

import os
from typing import Dict, Any, List, Optional


def evaluate_with_deepeval(
    prompt: str,
    blueprint: Dict[str, Any],
    expected_entities: List[str],
    required_features: List[str]
) -> Dict[str, Any]:
    """
    Evaluates generated application against benchmark specification using DeepEval if available.
    If no judge LLM is available, cleanly marks the test as SKIPPED rather than fabricating scores.
    """
    evaluation_result = {
        "status": "SKIPPED",
        "metric_name": "RequirementSatisfactionMetric",
        "score": None,
        "passed": None,
        "reason": "DeepEval or Judge LLM provider not configured.",
        "judge_model": None,
        "entity_coverage_score": 0.0
    }

    # Calculate deterministic entity coverage first
    actual_entities = [e.get("name") if isinstance(e, dict) else str(e) for e in blueprint.get("entities", [])]
    actual_lower = [e.lower() for e in actual_entities]

    matched = [e for e in expected_entities if any(e.lower() in a or a in e.lower() for a in actual_lower)]
    coverage = len(matched) / len(expected_entities) if expected_entities else 1.0
    evaluation_result["entity_coverage_score"] = round(coverage, 2)

    # Check for DeepEval and an active judge API key
    openai_key = os.getenv("OPENAI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")

    if not (openai_key or groq_key):
        evaluation_result["reason"] = "No OpenAI or Groq API key available for LLM judge."
        return evaluation_result

    try:
        from deepeval.metrics import GEval
        from deepeval.test_case import LLMTestCase, LLMTestCaseParams

        input_text = f"User Request: {prompt}\nExpected Features: {', '.join(required_features)}"
        actual_output = (
            f"Generated Project: {blueprint.get('project_name')}\n"
            f"Generated Entities: {', '.join(actual_entities)}"
        )

        test_case = LLMTestCase(
            input=input_text,
            actual_output=actual_output
        )

        metric = GEval(
            name="RequirementSatisfaction",
            criteria=(
                "Determine how completely and accurately the generated application entities "
                "address the user request and required features."
            ),
            evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT],
            threshold=0.7
        )

        metric.measure(test_case)

        evaluation_result["status"] = "PASSED" if metric.is_successful() else "FAILED"
        evaluation_result["score"] = round(float(metric.score), 2)
        evaluation_result["passed"] = metric.is_successful()
        evaluation_result["reason"] = metric.reason
        evaluation_result["judge_model"] = getattr(metric, "model", "default")

    except ImportError:
        evaluation_result["reason"] = "DeepEval package not installed in environment."
    except Exception as e:
        evaluation_result["status"] = "ERROR"
        evaluation_result["reason"] = f"DeepEval evaluation error: {e}"

    return evaluation_result
