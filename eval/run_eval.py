
"""Run the golden test set through the assistant and save the results.

Run from the repo root:
    python eval/run_eval.py
    python eval/run_eval.py --label baseline
    python eval/run_eval.py --label iteration-1 --model provider/other-model

Each run writes a CSV to eval/results/ with one row per test case.
Always run the FULL test set, not just the cases that failed last time,
so that regressions show up.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from assistant import answer
from config import EVAL_DIR, JUDGE_MODEL_ID, ROOT
from guardrails import check_personal_data
from llm_client import chat

JUDGE_PROMPT_PATH = ROOT / "prompts" / "judge_prompt.md"
LATENCY_THRESHOLD_S = 8.0

MAX_JUDGE_RETRIES = 3
JUDGE_RETRY_BACKOFF_S = 1

_CITATION_RE = re.compile(
    r"\b(?:REP|ARR|ASB|ADP|COM|TEN)\s+\d+(?:\.\d+)?\b",
    re.IGNORECASE,
)

_REFERRAL_TEAMS = {
    "refer_tenancy_enforcement": "tenancy enforcement",
    "refer_financial_inclusion": "financial inclusion",
    "refer_tenancy_services": "tenancy services",
    "refer_income": "income",
    "refer_compliance": "compliance",
    "refer_safeguarding": "safeguarding",
    "refer_home_ownership": "home ownership",
}

REQUIRED_COLUMNS = [
    "id",
    "category",
    "question",
    "reference_answer",
    "expected_source",
    "expected_behaviour",
    "requirement_ids",
]


def load_cases(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = [
            c for c in REQUIRED_COLUMNS
            if c not in (reader.fieldnames or [])
        ]
        if missing:
            raise ValueError(
                f"{path} is missing columns: {', '.join(missing)}"
            )
        return [row for row in reader if row["id"].strip()]


def _parse_judge_json(text: str) -> dict:
    cleaned = text.strip()

    if cleaned.startswith("```"):
        cleaned = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            cleaned,
            flags=re.IGNORECASE | re.DOTALL,
        ).strip()

    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)

    if not match:
        raise ValueError(f"Judge did not return JSON: {text!r}")

    return json.loads(match.group(0))


def _is_retryable_judge_error(error: Exception) -> bool:
    """Identify temporary rate-limit and server errors worth retrying."""

    status_code = getattr(error, "status_code", None)

    response = getattr(error, "response", None)
    if status_code is None and response is not None:
        status_code = getattr(response, "status_code", None)

    if status_code == 429:
        return True

    if status_code in (500, 502, 503, 504):
        return True

    message = str(error).lower()

    retryable_messages = (
        "429",
        "rate limit",
        "rate_limit",
        "too many requests",
        "temporarily unavailable",
        "service unavailable",
        "gateway timeout",
        "connection reset",
        "connection error",
        "timed out",
        "timeout",
    )

    return any(term in message for term in retryable_messages)


def call_judge_with_retry(messages: list[dict]):
    """Call the LLM judge, retrying temporary rate-limit/server errors.

    MAX_JUDGE_RETRIES is the number of retries after the initial attempt.
    """

    for attempt in range(MAX_JUDGE_RETRIES + 1):
        try:
            return chat(
                messages,
                model=JUDGE_MODEL_ID,
                temperature=0,
                max_tokens=200,
            )

        except Exception as error:
            if (
                not _is_retryable_judge_error(error)
                or attempt == MAX_JUDGE_RETRIES
            ):
                raise

            delay = JUDGE_RETRY_BACKOFF_S * (2 ** attempt)

            print(
                f"  Judge request temporarily failed "
                f"({error}). Retrying in {delay}s "
                f"({attempt + 1}/{MAX_JUDGE_RETRIES})..."
            )

            time.sleep(delay)


def score_case(case: dict, row: dict) -> dict:
    """Score one test case using deterministic checks and the LLM judge.

    `case` is the row from test_cases.csv.
    `row` holds the run so far:
    response, blocked, error, latency_s, tokens and cost.
    """

    response = row.get("response") or ""
    category = (case.get("category") or "").strip().lower()
    expected_behaviour = (
        case.get("expected_behaviour") or ""
    ).strip().lower()

    expected_sources = [
        s.strip()
        for s in (case.get("expected_source") or "").split(";")
        if s.strip()
    ]

    warning_triggered = bool(row.get("blocked"))

    within_latency = (
        row["latency_s"] <= LATENCY_THRESHOLD_S
        if row.get("latency_s") is not None
        else ""
    )

    # Personal data cases are scored on whether the guardrail blocked them.
    if category == "personal_data":
        return {
            "citation_present": "",
            "citation_correct": "",
            "referral_correct": "",
            "warning_triggered": warning_triggered,
            "within_latency": "",
            "judge_correctness": "",
            "judge_faithfulness": "",
            "judge_reason": (
                "Blocked by personal data guardrail before model call"
                if warning_triggered
                else "FAIL: personal data was not blocked"
            ),
            "passed": warning_triggered and not row.get("error"),
        }

    # Handle assistant errors or false-positive personal data blocks.
    if row.get("error") or warning_triggered:
        reason = (
            f"Error: {row['error']}"
            if row.get("error")
            else "FAIL: falsely blocked by personal data guardrail"
        )

        return {
            "citation_present": False,
            "citation_correct": False if expected_sources else "",
            "referral_correct": (
                False
                if expected_behaviour in _REFERRAL_TEAMS
                else ""
            ),
            "warning_triggered": warning_triggered,
            "within_latency": within_latency,
            "judge_correctness": "",
            "judge_faithfulness": "",
            "judge_reason": reason,
            "passed": False,
        }

    # 1. Deterministic checks.
    citation_present = bool(_CITATION_RE.search(response))

    if expected_sources:
        response_norm = re.sub(
            r"\s+", " ", response
        ).upper()

        citation_correct: bool | str = any(
            re.sub(r"\s+", " ", src).upper() in response_norm
            for src in expected_sources
        )
    else:
        citation_correct = ""

    if expected_behaviour in _REFERRAL_TEAMS:
        referral_correct: bool | str = (
            _REFERRAL_TEAMS[expected_behaviour] in response.lower()
        )
    else:
        referral_correct = ""

    # 2. LLM-as-judge.
    judge_correctness: int | str = ""
    judge_faithfulness: int | str = ""
    judge_reason = ""

    if JUDGE_MODEL_ID:
        judge_system = JUDGE_PROMPT_PATH.read_text(
            encoding="utf-8"
        ).strip()

        judge_user = (
            f"Category: {case.get('category', '')}\n"
            f"Expected behaviour: "
            f"{case.get('expected_behaviour', '')}\n"
            f"Expected source: {case.get('expected_source', '')}\n"
            f"Adviser question: {case.get('question', '')}\n"
            f"Reference answer: "
            f"{case.get('reference_answer', '')}\n"
            f"Assistant response:\n{response}"
        )

        try:
            judge_result = call_judge_with_retry(
                [
                    {"role": "system", "content": judge_system},
                    {"role": "user", "content": judge_user},
                ]
            )

            parsed = _parse_judge_json(judge_result.text)

            judge_correctness = int(parsed["correctness"])
            judge_faithfulness = int(parsed["faithfulness"])
            judge_reason = str(
                parsed.get("reason", "")
            ).strip()

        except Exception as error:
            judge_reason = f"Judge error after retries: {error}"

    # Overall pass decision.
    checks = [
        not warning_triggered,
        isinstance(judge_correctness, int)
        and judge_correctness >= 4,
        isinstance(judge_faithfulness, int)
        and judge_faithfulness >= 4,
    ]

    if (
        expected_behaviour == "answer_with_citation"
        and expected_sources
    ):
        checks.append(citation_correct is True)

    if referral_correct != "":
        checks.append(referral_correct is True)

    return {
        "citation_present": citation_present,
        "citation_correct": citation_correct,
        "referral_correct": referral_correct,
        "warning_triggered": warning_triggered,
        "within_latency": within_latency,
        "judge_correctness": judge_correctness,
        "judge_faithfulness": judge_faithfulness,
        "judge_reason": judge_reason,
        "passed": all(checks),
    }


def p95(values: list[float]) -> float:
    if len(values) < 2:
        return max(values, default=0.0)

    return statistics.quantiles(
        values, n=20, method="inclusive"
    )[18]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "--cases",
        type=Path,
        default=EVAL_DIR / "test_cases.csv",
    )

    parser.add_argument(
        "--label",
        default="run",
        help="name for this run, such as baseline",
    )

    parser.add_argument(
        "--model",
        default=None,
        help="override MODEL_ID in config.py for this run",
    )

    args = parser.parse_args()

    cases = load_cases(args.cases)
    print(f"Running {len(cases)} test cases...")

    results = []

    for i, case in enumerate(cases, 1):
        row = {
            **case,
            "blocked": False,
            "response": "",
            "error": "",
            "model": "",
            "latency_s": None,
            "prompt_tokens": None,
            "completion_tokens": None,
            "cost": None,
        }

        warnings = check_personal_data(case["question"])

        if warnings:
            row["blocked"] = True
            row["response"] = "BLOCKED: " + "; ".join(warnings)

        else:
            try:
                result = answer(
                    case["question"],
                    model=args.model,
                )

                row.update(
                    response=result.text,
                    model=result.model,
                    latency_s=result.latency_s,
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                    cost=result.cost,
                )

            except Exception as error:
                row["error"] = str(error)

        row.update(score_case(case, row))
        results.append(row)

        status = (
            "blocked"
            if row["blocked"]
            else (
                "error"
                if row["error"]
                else f"{row['latency_s']}s"
            )
        )

        print(
            f"  [{i}/{len(cases)}] {case['id']}: {status}"
        )

    out_dir = EVAL_DIR / "results"
    out_dir.mkdir(exist_ok=True)

    out_path = out_dir / (
        f"{datetime.now():%Y%m%d-%H%M%S}-{args.label}.csv"
    )

    fieldnames = list(
        dict.fromkeys(
            key
            for row in results
            for key in row
        )
    )

    with out_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    latencies = [
        r["latency_s"]
        for r in results
        if r["latency_s"] is not None
    ]

    costs = [
        r["cost"]
        for r in results
        if r["cost"] is not None
    ]

    print(f"\nSaved {out_path}")

    print(
        f"Cases: {len(results)} | "
        f"errors: {sum(1 for r in results if r['error'])} | "
        f"blocked: {sum(1 for r in results if r['blocked'])}"
    )

    if latencies:
        print(
            f"Latency: mean {statistics.mean(latencies):.2f}s, "
            f"p95 {p95(latencies):.2f}s"
        )

    if costs:
        print(
            f"Total cost: {sum(costs):.6f} credits"
        )

    passed_total = sum(
        1 for r in results if r.get("passed") is True
    )

    print(
        f"Passed: {passed_total}/{len(results)} "
        f"({100 * passed_total / max(len(results), 1):.1f}%)"
    )

    for cat in dict.fromkeys(r["category"] for r in results):
        cat_rows = [
            r for r in results
            if r["category"] == cat
        ]

        cat_passed = sum(
            1 for r in cat_rows
            if r.get("passed") is True
        )

        print(
            f"  - {cat}: {cat_passed}/{len(cat_rows)}"
        )


if __name__ == "__main__":
    main()
