# evaluation/benchmark_runner.py
"""Automated, isolated evaluation runner for the 10-prompt benchmark dataset."""

import os
import sys
import json
import csv
import time
import shutil
from datetime import datetime
from typing import Dict, Any, List

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from evaluation.dataset import BENCHMARK_PROMPTS
from evaluation.deterministic_checks import (
    check_requirements_contract,
    check_blueprint_contract,
    check_prisma_schema_file,
    check_backend_files,
    check_frontend_files,
    test_backend_runtime_and_crud
)
from evaluation.deepeval_metrics import evaluate_with_deepeval
from orchestrator.langgraph_workflow import build_workflow_graph


def run_single_benchmark_case(case: Dict[str, Any], runs_dir: str = "evaluation/runs") -> Dict[str, Any]:
    """Execute end-to-end generation and deterministic verification for a single benchmark prompt."""
    case_id = case["id"]
    prompt = case["prompt"]
    timestamp = datetime.now().isoformat()
    start_time = time.time()

    print(f"\n{'='*70}")
    print(f"[BENCHMARK] Running: {case_id} ({case['category']})")
    print(f"Prompt: {prompt}")
    print(f"{'='*70}")

    case_run_dir = os.path.join(runs_dir, case_id)
    os.makedirs(case_run_dir, exist_ok=True)

    # Initial state
    record = {
        "id": case_id,
        "category": case["category"],
        "prompt": prompt,
        "timestamp": timestamp,
        "duration_seconds": 0.0,
        "requirements_valid": False,
        "blueprint_valid": False,
        "prisma_schema_valid": False,
        "backend_structure_valid": False,
        "frontend_structure_valid": False,
        "backend_health_passed": False,
        "crud_passed": False,
        "first_pass_success": False,
        "final_success": False,
        "deepeval_status": "SKIPPED",
        "deepeval_score": None,
        "entity_coverage": 0.0,
        "errors": []
    }

    try:
        # Build LangGraph workflow with isolated launch
        graph = build_workflow_graph()
        initial_state = {
            "run_id": f"eval_{case_id}_{int(start_time)}",
            "prompt": prompt,
            "enable_testing": False,
            "isolated_run": True,  # Disables interactive browser auto-open
            "errors": []
        }

        # Run graph
        final_state = graph.invoke(initial_state)

        record["duration_seconds"] = round(time.time() - start_time, 2)

        requirements = final_state.get("requirements", {})
        blueprint = final_state.get("blueprint", {})

        # 1. Requirements check
        req_ok, req_errs = check_requirements_contract(requirements)
        record["requirements_valid"] = req_ok
        if not req_ok:
            record["errors"].extend(req_errs)

        # 2. Blueprint check
        bp_ok, bp_errs = check_blueprint_contract(blueprint)
        record["blueprint_valid"] = bp_ok
        if not bp_ok:
            record["errors"].extend(bp_errs)

        # 3. Prisma schema check
        prisma_path = os.path.join("generated", "backend", "prisma", "schema.prisma")
        prisma_ok, prisma_errs = check_prisma_schema_file(prisma_path, blueprint)
        record["prisma_schema_valid"] = prisma_ok
        if not prisma_ok:
            record["errors"].extend(prisma_errs)

        # 4. Backend structure check
        back_ok, back_errs = check_backend_files(os.path.join("generated", "backend"), blueprint)
        record["backend_structure_valid"] = back_ok
        if not back_ok:
            record["errors"].extend(back_errs)

        # 5. Frontend structure check
        front_ok, front_errs = check_frontend_files(os.path.join("generated", "frontend"), blueprint)
        record["frontend_structure_valid"] = front_ok
        if not front_ok:
            record["errors"].extend(front_errs)

        # 6. DeepEval evaluation
        de_res = evaluate_with_deepeval(
            prompt=prompt,
            blueprint=blueprint,
            expected_entities=case.get("expected_entities", []),
            required_features=case.get("required_features", [])
        )
        record["deepeval_status"] = de_res.get("status", "SKIPPED")
        record["deepeval_score"] = de_res.get("score")
        record["entity_coverage"] = de_res.get("entity_coverage_score", 0.0)

        # Determine success
        all_static_passed = req_ok and bp_ok and prisma_ok and back_ok and front_ok
        record["first_pass_success"] = all_static_passed
        record["final_success"] = all_static_passed

        # Save run snapshot
        with open(os.path.join(case_run_dir, "run_record.json"), "w", encoding="utf-8") as f:
            json.dump(record, f, indent=2)

    except Exception as e:
        record["duration_seconds"] = round(time.time() - start_time, 2)
        record["errors"].append(f"Pipeline execution crash: {e}")
        record["final_success"] = False

    return record


def run_full_benchmark(limit: int = None) -> Dict[str, Any]:
    """Execute the complete 10-prompt benchmark suite and generate persistent reports."""
    cases = BENCHMARK_PROMPTS[:limit] if limit else BENCHMARK_PROMPTS
    total = len(cases)
    reports_dir = "evaluation/reports"
    os.makedirs(reports_dir, exist_ok=True)

    print(f"\n=======================================================")
    print(f"  STARTING MULTI-AGENT BENCHMARK SUITE ({total} PROMPTS)")
    print(f"=======================================================\n")

    results: List[Dict[str, Any]] = []

    for case in cases:
        res = run_single_benchmark_case(case)
        results.append(res)

    # Calculate aggregate reliability metrics
    passed_count = sum(1 for r in results if r["final_success"])
    first_pass_count = sum(1 for r in results if r["first_pass_success"])
    req_valid_count = sum(1 for r in results if r["requirements_valid"])
    bp_valid_count = sum(1 for r in results if r["blueprint_valid"])
    prisma_valid_count = sum(1 for r in results if r["prisma_schema_valid"])
    back_valid_count = sum(1 for r in results if r["backend_structure_valid"])
    front_valid_count = sum(1 for r in results if r["frontend_structure_valid"])

    avg_duration = round(sum(r["duration_seconds"] for r in results) / total, 2) if total else 0.0
    avg_coverage = round(sum(r["entity_coverage"] for r in results) / total, 2) if total else 0.0

    summary = {
        "benchmark_timestamp": datetime.now().isoformat(),
        "total_prompts_evaluated": total,
        "first_pass_success_rate_percent": round((first_pass_count / total) * 100, 1),
        "final_success_rate_percent": round((passed_count / total) * 100, 1),
        "schema_validity_rate_percent": round((bp_valid_count / total) * 100, 1),
        "requirements_validity_rate_percent": round((req_valid_count / total) * 100, 1),
        "prisma_validity_rate_percent": round((prisma_valid_count / total) * 100, 1),
        "backend_generation_success_percent": round((back_valid_count / total) * 100, 1),
        "frontend_generation_success_percent": round((front_valid_count / total) * 100, 1),
        "average_generation_duration_seconds": avg_duration,
        "average_entity_coverage": avg_coverage,
        "results": results
    }

    # 1. JSON Report
    json_path = os.path.join(reports_dir, "summary.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\n[OK] Saved JSON summary: {json_path}")

    # 2. CSV Report
    csv_path = os.path.join(reports_dir, "summary.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        fieldnames = [
            "id", "category", "duration_seconds", "requirements_valid",
            "blueprint_valid", "prisma_schema_valid", "backend_structure_valid",
            "frontend_structure_valid", "entity_coverage", "deepeval_status", "final_success"
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for r in results:
            writer.writerow(r)
    print(f"[OK] Saved CSV summary: {csv_path}")

    # 3. Markdown Report
    md_path = os.path.join(reports_dir, "EVALUATION_REPORT.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("# Automated Evaluation & Benchmark Report\n\n")
        f.write(f"**Date:** {summary['benchmark_timestamp']}\n\n")
        f.write("## Overall Reliability Metrics\n\n")
        f.write(f"- **Total Prompts Evaluated:** {total}\n")
        f.write(f"- **First-Pass Success Rate:** {summary['first_pass_success_rate_percent']}%\n")
        f.write(f"- **Final Success Rate:** {summary['final_success_rate_percent']}%\n")
        f.write(f"- **Schema Validity Rate:** {summary['schema_validity_rate_percent']}%\n")
        f.write(f"- **Prisma Validation Rate:** {summary['prisma_validity_rate_percent']}%\n")
        f.write(f"- **Backend Generation Rate:** {summary['backend_generation_success_percent']}%\n")
        f.write(f"- **Frontend Generation Rate:** {summary['frontend_generation_success_percent']}%\n")
        f.write(f"- **Average Duration:** {avg_duration}s\n")
        f.write(f"- **Average Entity Coverage:** {avg_coverage * 100}%\n\n")
        f.write("## Detailed Test Cases\n\n")
        f.write("| ID | Category | Duration (s) | Schema | Backend | Frontend | Coverage | Status |\n")
        f.write("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |\n")
        for r in results:
            status_icon = "PASS" if r["final_success"] else "FAIL"
            f.write(
                f"| {r['id']} | {r['category']} | {r['duration_seconds']} | "
                f"{r['blueprint_valid']} | {r['backend_structure_valid']} | "
                f"{r['frontend_structure_valid']} | {r['entity_coverage']} | **{status_icon}** |\n"
            )
        f.write("\n---\n*Report generated programmatically by evaluation/benchmark_runner.py*\n")

    print(f"[OK] Saved Markdown summary: {md_path}")
    return summary


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Multi-Agent Evaluation Benchmark Runner")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of benchmark prompts to run")
    args = parser.parse_args()
    run_full_benchmark(limit=args.limit)
