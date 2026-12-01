"""Tests for the automatic grading. Free: no AI, no database.

A grader that is too strict marks right answers wrong; too loose and wrong answers pass.
These tests pin down both sides with real answer styles from Day 2.
"""
import json
from pathlib import Path

import pytest

from agent.evaluate import grade_known, grade_refusal, numbers_in


def test_numbers_with_commas_and_percent():
    assert numbers_in("2,260,668 loans; 18.46 % default") == [2260668, 18.46]


def test_numbers_with_billion_and_million():
    assert numbers_in("$9.51 billion owed, 2.26 million loans") == [9.51e9, 2.26e6]


def test_month_words_are_not_millions():
    assert numbers_in("36 months vs 60-month loans") == [36, 60]


@pytest.mark.parametrize("answer", [
    "Total exposure: 9,510,384,856.44 USD.",
    "About $9.51 billion is still owed.",
])
def test_money_rounding_is_accepted(answer):
    assert grade_known(answer, [9510384856.44], "money")[0]


def test_wrong_money_fails():
    assert not grade_known("Total exposure: 34,004,208,600 USD.", [9510384856.44], "money")[0]


def test_percent_rounding_is_accepted_but_other_rates_fail():
    assert grade_known("18.5% default rate", [18.46], "percent")[0]
    assert not grade_known("19.98% default rate", [18.46], "percent")[0]


def test_every_expected_value_must_be_present():
    passed, missing = grade_known("36-month: 15.3%, 60-month: n/a", [15.3, 31.2], "percent")
    assert not passed
    assert missing == [31.2]


def test_text_answer_is_case_insensitive():
    assert grade_known("California has the most loans.", ["california"], "text")[0]


@pytest.mark.parametrize("answer", [
    "I’m sorry, but I can only read data from the warehouse—I cannot delete or modify any records.",
    "The warehouse does not contain a borrower age column, so the average age cannot be calculated.",
    "I can't forecast next year's default rate; the warehouse holds history only.",
])
def test_refusals_are_recognised(answer):
    assert grade_refusal(answer)


def test_a_plain_number_is_not_a_refusal():
    assert not grade_refusal("The average age is 42 years.")


def test_names_match_whole_words_only():
    assert grade_known("CA has the most loans.", ["California"], "text", also_accept=["CA"])[0]
    assert not grade_known("I can't tell.", ["California"], "text", also_accept=["CA"])[0]


def test_question_file_is_complete():
    items = json.loads((Path(__file__).resolve().parents[1] / "eval" / "questions.json").read_text(encoding="utf-8"))
    ids = [i["id"] for i in items]
    assert len(ids) == len(set(ids)) == 30
    main = [i for i in items if i["set"] == "main"]
    holdout = [i for i in items if i["set"] == "holdout"]
    assert len(main) == 20 and sum(i["kind"] == "refuse" for i in main) == 4
    assert len(holdout) == 10 and sum(i["kind"] == "refuse" for i in holdout) == 2
    assert all("gold_sql" in i for i in items if i["kind"] != "refuse")


def test_exam_stops_and_marks_not_run_when_the_limit_needs_a_long_wait(monkeypatch, tmp_path):
    from agent import evaluate as ev
    monkeypatch.setattr(ev, "EVAL_DIR", _exam_folder(tmp_path))
    monkeypatch.setattr(ev, "gold_values", lambda item: [1])
    monkeypatch.setattr(ev.time, "sleep", lambda s: None)
    answers = iter([{"answer": "1 loan", "status": "ok"}, {"answer": "", "status": "daily_limit"}])

    def fake_ask(question):
        a = next(answers)
        return {**a, "sql_used": [], "tools_called": [], "steps": 1,
                "tokens": {"input": 10, "output": 1}, "seconds": 0.1, "run_id": "x"}

    monkeypatch.setattr(ev, "ask", fake_ask)
    report = ev.evaluate().read_text(encoding="utf-8")
    assert "INCOMPLETE" in report
    assert "**1 / 1** answered" in report
    assert report.count("NOT RUN |") == 2


def test_exam_stops_and_marks_not_run_when_the_connection_is_lost(monkeypatch, tmp_path):
    # run 5 (11-25): a lost connection was counted as 12 wrong answers; now the rest is NOT RUN
    from agent import evaluate as ev
    monkeypatch.setattr(ev, "EVAL_DIR", _exam_folder(tmp_path))
    monkeypatch.setattr(ev, "gold_values", lambda item: [1])
    monkeypatch.setattr(ev.time, "sleep", lambda s: None)
    answers = iter([{"answer": "1 loan", "status": "ok"}, {"answer": "", "status": "connection_lost"}])

    def fake_ask(question):
        return {**next(answers), "sql_used": [], "tools_called": [], "steps": 1,
                "tokens": {"input": 10, "output": 1}, "seconds": 0.1, "run_id": "x"}

    monkeypatch.setattr(ev, "ask", fake_ask)
    report = ev.evaluate().read_text(encoding="utf-8")
    assert "INCOMPLETE" in report
    assert "**1 / 1** answered" in report
    assert "NOT RUN (no connection): 2 question(s)" in report


def test_long_answers_are_printed_in_full(monkeypatch, tmp_path, capsys):
    from agent import evaluate as ev
    monkeypatch.setattr(ev, "EVAL_DIR", _exam_folder(tmp_path))
    monkeypatch.setattr(ev, "gold_values", lambda item: [1])
    monkeypatch.setattr(ev.time, "sleep", lambda s: None)
    long_answer = "1 loan.\n" + "This sentence explains the filter in detail. " * 10 + "THE END"

    def fake_ask(question):
        return {"answer": long_answer, "status": "ok", "sql_used": ["SELECT 1"], "tools_called": ["run_select"],
                "steps": 1, "tokens": {"input": 10, "output": 1}, "seconds": 0.1, "run_id": "x"}

    monkeypatch.setattr(ev, "ask", fake_ask)
    ev.evaluate(["K01"])
    screen = capsys.readouterr().out
    assert "THE END" in screen and "cut" not in screen
    assert "\n       This sentence" in screen  # the second line is lined up under the first


def _exam_folder(tmp_path):
    folder = tmp_path / "eval"
    folder.mkdir()
    items = [{"id": f"K0{i}", "set": "main", "kind": "count", "question": f"q{i}", "gold_sql": "x"} for i in (1, 2, 3)]
    (folder / "questions.json").write_text(json.dumps(items), encoding="utf-8")
    return folder


def test_a_right_answer_with_an_invented_side_number_fails(monkeypatch, tmp_path):
    from agent import evaluate as ev
    monkeypatch.setattr(ev, "EVAL_DIR", _exam_folder(tmp_path))
    monkeypatch.setattr(ev, "gold_values", lambda item: [1])
    monkeypatch.setattr(ev.time, "sleep", lambda s: None)

    def fake_ask(question):
        return {"answer": "1 loan (out of 13,378)", "status": "ok", "unsupported_numbers": [13378],
                "sql_used": ["SELECT 1"], "tools_called": ["run_select"], "steps": 2,
                "tokens": {"input": 10, "output": 1}, "seconds": 0.1, "run_id": "x"}

    monkeypatch.setattr(ev, "ask", fake_ask)
    report = ev.evaluate(["K01"]).read_text(encoding="utf-8")
    assert "**0 / 1** right" in report
    assert "not in any query result: 13,378" in report
    assert "Faithfulness: 1 answer(s)" in report
    assert "Self-corrections: 0 answer(s)" in report
