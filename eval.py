"""Evaluation harness: runs test cases through the triage pipeline and prints metrics."""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.agent import run_triage
from app.schemas import TriageReport


def load_test_cases() -> list[dict]:
    path = Path(__file__).resolve().parent / "data" / "test_cases.json"
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate():
    test_cases = load_test_cases()
    total = len(test_cases)
    buggy_cases = [tc for tc in test_cases if not tc["is_clean"]]
    clean_cases = [tc for tc in test_cases if tc["is_clean"]]

    print(f"\nRunning {total} test cases ({len(buggy_cases)} buggy, {len(clean_cases)} clean)...\n")

    # Metrics
    rules_expected = 0
    rules_caught = 0
    false_positives = 0
    total_hallucinated = 0
    total_findings = 0
    latencies: list[float] = []
    results: list[dict] = []

    for i, tc in enumerate(test_cases, 1):
        tc_id = tc["id"]
        desc = tc["description"]
        expected_rules = set(tc["expected_rules"])
        expected_status = tc["expected_status"]
        is_clean = tc["is_clean"]

        print(f"[{i}/{total}] {tc_id}: {desc} ...", end=" ", flush=True)

        try:
            report: TriageReport = run_triage(tc["diff"])
        except Exception as e:
            print(f"ERROR: {e}")
            results.append({"id": tc_id, "error": str(e)})
            continue

        latencies.append(report.latency_ms)
        found_rules = {f.rule_id for f in report.findings}
        hallucinated_count = sum(
            1 for f in report.findings if f.issue_summary.startswith("[HALLUCINATED]")
        )
        total_findings += len(report.findings)
        total_hallucinated += hallucinated_count

        if not is_clean:
            # Buggy case: check if expected rules were detected
            rules_expected += len(expected_rules)
            rules_caught += len(expected_rules & found_rules)
            missed = expected_rules - found_rules
            status_ok = report.status.value == expected_status

            if missed:
                print(f"PARTIAL (caught {found_rules & expected_rules}, missed {missed})")
            else:
                print(f"OK (caught all: {found_rules & expected_rules})")

            results.append({
                "id": tc_id,
                "status_match": status_ok,
                "expected_rules": list(expected_rules),
                "found_rules": list(found_rules),
                "missed_rules": list(missed),
                "hallucinated": hallucinated_count,
                "latency_ms": report.latency_ms,
            })
        else:
            # Clean case: should produce PASS with no findings
            if report.findings:
                false_positives += 1
                print(f"FALSE POSITIVE (found: {found_rules})")
            else:
                print("OK (clean, no findings)")

            results.append({
                "id": tc_id,
                "is_clean": True,
                "false_positive": bool(report.findings),
                "found_rules": list(found_rules),
                "latency_ms": report.latency_ms,
            })

    # Compute final metrics
    recall = (rules_caught / rules_expected * 100) if rules_expected else 0.0
    fp_rate = (false_positives / len(clean_cases) * 100) if clean_cases else 0.0
    guardrail_rate = (
        ((total_findings - total_hallucinated) / total_findings * 100)
        if total_findings
        else 100.0
    )
    sorted_latencies = sorted(latencies)
    p95_latency = (
        sorted_latencies[int(len(sorted_latencies) * 0.95)]
        if sorted_latencies
        else 0.0
    )

    print("\n")
    print("=" * 60)
    print(f" TRIAGE AGENT BENCHMARK (n={total})")
    print("=" * 60)
    print(f" Rule Detection Recall (Buggy PRs):   {recall:5.1f}%  ({rules_caught}/{rules_expected} caught)")
    print(f" False Positive Rate (Clean PRs):      {fp_rate:5.1f}%  ({false_positives}/{len(clean_cases)} falsely blocked)")
    print(f" Citation Grounding (Guardrail Pass):  {guardrail_rate:5.1f}%  ({total_hallucinated} hallucinated findings)")
    print(f" p95 End-to-End Latency:              {p95_latency:,.0f} ms")
    print("=" * 60)
    print()

    # Save detailed results
    output_path = Path(__file__).resolve().parent / "eval_results.json"
    output_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Detailed results saved to {output_path}")


if __name__ == "__main__":
    evaluate()
