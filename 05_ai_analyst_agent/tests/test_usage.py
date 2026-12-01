"""Tests for the token usage report. Free: reads a small made-up log, no AI, no database."""
import json
from datetime import datetime

from agent.usage import read_summaries, usage_report


def _log(tmp_path):
    lines = [
        {"time": "2026-11-24T08:00:00", "event": "summary", "arguments": "q1",
         "outcome": {"tokens": {"input": 3000, "output": 200}}},
        {"time": "2026-11-25T09:00:00", "event": "run_select", "arguments": "{}", "outcome": "1 row(s)"},
        {"time": "2026-11-25T09:00:30", "event": "summary", "arguments": "q2",
         "outcome": {"tokens": {"input": 4000, "output": 300}}},
    ]
    path = tmp_path / "agent_log.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return path


def test_only_summary_lines_are_counted(tmp_path):
    rows = read_summaries(_log(tmp_path))
    assert [r["input"] + r["output"] for r in rows] == [3200, 4300]


def test_report_shows_days_last_24_hours_and_what_is_left(tmp_path):
    report = "\n".join(usage_report(read_summaries(_log(tmp_path)), datetime(2026, 11, 25, 9, 1), 200000))
    assert "2026-11-24" in report and "2026-11-25" in report
    assert "Today:         4,300 tokens in 1 questions" in report  # the 11-24 question is not today
    assert "Last 24 hours: 4,300 tokens in 1 questions" in report  # and older than 24 hours
    assert "estimate left today: 195,700" in report
