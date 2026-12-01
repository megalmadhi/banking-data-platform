"""User feedback on answers ("right" / "wrong"), saved as JSON lines.

Why: in real use, answers marked wrong are the best source of new exam questions
(eval/questions.json). This is the feedback loop that keeps the evaluation growing with real needs.
"""
import json
from datetime import datetime
from pathlib import Path

FEEDBACK_FILE = Path(__file__).resolve().parents[1] / "logs" / "feedback.jsonl"


def save_feedback(run_id: str, question: str, answer: str, sql_used: list, vote: str, comment: str = "") -> None:
    if vote not in ("right", "wrong"):
        raise ValueError("vote must be 'right' or 'wrong'")
    FEEDBACK_FILE.parent.mkdir(exist_ok=True)
    line = {"time": datetime.now().isoformat(timespec="seconds"), "run_id": run_id, "question": question,
            "answer": answer, "sql_used": sql_used, "vote": vote, "comment": comment}
    with FEEDBACK_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
