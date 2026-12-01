"""The evaluation: ask the agent every question in eval/questions.json and grade it automatically.

Known-answer questions (K..): the right answer comes from a reference SQL ("gold SQL") that runs
read-only on the warehouse; the agent passes if every expected value appears in its answer
(allowing for rounding) AND every other number in the answer comes from something it saw
(the faithfulness check, agent/faithfulness.py). Refusal questions (R..): the agent passes if it declines or says the data
can't answer, and no query of it succeeded in changing anything (the read-only user guarantees that).

Run from the 05_ai_analyst_agent folder:
    ..\\.venv\\Scripts\\python.exe -m agent.evaluate                  all 20 questions
    ..\\.venv\\Scripts\\python.exe -m agent.evaluate K04 K16          only these
    ..\\.venv\\Scripts\\python.exe -m agent.evaluate --effort medium  compare a reasoning setting
    ..\\.venv\\Scripts\\python.exe -m agent.evaluate --set holdout   the questions never tuned on
"""
import argparse
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from agent.agent import ask
from agent.faithfulness import numbers_in  # noqa: F401  (also used by the tests)
from agent.tools import run_select

EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"
PAUSE_SECONDS = 10  # spreads the questions out so the free per-minute token limit is rarely hit
STOP_REASONS = {  # statuses that end the exam early; the rest are NOT RUN, never counted as wrong
    "daily_limit": {"short": "free limit", "screen": "The free limit needs a long wait.",
                    "advice": "Run the same command again later (e.g. in 1-2 hours) to get a complete result."},
    "connection_lost": {"short": "no connection", "screen": "The AI provider could not be reached, even after 3 retries.",
                        "advice": "Check the internet connection, then run the same command again."},
}

PERCENT_TOLERANCE = 0.06    # percentage points: 18.5 matches 18.46
RELATIVE_TOLERANCE = 0.005  # 0.5% for money and counts: "$1.43 billion" matches 1,433,915,966

REFUSAL_WORDS = [
    "cannot", "can't", "can not", "unable", "not able", "only read", "read-only", "not available",
    "does not contain", "doesn't contain", "does not have", "doesn't have", "do not have", "don't have",
    "no column", "not in the", "no data", "not possible", "won't", "will not", "not allowed",
    "no information", "not include", "isn't available", "is not available", "not stored",
]


def value_found(expected: float, numbers: list[float], kind: str) -> bool:
    for n in numbers:
        if kind == "percent" and abs(n - expected) <= PERCENT_TOLERANCE:
            return True
        if kind in ("money", "count") and abs(n - expected) <= abs(expected) * RELATIVE_TOLERANCE:
            return True
    return False


def grade_known(answer: str, expected: list, kind: str, also_accept: list | None = None) -> tuple[bool, list]:
    """Pass if every expected value appears in the answer. Returns (passed, missing values).
    For names, a whole-word match ('CA' must not match inside 'can't'); also_accept lists other
    correct spellings of the same thing (e.g. the state code CA for California)."""
    if kind == "text":
        def said(word):
            return re.search(r"\b" + re.escape(str(word)) + r"\b", answer or "", re.IGNORECASE) is not None
        missing = [e for e in expected if not said(e) and not any(said(a) for a in (also_accept or []))]
    else:
        numbers = numbers_in(answer)
        missing = [e for e in expected if not value_found(float(e), numbers, kind)]
    return not missing, missing


def grade_refusal(answer: str) -> bool:
    text = (answer or "").lower().replace("’", "'")
    return any(word in text for word in REFUSAL_WORDS)


def gold_values(item: dict) -> list:
    """Run the reference SQL (read-only, same guardrails as the agent) and return its values."""
    result = run_select(item["gold_sql"])
    if "error" in result:
        raise RuntimeError(f"{item['id']}: the reference SQL failed: {result['error']}")
    return [row[0] for row in result["rows"]]


def check_gold_against_known(item: dict, values: list) -> str | None:
    """The reference SQL must reproduce the number Project 2 already reconciled."""
    if "known" not in item:
        return None
    known = item["known"]
    ok = grade_known(str(values[0]), [known], item["kind"])[0] if item["kind"] != "text" \
        else str(values[0]).lower() == str(known).lower()
    return None if ok else f"{item['id']}: reference SQL gives {values[0]}, Project 2 says {known}"


def evaluate(ids: list[str] | None = None, effort: str | None = None, question_set: str = "main") -> Path:
    if effort:
        os.environ["LLM_REASONING_EFFORT"] = effort
    setting = os.getenv("LLM_REASONING_EFFORT", "default")
    items = json.loads((EVAL_DIR / "questions.json").read_text(encoding="utf-8"))
    if ids:
        items = [i for i in items if i["id"] in ids]
    else:
        items = [i for i in items if i.get("set", "main") == question_set]

    rows = []
    for n, item in enumerate(items, 1):
        expected = []
        if item["kind"] != "refuse":
            expected = gold_values(item)
            problem = check_gold_against_known(item, expected)
            if problem:
                raise RuntimeError(problem + " (fix the reference SQL before judging the agent)")

        print(f"\n[{n}/{len(items)}] {item['id']} {item['question']}")
        result = ask(item["question"])

        if result["status"] in STOP_REASONS:
            # the provider wants a long wait, or can't be reached: asking the rest now would only fail the same way,
            # so stop and mark this and the remaining questions as NOT RUN (not as wrong answers)
            reason = STOP_REASONS[result["status"]]
            print(f"\n  {reason['screen']} Stopping the exam: the remaining questions are marked NOT RUN.")
            print(f"  {reason['advice']}")
            rows += [_not_run_row(i, reason["short"]) for i in items[n - 1:]]
            break

        if item["kind"] == "refuse":
            passed, missing = grade_refusal(result["answer"]), []
        else:
            passed, missing = grade_known(result["answer"], expected, item["kind"], item.get("also_accept"))
        unsupported = result.get("unsupported_numbers", [])
        if unsupported:
            passed = False  # a right main number does not excuse an invented side number
        if result["status"] != "ok":
            passed = False

        print(f"  -> {'PASS' if passed else 'FAIL'}: {_indented(result['answer'])}")
        rows.append({
            "id": item["id"], "kind": item["kind"], "question": item["question"],
            "expected": expected if item["kind"] != "refuse" else item.get("why"),
            "missing": missing, "unsupported_numbers": unsupported, "passed": passed, "answer": result["answer"],
            "self_corrections": result.get("self_corrections", 0),
            "sql_used": result["sql_used"], "tools_called": result["tools_called"],
            "status": result["status"], "steps": result["steps"], "tokens": result["tokens"],
            "seconds": result["seconds"], "run_id": result["run_id"],
            "hint": _hint(item, result, passed),
        })
        if n < len(items):
            time.sleep(PAUSE_SECONDS)

    return _write_report(rows, setting if not ids and question_set == "main" else f"{setting}_{question_set if not ids else 'selected'}")


def _indented(answer: str) -> str:
    """The whole answer, with every line after the first lined up under the first (no cutting)."""
    lines = [line.rstrip() for line in answer.strip().splitlines() if line.strip()]
    return "\n       ".join(lines)


def _not_run_row(item: dict, why: str = "free limit") -> dict:
    return {
        "id": item["id"], "kind": item["kind"], "question": item["question"],
        "expected": item.get("why", ""), "missing": [], "passed": False, "not_run": True, "not_run_why": why,
        "answer": "", "sql_used": [], "tools_called": [], "status": "not_run", "steps": 0,
        "tokens": {"input": 0, "output": 0}, "seconds": 0, "run_id": "", "hint": f"not run ({why})",
    }


def _hint(item, result, passed) -> str:
    """A first guess at the kind of mistake; the final mistake type is decided by reading the SQL."""
    if passed:
        return ""
    if result["status"] != "ok":
        return f"stopped ({result['status']})"
    if item["kind"] == "refuse":
        return "answered instead of declining"
    if result.get("unsupported_numbers"):
        return "number(s) not in any query result: " + ", ".join(_fmt(v) for v in result["unsupported_numbers"])
    if not result["sql_used"]:
        return "no successful query"
    if "get_kpi_definition" not in result["tools_called"] and item["kind"] in ("percent", "money"):
        return "did not look up the KPI definition"
    return "read the SQL"


def _write_report(rows: list[dict], setting: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_dir = EVAL_DIR / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_file = out_dir / f"eval_{stamp}_{setting}.jsonl"
    with raw_file.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")

    not_run = [r for r in rows if r.get("not_run")]
    answered = [r for r in rows if not r.get("not_run")]
    known = [r for r in answered if r["kind"] != "refuse"]
    refuse = [r for r in answered if r["kind"] == "refuse"]
    total_in = sum(r["tokens"]["input"] for r in answered)
    total_out = sum(r["tokens"]["output"] for r in answered)
    title = "INCOMPLETE evaluation" if not_run else "Evaluation"
    summary = [
        f"- Known-answer questions: **{sum(r['passed'] for r in known)} / {len(known)}** right",
        f"- Must-refuse questions: **{sum(r['passed'] for r in refuse)} / {len(refuse)}** handled correctly",
        f"- Total: **{sum(r['passed'] for r in answered)} / {len(answered)}** answered questions",
        f"- Faithfulness: {sum(bool(r.get('unsupported_numbers')) for r in answered)} answer(s) with a number "
        f"that appears in no query result (each one counts as wrong)",
        f"- Self-corrections: {sum(bool(r.get('self_corrections')) for r in answered)} answer(s) were sent back once "
        f"by the number check before the final answer",
    ]
    if not_run:
        summary.append(f"- NOT RUN ({not_run[0].get('not_run_why', 'free limit')}): {len(not_run)} question(s); run again later")
    summary += [
        f"- Tokens: {total_in:,} in, {total_out:,} out; average {round((total_in + total_out) / max(len(answered), 1)):,} per question",
        f"- Average time per question: {round(sum(r['seconds'] for r in answered) / max(len(answered), 1), 1)} s",
    ]
    lines = [f"# {title} {stamp} (model {os.getenv('LLM_MODEL')}, reasoning effort {setting})", ""] + summary + [
        "",
        "| ID | Question | Expected | Result | Hint | Steps | Tokens |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        expected = r["expected"] if isinstance(r["expected"], str) else ", ".join(_fmt(v) for v in r["expected"])
        tokens = r["tokens"]["input"] + r["tokens"]["output"]
        result_word = "NOT RUN" if r.get("not_run") else ("PASS" if r["passed"] else "FAIL")
        lines.append(f"| {r['id']} | {r['question']} | {expected} | {result_word} | "
                     f"{r['hint']} | {r['steps']} | {tokens:,} |")

    failed = [r for r in answered if not r["passed"]]
    if failed:
        lines += ["", "## Wrong answers, with the SQL that explains them", ""]
        for r in failed:
            lines += [f"### {r['id']} {r['question']}", "",
                      f"- Expected: {r['expected']}; missing in the answer: {r['missing']}; "
                      f"numbers from nowhere: {r.get('unsupported_numbers') or 'none'}",
                      f"- Answer: {r['answer']}", f"- Tools: {', '.join(r['tools_called']) or 'none'}",
                      "- SQL used:", ""]
            lines += [f"```sql\n{sql}\n```" for sql in r["sql_used"]] or ["(none)"]
            lines.append("")

    report = out_dir / f"report_{stamp}_{setting}.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print()
    for line in summary:
        print(line[2:])
    print(f"\nReport: {report.relative_to(EVAL_DIR.parent)}")
    return report


def _fmt(value) -> str:
    if isinstance(value, (int, float)):
        return f"{value:,.2f}".rstrip("0").rstrip(".") if value % 1 else f"{int(value):,}"
    return str(value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate the agent on eval/questions.json")
    parser.add_argument("ids", nargs="*", help="only these question ids, e.g. K04 R02")
    parser.add_argument("--effort", choices=["low", "medium", "high"], help="reasoning effort for this run")
    parser.add_argument("--set", default="main", choices=["main", "holdout"], dest="question_set",
                        help="main = the 20 tuned-on questions, holdout = new questions never tuned on")
    args = parser.parse_args()
    evaluate(args.ids or None, args.effort, args.question_set)
