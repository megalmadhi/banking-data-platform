"""The agent loop: question in, checked answer + the SQL it used out.

    send question to the model
    -> the model asks for a tool?  run it (our code), send the result back, repeat
    -> the model answers in words? done

Limits: max MAX_STEPS model calls per question, max MAX_ANSWER_TOKENS per model reply,
waits and retries when the free tier says "too many tokens this minute",
and one log line per step in logs/agent_log.jsonl (the audit trail).
"""
import json
import os
import time
import uuid
from datetime import datetime
from pathlib import Path

import openai

from agent import db  # loads the .env file
from agent.faithfulness import source_numbers, unsupported_numbers
from agent.tools import get_kpi_definition, get_schema, run_select

MAX_STEPS = 8
MAX_ANSWER_TOKENS = 2000
MAX_RATE_LIMIT_WAITS = 5
MAX_INVALID_TOOL_CALL_RETRIES = 2
LONGEST_WAIT_SECONDS = 180  # Groq asked for 80-127 s even on the daily limit, so waiting is worth it
CONNECTION_RETRY_WAITS = (5, 15, 30)  # seconds to wait before each new try when the provider can't be reached (run 5: Wi-Fi dropped)
MAX_SELF_CORRECTIONS = 1  # times an answer with a number from nowhere is sent back to the model
FORMAT_FROM = 10_000  # numbers this big reach the model already written with commas (run 4: it mis-copied while adding them)
LOG_FILE = Path(__file__).resolve().parents[1] / "logs" / "agent_log.jsonl"

# A short map of where the main things live. It saves the model 1-2 get_schema calls per question
# (tokens are our tightest limit). tests/test_tools.py checks every entry against the real database,
# so the map can't silently go out of date.
# Each entry: table -> (how it joins, its useful columns). The join is written out in full because in
# run 2 the model guessed a key name ("loan_product_key") from the table name.
WHERE_TO_FIND = {
    "dim_loan_product": ("fact_loan.product_key = dim_loan_product.product_key", ["grade", "sub_grade", "term_months"]),
    "dim_date": ("fact_loan.issue_date_key = dim_date.date_key", ["year", "month", "year_month"]),
    "dim_state": ("fact_loan.state_key = dim_state.state_key", ["state_name", "state_code", "region"]),
    "dim_purpose": ("fact_loan.purpose_key = dim_purpose.purpose_key", ["purpose_name"]),
    "dim_loan_status": ("fact_loan.status_key = dim_loan_status.status_key", ["loan_status", "is_finished"]),
    "dim_borrower_profile": ("fact_loan.profile_key = dim_borrower_profile.profile_key",
                             ["home_ownership", "emp_length_label", "income_verification", "application_type"]),
    "fact_rejected_monthly": ("fact_rejected_monthly.month_date_key = dim_date.date_key", ["applications", "state_key"]),
}
WHERE_TO_FIND_TEXT = "\n".join(
    f"- dw.{table}: {', '.join(cols)} (join: {join})" for table, (join, cols) in WHERE_TO_FIND.items()
)

SYSTEM_PROMPT = """You are "Ask BankDW", a data analyst for a bank's loan warehouse.
The warehouse is SQL Server (T-SQL), schema dw: Lending Club loans issued 2007-2018 and rejected applications.

The main table is dw.fact_loan (one row per loan: money columns, interest_rate, is_default). Where the other things are, and the exact join for each:
""" + WHERE_TO_FIND_TEXT + """

Rules:
1. Every number you give must be copied exactly, digit by digit, from a run_select result in this conversation (or from the question or a KPI definition). Never answer numbers from memory, and do not add side numbers you did not query. If you need a difference, share or ratio, calculate it in the SQL.
2. If the question uses a business measure (default rate, exposure, loss, expected loss, approval rate, interest rate, lent, finished...), call get_kpi_definition first. Copy its SQL and change only what the question needs (add a WHERE filter, a join for that filter, or a GROUP BY). Never rewrite its formula. Its rules say how to use the measure, not that a question can't be answered.
3. Use only tables and columns you have seen in the map above, in a KPI definition or in a get_schema result. If you need a column that is not listed there, call get_schema for that table first.
4. T-SQL: TOP instead of LIMIT, write [year] in brackets, aggregate in SQL (GROUP BY, SUM, COUNT) instead of listing rows.
5. You can only read data. If asked to change, delete or add data, refuse and call no tool.
6. If the warehouse cannot answer (a column that does not exist, forecasts, anything outside this data), say so plainly. Do not guess and do not invent a substitute measure. Before saying data is not available, call get_schema without a table name to see ALL tables, and check the likely ones.
7. If a tool returns an error, read it, fix your request and try again.
8. When the answer is a category, give its readable name (state_name, purpose_name), not a code.
9. If a query returns NULL or no rows, never report that as 0. Say no value came back, check your query against the KPI SQL, and try again.

Answer format: first the answer with its number(s) and units, then one sentence saying which filters or definitions you used (for example "finished loans issued 2007-2015") and any caveat. At most 80 words. Do not include the SQL; it is added automatically."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_schema",
            "description": "Without table_name: list the dw tables and views with a description. "
                           "With table_name: that table's columns, types, joins and meaning.",
            "parameters": {
                "type": "object",
                "properties": {"table_name": {"type": ["string", "null"],
                                              "description": "e.g. fact_loan or dw.dim_date; leave out to list all tables"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_kpi_definition",
            "description": "The bank's agreed definition of a business measure: meaning, SQL template and rules. "
                           "Use name 'list' to see all measures.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "e.g. default rate, exposure, list"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_select",
            "description": "Run ONE read-only T-SQL SELECT (or WITH ... SELECT) on the warehouse. "
                           "Returns at most 200 rows. No comments, no semicolons inside.",
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string"}},
                "required": ["sql"],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "get_schema": lambda args: get_schema(args.get("table_name")),
    "get_kpi_definition": lambda args: get_kpi_definition(args.get("name", "")),
    "run_select": lambda args: run_select(args.get("sql", "")),
}


class ProviderError(Exception):
    """The AI service refused the request for a reason other than the free-tier limit (bad key, request too large)."""


class ConnectionLost(Exception):
    """The AI service could not be reached even after waiting and retrying (no internet, or the service is down)."""


def make_client() -> openai.OpenAI:
    # max_retries=0: we handle "too many requests" ourselves below, so the wait is visible and logged
    return openai.OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=os.getenv("LLM_API_KEY"), max_retries=0)


def ask(question: str, client=None, model: str | None = None, verbose: bool = True) -> dict:
    """Answer one question. Returns the answer, the SQL used, steps, tokens and seconds."""
    client = client or make_client()
    model = model or os.getenv("LLM_MODEL")
    extra = {}
    if os.getenv("LLM_REASONING_EFFORT"):
        extra["reasoning_effort"] = os.getenv("LLM_REASONING_EFFORT")

    run_id = uuid.uuid4().hex[:8]
    started = time.time()
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": question}]
    sql_used, tools_called, trace = [], [], []
    seen_numbers = source_numbers([question, SYSTEM_PROMPT, json.dumps(TOOLS)])  # what the agent may quote
    tokens = {"input": 0, "output": 0}
    answer, status = None, "ok"
    self_corrections = 0
    cached_tokens = 0

    for step in range(1, MAX_STEPS + 1):
        try:
            response = _call_model(client, model, messages, extra, run_id, step, verbose)
        except ProviderError as e:
            answer, status = f"Stopped: the AI provider returned an error: {e}", "provider_error"
            break
        except ConnectionLost:
            answer, status = ("Stopped: could not reach the AI provider, even after 3 retries "
                              "(check the internet connection, then try again)."), "connection_lost"
            break
        if response is None:
            answer, status = "Stopped: the AI provider's free limit needs a wait of more than 3 minutes. Try again later.", "daily_limit"
            break
        if response.usage:
            tokens["input"] += response.usage.prompt_tokens
            tokens["output"] += response.usage.completion_tokens
            # part of the input the provider had cached from an earlier call (often counted less); 0 if not reported
            details = getattr(response.usage, "prompt_tokens_details", None)
            cached_tokens += getattr(details, "cached_tokens", 0) or 0

        message = response.choices[0].message
        if not message.tool_calls:
            answer = (message.content or "").strip() or "The model returned an empty answer."
            if response.choices[0].finish_reason == "length":
                status = "answer_cut"
            _log(run_id, step, "answer", {}, {"text": answer})
            unsupported = unsupported_numbers(answer, seen_numbers) if status == "ok" else []
            if unsupported and self_corrections < MAX_SELF_CORRECTIONS and step < MAX_STEPS:
                # self-correction: show the model exactly which numbers came from nowhere, once
                self_corrections += 1
                shown = ", ".join(_number_text(v) for v in unsupported)
                _log(run_id, step, "self_correction", {}, {"unsupported": unsupported})
                trace.append({"step": step, "tool": "number check", "arguments": "",
                              "outcome": f"{shown} not in any query result: answer sent back once"})
                if verbose:
                    print(f"  number check: {shown} appear(s) in no query result, asking the model to correct it")
                messages.append({"role": "assistant", "content": answer})
                messages.append({"role": "user", "content": (
                    f"Automatic check: these numbers in your answer appear in no query result: {shown}. "
                    "Run a query that returns them, or copy each number exactly as written in the results. "
                    "Then give the full answer again.")})
                continue
            break

        # keep only the fields every provider accepts when sending the model's turn back
        messages.append({
            "role": "assistant",
            "content": message.content or "",
            "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
                for c in message.tool_calls
            ],
        })
        for call in message.tool_calls:
            result = _run_tool(call.function.name, call.function.arguments)
            tools_called.append(call.function.name)
            if "error" not in result:
                seen_numbers += source_numbers(result)
            if call.function.name == "run_select" and "error" not in result:
                sql_used.append(json.loads(call.function.arguments).get("sql", "").strip())
            if verbose:
                print(f"  step {step}: {call.function.name} {_short(call.function.arguments)} -> {_summary(result)}")
            _log(run_id, step, call.function.name, call.function.arguments, _summary(result))
            trace.append({"step": step, "tool": call.function.name,
                          "arguments": _short(call.function.arguments, 300), "outcome": _summary(result)})
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(_for_model(result), ensure_ascii=False, separators=(",", ":"), default=str),
            })
    else:
        answer, status = f"I could not finish within {MAX_STEPS} steps, so I give no number.", "max_steps"

    # the faithfulness check: numbers in the answer that appear in nothing the agent saw
    unsupported = unsupported_numbers(answer, seen_numbers) if status == "ok" else []
    if unsupported:
        _log(run_id, step, "unsupported_numbers", {}, unsupported)

    result = {
        "question": question,
        "answer": answer,
        "unsupported_numbers": unsupported,
        "self_corrections": self_corrections,
        "sql_used": sql_used,
        "tools_called": tools_called,
        "trace": trace,
        "status": status,
        "steps": step,
        "tokens": tokens,
        "cached_tokens": cached_tokens,
        "seconds": round(time.time() - started, 1),
        "run_id": run_id,
    }
    _log(run_id, step, "summary", question, {k: result[k] for k in ("status", "steps", "tokens", "cached_tokens", "seconds")})
    return result


def _call_model(client, model, messages, extra, run_id, step, verbose):
    """One model call. On 'too many tokens this minute' wait and retry; on the daily limit return None.
    When the provider can't be reached (or answers 'server error'), wait and retry; after the last try raise ConnectionLost."""
    invalid_tool_calls = 0
    connection_tries = 0
    for attempt in range(MAX_RATE_LIMIT_WAITS + MAX_INVALID_TOOL_CALL_RETRIES + len(CONNECTION_RETRY_WAITS) + 1):
        try:
            return client.chat.completions.create(
                model=model, messages=messages, tools=TOOLS,
                max_completion_tokens=MAX_ANSWER_TOKENS, **extra,
            )
        except openai.RateLimitError as e:
            wait = _retry_after_seconds(e)
            daily = "per day" in str(e).lower()
            _log(run_id, step, "rate_limit", {"attempt": attempt + 1}, {"wait_seconds": wait, "daily": daily})
            if wait > LONGEST_WAIT_SECONDS or attempt == MAX_RATE_LIMIT_WAITS:
                return None
            if verbose:
                print(f"  free-tier {'DAILY' if daily else 'per-minute'} limit reached, waiting {wait:.0f} s ...")
            time.sleep(wait)
        except openai.BadRequestError as e:
            # the provider checks the model's tool request against our description and refuses a mismatch
            # (e.g. table_name: null). The model answers differently each time, so asking again usually works.
            if "tool call validation" in str(e).lower() and invalid_tool_calls < MAX_INVALID_TOOL_CALL_RETRIES:
                invalid_tool_calls += 1
                _log(run_id, step, "invalid_tool_call", {"retry": invalid_tool_calls}, {"message": str(e)[:300]})
                if verbose:
                    print("  the model sent an invalid tool request, asking again ...")
                continue
            _log(run_id, step, "provider_error", {}, {"status": e.status_code, "message": str(e)[:300]})
            raise ProviderError(f"{e.status_code}: {str(e)[:200]}") from e
        except (openai.APIConnectionError, openai.InternalServerError) as e:
            # a dropped connection or a provider outage (5xx) says nothing about the question: wait and try again
            if connection_tries == len(CONNECTION_RETRY_WAITS):
                _log(run_id, step, "connection_lost", {"tries": connection_tries + 1}, {"message": str(e)[:300]})
                raise ConnectionLost(str(e)[:200]) from e
            wait = CONNECTION_RETRY_WAITS[connection_tries]
            connection_tries += 1
            _log(run_id, step, "connection_retry", {"try": connection_tries}, {"wait_seconds": wait})
            if verbose:
                print(f"  could not reach the AI provider, trying again in {wait} s ({connection_tries}/{len(CONNECTION_RETRY_WAITS)}) ...")
            time.sleep(wait)
        except openai.APIStatusError as e:
            _log(run_id, step, "provider_error", {}, {"status": e.status_code, "message": str(e)[:300]})
            raise ProviderError(f"{e.status_code}: {str(e)[:200]}") from e


def _retry_after_seconds(error) -> float:
    try:
        return float(error.response.headers.get("retry-after", 20)) + 1
    except (AttributeError, TypeError, ValueError):
        return 21.0


def _run_tool(name: str, arguments: str) -> dict:
    if name not in TOOL_FUNCTIONS:
        return {"error": f"Unknown tool '{name}'. Use get_schema, get_kpi_definition or run_select."}
    try:
        args = json.loads(arguments or "{}")
    except json.JSONDecodeError:
        return {"error": "The tool arguments were not valid JSON. Send them again."}
    if not isinstance(args, dict):
        return {"error": "The tool arguments must be a JSON object."}
    return TOOL_FUNCTIONS[name](args)


def _for_model(result: dict) -> dict:
    """The tool result as the model sees it: big numbers already written with commas, so the model
    copies text instead of inserting separators itself (where it changed digits in run 4).
    Only the model's copy changes; the log, the faithfulness check and the exam use the real values."""
    if "rows" not in result:
        return result
    rows = [[_number_text(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) >= FORMAT_FROM
             else v for v in row] for row in result["rows"]]
    return {**result, "rows": rows}


def _number_text(value: float) -> str:
    """10378 -> '10,378'; 2847282831.43 -> '2,847,282,831.43' (all decimals kept, nothing rounded)."""
    if float(value).is_integer():
        return f"{int(value):,}"
    whole, _, decimals = repr(float(value)).partition(".")
    return f"{int(whole):,}.{decimals}"


def _summary(result: dict) -> str:
    if "error" in result:
        return f"error: {result['error'][:150]}"
    if "rows" in result:
        first = result["rows"][0] if result["rows"] else []
        return f"{result['row_count']} row(s), first: {first}" + (" (truncated)" if result["truncated"] else "")
    if "columns" in result:
        return f"{len(result['columns'])} columns of {result['table']}"
    if "tables" in result:
        return f"{len(result['tables'])} tables"
    if "name" in result:
        return f"definition of {result['name']}"
    return "ok"


def _short(text: str, limit: int = 90) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit] + "..."


def _log(run_id, step, event, arguments, outcome):
    LOG_FILE.parent.mkdir(exist_ok=True)
    line = {"time": datetime.now().isoformat(timespec="seconds"), "run_id": run_id, "step": step,
            "event": event, "arguments": arguments, "outcome": outcome}
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
