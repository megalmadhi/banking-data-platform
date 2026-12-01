"""Tests for the agent loop. They use a FAKE model that plays a script, so they are free,
need no internet and no database, and test OUR loop logic, not the AI.

Run from the 05_ai_analyst_agent folder:  ..\\.venv\\Scripts\\python.exe -m pytest -v
"""
import json
from types import SimpleNamespace

import httpx2
import openai
import pytest

from agent import agent as agent_module
from agent.agent import MAX_STEPS, ask

COUNT_SQL = "SELECT COUNT_BIG(*) AS loans FROM dw.fact_loan"


def tool_turn(name, arguments, call_id="call_1"):
    """A fake model reply that asks for one tool."""
    call = SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=arguments))
    return _reply(SimpleNamespace(content="", tool_calls=[call]), "tool_calls")


def text_turn(text, finish_reason="stop"):
    """A fake model reply with a final answer."""
    return _reply(SimpleNamespace(content=text, tool_calls=None), finish_reason)


def _reply(message, finish_reason):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish_reason)],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=10),
    )


class FakeClient:
    """Plays the replies in order (an exception in the list is raised instead) and keeps what it was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.sent.append(json.loads(json.dumps(kwargs["messages"], default=str)))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


def bad_request(message):
    request = httpx2.Request("POST", "https://example.test/chat/completions")
    response = httpx2.Response(400, request=request)
    return openai.BadRequestError(message, response=response, body=None)


def rate_limit_error(message="Rate limit reached: tokens per minute", retry_after="3"):
    request = httpx2.Request("POST", "https://example.test/chat/completions")
    response = httpx2.Response(429, headers={"retry-after": retry_after}, request=request)
    return openai.RateLimitError(message, response=response, body=None)


@pytest.fixture(autouse=True)
def no_database_and_temp_log(monkeypatch, tmp_path):
    """Replace run_select with a fake (no SQL Server needed) and write the log to a temp folder."""
    monkeypatch.setitem(agent_module.TOOL_FUNCTIONS, "run_select",
                        lambda args: {"columns": ["loans"], "rows": [[2260668]], "row_count": 1, "truncated": False})
    monkeypatch.setattr(agent_module, "LOG_FILE", tmp_path / "agent_log.jsonl")
    monkeypatch.setattr(agent_module.time, "sleep", lambda seconds: None)


def test_tool_then_answer_shows_the_sql():
    client = FakeClient([tool_turn("run_select", json.dumps({"sql": COUNT_SQL})),
                         text_turn("There are 2,260,668 loans.")])
    result = ask("How many loans?", client=client, model="fake", verbose=False)
    assert result["answer"] == "There are 2,260,668 loans."
    assert result["sql_used"] == [COUNT_SQL]
    assert result["steps"] == 2
    assert result["tokens"] == {"input": 200, "output": 20}
    assert result["trace"][0]["tool"] == "run_select"
    # the tool result really went back to the model on the second call
    assert "2,260,668" in client.sent[1][-1]["content"]


def test_answer_without_tools_has_no_sql():
    client = FakeClient([text_turn("I can only read data, so I will not delete anything.")])
    result = ask("Delete all loans from 2007", client=client, model="fake", verbose=False)
    assert result["sql_used"] == []
    assert result["status"] == "ok"


def test_stops_after_max_steps():
    client = FakeClient([tool_turn("get_kpi_definition", json.dumps({"name": "list"}))])
    result = ask("Loop forever", client=client, model="fake", verbose=False)
    assert result["status"] == "max_steps"
    assert result["steps"] == MAX_STEPS
    assert "could not finish" in result["answer"]


def test_bad_tool_arguments_are_sent_back_as_an_error():
    client = FakeClient([tool_turn("run_select", "{not json"), text_turn("ok")])
    ask("Anything", client=client, model="fake", verbose=False)
    assert "not valid JSON" in client.sent[1][-1]["content"]


def test_unknown_tool_is_refused():
    client = FakeClient([tool_turn("drop_database", "{}"), text_turn("ok")])
    ask("Anything", client=client, model="fake", verbose=False)
    assert "Unknown tool" in client.sent[1][-1]["content"]


def test_failed_query_is_not_listed_as_sql_used(monkeypatch):
    monkeypatch.setitem(agent_module.TOOL_FUNCTIONS, "run_select", lambda args: {"error": "Invalid column name"})
    client = FakeClient([tool_turn("run_select", json.dumps({"sql": "SELECT nope FROM dw.fact_loan"})),
                         text_turn("I could not get the number.")])
    result = ask("Anything", client=client, model="fake", verbose=False)
    assert result["sql_used"] == []


def test_waits_and_retries_on_per_minute_limit(monkeypatch):
    waits = []
    monkeypatch.setattr(agent_module.time, "sleep", waits.append)
    client = FakeClient([rate_limit_error(), text_turn("done")])
    result = ask("Anything", client=client, model="fake", verbose=False)
    assert result["answer"] == "done"
    assert waits == [4.0]  # retry-after 3 s + 1 s margin


def test_short_daily_limit_wait_is_waited_out(monkeypatch):
    waits = []
    monkeypatch.setattr(agent_module.time, "sleep", waits.append)
    client = FakeClient([rate_limit_error("Rate limit reached: tokens per day (TPD)", retry_after="90"), text_turn("done")])
    result = ask("Anything", client=client, model="fake", verbose=False)
    assert result["answer"] == "done"
    assert waits == [91.0]


def test_daily_limit_stops_cleanly():
    client = FakeClient([rate_limit_error("Rate limit reached: tokens per day (TPD)", retry_after="3600")])
    result = ask("Anything", client=client, model="fake", verbose=False)
    assert result["status"] == "daily_limit"


def test_every_step_is_logged(tmp_path):
    client = FakeClient([tool_turn("run_select", json.dumps({"sql": COUNT_SQL})), text_turn("2,260,668")])
    ask("How many loans?", client=client, model="fake", verbose=False)
    events = [json.loads(line)["event"] for line in (tmp_path / "agent_log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert events == ["run_select", "answer", "summary"]


def test_invalid_tool_request_is_asked_again():
    error = bad_request("Tool call validation failed: /table_name: expected string, but got null")
    client = FakeClient([error, text_turn("done")])
    result = ask("Anything", client=client, model="fake", verbose=False)
    assert result["answer"] == "done"


def connection_error():
    return openai.APIConnectionError(request=httpx2.Request("POST", "https://example.test/chat/completions"))


def test_lost_connection_is_retried_then_answered(monkeypatch):
    # run 5 (11-25): the Wi-Fi dropped for a minute; one short wait would have saved the question
    waits = []
    monkeypatch.setattr(agent_module.time, "sleep", waits.append)
    client = FakeClient([connection_error(), text_turn("done")])
    result = ask("Anything", client=client, model="fake", verbose=False)
    assert result["answer"] == "done"
    assert waits == [5]


def test_lost_connection_stops_cleanly_after_three_retries(monkeypatch):
    waits = []
    monkeypatch.setattr(agent_module.time, "sleep", waits.append)
    client = FakeClient([connection_error()])  # the fake keeps failing
    result = ask("Anything", client=client, model="fake", verbose=False)
    assert result["status"] == "connection_lost"
    assert waits == [5, 15, 30]


def test_other_bad_requests_stop_cleanly():
    client = FakeClient([bad_request("model does not exist")])
    result = ask("Anything", client=client, model="fake", verbose=False)
    assert result["status"] == "provider_error"


def test_a_number_from_nowhere_is_flagged_and_logged(tmp_path):
    client = FakeClient([tool_turn("run_select", json.dumps({"sql": COUNT_SQL})),
                         text_turn("2,260,668 loans, of which 412,345 are still running.")])
    result = ask("How many loans?", client=client, model="fake", verbose=False)
    # the fake model repeats the same answer after the self-correction, so the number stays flagged
    assert result["unsupported_numbers"] == [412345]
    assert result["self_corrections"] == 1
    log = (tmp_path / "agent_log.jsonl").read_text(encoding="utf-8")
    assert "unsupported_numbers" in log and "self_correction" in log


def test_self_correction_fixes_a_mis_copied_number():
    client = FakeClient([tool_turn("run_select", json.dumps({"sql": COUNT_SQL})),
                         text_turn("There are 2,260,688 loans."),
                         text_turn("There are 2,260,668 loans.")])
    result = ask("How many loans?", client=client, model="fake", verbose=False)
    assert result["answer"] == "There are 2,260,668 loans."
    assert result["unsupported_numbers"] == [] and result["self_corrections"] == 1
    last_request = client.sent[-1]
    assert "2,260,688" in last_request[-1]["content"] and "Automatic check" in last_request[-1]["content"]


def test_big_numbers_reach_the_model_with_commas():
    client = FakeClient([tool_turn("run_select", json.dumps({"sql": COUNT_SQL})), text_turn("2,260,668 loans.")])
    ask("How many loans?", client=client, model="fake", verbose=False)
    tool_message = [m for m in client.sent[-1] if m["role"] == "tool"][0]
    assert '"2,260,668"' in tool_message["content"]


def test_number_text_keeps_every_decimal():
    from agent.agent import _number_text
    assert _number_text(10378) == "10,378"
    assert _number_text(2847282831.43) == "2,847,282,831.43"
    assert _number_text(34004208600.0) == "34,004,208,600"


def test_a_number_copied_from_the_query_is_not_flagged():
    client = FakeClient([tool_turn("run_select", json.dumps({"sql": COUNT_SQL})),
                         text_turn("There are 2,260,668 loans.")])
    result = ask("How many loans?", client=client, model="fake", verbose=False)
    assert result["unsupported_numbers"] == []


def test_feedback_is_saved(monkeypatch, tmp_path):
    from agent import feedback
    monkeypatch.setattr(feedback, "FEEDBACK_FILE", tmp_path / "feedback.jsonl")
    feedback.save_feedback("abc", "How many loans?", "2,260,668", ["SELECT 1"], "wrong")
    saved = json.loads((tmp_path / "feedback.jsonl").read_text(encoding="utf-8"))
    assert saved["vote"] == "wrong" and saved["run_id"] == "abc"
    with pytest.raises(ValueError):
        feedback.save_feedback("abc", "q", "a", [], "maybe")
