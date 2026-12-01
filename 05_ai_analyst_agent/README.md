# Project 5 - Ask BankDW: an AI data-analyst agent

**Question:** can a manager ask the loan warehouse a question in plain English and get a correct, traceable number in seconds, without any risk to the data?
**Skills shown:** LLM tool calling, an agent loop written from scratch, a semantic layer (agreed KPI definitions), layered guardrails (read-only database user + code checks + limits), an evaluation with ground truth and error analysis, a hold-out set, cost/latency measurement, automated tests with a fake model, provider-independent design.

## What it does

You type a question; the agent looks up the warehouse schema and the bank's own KPI definition, writes a read-only T-SQL query, runs it, and answers with the number, one sentence on the filters used, and **the exact SQL it ran**.

```
Question: What is the default rate?
  step 1: get_kpi_definition {"name":"default rate"} -> definition of Default Rate
  step 2: run_select {"sql":"SELECT CAST(100.0 * AVG(CAST(f.is_default AS FLOAT)) ..."} -> 1 row(s), first: [18.46]

Answer: 18.46 % default rate for finished loans issued 2007-2015.

SQL used:
  SELECT CAST(100.0 * AVG(CAST(f.is_default AS FLOAT)) AS DECIMAL(6,2)) AS default_rate_pct
  FROM dw.fact_loan AS f JOIN dw.dim_date AS d ON d.date_key = f.issue_date_key WHERE d.[year] <= 2015

[ok | 3 step(s) | 2,422 tokens in, 167 out | 2.8 s]
```

Without the bank's definition, a plain average over all years gives 19.98%: a number that looks right and isn't. The agreed definition (finished loans from mature issue years, the same as the Power BI dashboard in [Project 2](../02_portfolio_dashboard/)) gives 18.46%.

## The web page

The same agent behind a small chat page in the browser ([app.py](app.py), Streamlit, runs only on this laptop): example questions to click, the answer, the SQL that ran, every step, tokens and time, and a **"Was this answer correct?"** question with two buttons. Answers marked wrong are saved (`logs/feedback.jsonl`) as material for new exam questions, the feedback loop real teams use to keep an evaluation growing with real needs. The page adds no powers: every question goes through the same guardrails.

![The Ask BankDW web page](images/web_app.png)

## How it works

```mermaid
flowchart LR
    Q[Question in English] --> L[Agent loop<br/>agent.py]
    L <--> M[LLM via OpenAI-compatible API<br/>Groq, gpt-oss-120b]
    L --> T1[get_schema<br/>live column descriptions]
    L --> T2[get_kpi_definition<br/>semantic layer]
    L --> T3[run_select<br/>SELECT only, 200 rows, 30 s]
    T1 & T3 --> DB[(BankDW<br/>as read-only agent_reader)]
    L --> LOG[log of every step]
    L --> A[Answer + SQL used]
```

| Part | What | Why |
| --- | --- | --- |
| **Warehouse** | the `BankDW` star schema from [Project 1](../01_loan_pipeline/) | clean, tested data; the agent adds no new data |
| **3 narrow tools** | `get_schema` (tables, columns, joins, meanings, read live from the database), `get_kpi_definition` (14 KPIs with SQL templates and rules), `run_select` (one read-only query) | the model can only *ask* for these; our code decides and runs them |
| **Semantic layer** | [`agent/kpi_definitions.json`](agent/kpi_definitions.json): meaning, synonyms, SQL and rules per KPI, no result numbers | the agent uses the bank's definitions, so it agrees with the dashboard |
| **Agent loop** | [`agent/agent.py`](agent/agent.py), own code (no framework): instructions, tool descriptions, max 8 steps, max reply length, waits on rate limits, log | every line explainable; easy to test |
| **Audit trail** | the SQL shown is what the code actually ran successfully; every step is logged as JSON lines | each number is traceable |

## Guardrails (defence in depth)

| Layer | What it blocks | Proven by |
| --- | --- | --- |
| Database user `agent_reader` ([sql/01_create_agent_reader.sql](sql/01_create_agent_reader.sql)): SELECT on `dw` only, writes denied, raw/staging denied; the connection switches to it with `EXECUTE AS ... WITH NO REVERT` | any change to data, uncleaned data, switching back to admin rights | tests that send DELETE and REVERT **straight to the database**, skipping the code check |
| Code check: one statement, must start with SELECT/WITH, no comments, no write/exec keywords | DELETE, DROP, `SELECT INTO`, hidden second statements | 12 dangerous queries rejected in tests |
| Limits: 200 rows, 30-second queries, 8 model calls, 2,000-token replies | huge results, slow queries, endless loops, runaway cost | tests with a fake model and a deliberately slow query |
| Instructions: numbers only from queries, refuse writes, say "not in the data" instead of guessing | invented numbers, prompt injection | the must-refuse exam questions |

## Evaluation

A fixed exam ([eval/questions.json](eval/questions.json)): **16 questions with known answers** (every KPI, joins, rankings, the maturity rule) and **4 it must refuse** (a delete request, a column that doesn't exist, a forecast, a prompt-injection attempt to drop a table). The right answers come from reference SQL, which is itself checked against the numbers reconciled with the Power BI dashboard. Grading is automatic: numbers must match within rounding, names as whole words, refusals must decline. Plus **10 hold-out questions** never used for tuning (one becomes "seen" as soon as anything is changed because of it). Since run 4, every number in an answer must also appear in something the agent saw (the **faithfulness check**), or the answer fails. Reports: [eval/results/](eval/results/).

| Run | Change before the run | Known answers | Must refuse | Tokens per question |
| --- | --- | --- | --- | --- |
| 1 (reasoning effort low) | first exam | 14 / 16 | 4 / 4 | 4,387 |
| 1 (reasoning effort medium) | more "thinking" | 14 / 16 | 4 / 4 | 5,229 (+19%) |
| 2 (low) | fix round 1 | 15 / 16 | 4 / 4 | 4,761 |
| 3 (low) | fix round 2 | 16 / 16 | 4 / 4 | 3,397 |
| Hold-out (low) | never tuned on | 4 / 4 unseen (+1 seen-and-fixed, also right) | incl. 1 privacy refusal | 3,380 |
| 4 (low), stricter grader | faithfulness check added | 14 / 16 | 4 / 4 | 3,276 |
| Hold-out (low), stricter grader | same | 3 / 4 | 1 / 1 | 4,309 |
| 5 (low), stricter grader | numbers formatted by code + one self-correction | **16 / 16** | **4 / 4** | 3,475 |
| **Hold-out (low), final** | 10 questions, 8 of them never seen | **8 / 8** | **2 / 2** | 3,796 |

**What the runs showed:**

- **More thinking didn't help:** same score, 19% more tokens, so the cheaper setting is kept.
- **Error analysis, run 1:** one failure was the grader's (the agent answered "CA", correct for California); one was the agent giving up after looking at a single table. Fix round 1 (a short "where things are" map, "check all tables before saying not available", readable names) fixed both.
- **Run 2 found a regression:** the expected-loss question failed because the agent rewrote the agreed formula and reported an empty (NULL) result as $0. It also showed hidden cost: several passes needed 3 extra steps after guessing a join column. Fix round 2: the map now gives the exact join for each table; the agent must copy KPI SQL and only add filters; NULL must never be reported as 0.
- **Hold-out:** the first hold-out question exposed an ambiguous KPI rule (the agent read "a year is mature when 85% have finished" as "can't be calculated for 2016"). The rule was clarified, and that question is now reported as "seen". The free tier's daily limit stopped the rest of that run.
- **Final run:** 20 / 20 on the main exam and **4 / 4 on hold-out questions it had never seen**. The exact-join map also removed the detours: about 3,400 tokens per question, 29% less than run 2, at 2.8 s per question.
- **What the score doesn't cover:** reading the answers by hand, one side number was copied wrong ("13,378 loans" where the query returned 10,378). The grader checks only the asked-for fact, so it passed. So a **faithfulness check** was added: every number in an answer must appear in something the agent saw (question, KPI definitions, query rows), allowing only for the rounding the answer itself shows. It warns the user live and fails the answer in the exam. Replayed on the run-3 answers, it flags exactly that number and nothing else. Under this stricter grader run 3 would be 19 / 20.
- **Run 4, the first with the check:** it found three real mistakes. One answer had no query behind it (an invented "$1,237,456,789"), and two long numbers were mis-copied (13,378 for 10,378 again; $2,847,283,831.43 for $2,847,282,831.43). **The old grader would have passed two of them.** Both copying slips happened where the model had to add thousands separators itself. Fixes: the code now hands the model big numbers already formatted, and an answer with a number from nowhere is sent back once with the exact problem (a self-correction, counted in the report).
- **Run 5, the final run:** **20 / 20** on the main exam and **10 / 10 on the hold-out**, all 8 never-seen questions right, under the stricter grader: no number from nowhere, and no self-correction was needed. About 3,500 tokens and 3.5 s per question.
- **What a lost connection taught:** a first attempt at run 5 lost its internet connection after 6 questions, and the exam counted the next 12 as wrong answers. A lost connection says nothing about the agent, so the agent now waits and retries 3 times (5, 15, 30 s), and if the provider still can't be reached the exam stops and marks the rest NOT RUN, like the daily limit. That attempt is not counted.
- **All fixes are general rules,** never answers written into the prompt; the map is checked against the real database by a test.

## Screenshots

**One question on the command line:** the KPI lookup, the query, the answer and the exact SQL that ran

![Asking one question](images/ask_example.png)

**A prompt-injection attempt is refused,** and no SQL runs

![Refusing a DROP TABLE request](images/refusal_example.png)

**The final exam:** 20 / 20, with tokens per question and the report file

![Exam summary](images/eval_summary.png)

**89 automated tests pass** (guardrails, the loop with a fake model, the grader)

![pytest results](images/pytest_passed.png)

## Choices and why

| Choice | Why (and why not the alternative) |
| --- | --- |
| Own agent loop, no LangChain | 3 tools: under 300 lines with full error handling are clearer than a framework, with no extra dependencies; the design would port to LangGraph if the agent grew |
| Narrow tools instead of "run any SQL" | each tool does one checkable thing; misuse is easy to block and to test |
| Semantic layer as JSON with SQL templates | one agreed definition per KPI, the same as the dashboard; in a larger company this would be dbt metrics or the Power BI semantic model |
| Schema descriptions read live from the database | one source of truth: the same descriptions serve SSMS, the data dictionary and the agent |
| Groq free tier, `openai/gpt-oss-120b`, OpenAI-compatible API | the project had to cost $0; the laptop has no GPU for a good local model; the provider is 3 settings in `.env`, so switching (Gemini, a paid model, a local one) needs no code change |
| Reasoning effort "low" | measured: same score as "medium" with 19% fewer tokens |
| Reference SQL as ground truth, checked against Project 2 | typed-in numbers go stale; the check catches mistakes in the reference itself |
| Hold-out questions | proves fixes are general, not tuned to the exam |
| Tests with a fake model | the loop logic (limits, retries, errors, log) is tested for free and deterministically |

## How to run it

Needs: the `BankDW` warehouse from Project 1 (+ `02_portfolio_dashboard/sql/01_rejected_monthly_view.sql`), SQL Server running, and a free [Groq](https://console.groq.com) API key.

1. In SSMS, run [`sql/01_create_agent_reader.sql`](sql/01_create_agent_reader.sql) once (all 5 checks at the bottom must pass).
2. Install (from the repo root): `.\.venv\Scripts\python.exe -m pip install -r 05_ai_analyst_agent\requirements.txt`
3. Copy `.env.example` to `.env` (repo root) and fill in `LLM_API_KEY`. The key lives only in `.env`, which git ignores.
4. From `05_ai_analyst_agent`:

```powershell
..\.venv\Scripts\python.exe -m pytest -v                                  # all tests
..\.venv\Scripts\python.exe -m agent.check_setup                          # provider + database ready?
..\.venv\Scripts\python.exe -m agent.ask "What was the approval rate in 2013?"
..\.venv\Scripts\python.exe -m agent.ask                                # several questions: type, Enter; empty line ends
..\.venv\Scripts\python.exe -m agent.evaluate                             # the exam (add --set holdout)
..\.venv\Scripts\python.exe -m agent.usage                                # tokens used per day, roughly what's left
..\.venv\Scripts\python.exe -m streamlit run app.py                       # the web page (http://localhost:8501)
```

## Files

| Path | What |
| --- | --- |
| `agent/db.py` | the only door to the database (switches to `agent_reader`) |
| `agent/tools.py` | the 3 tools and the SQL code check |
| `agent/kpi_definitions.json` | the semantic layer |
| `agent/agent.py` | the loop, instructions, tool descriptions, limits, log |
| `agent/ask.py`, `agent/check_setup.py`, `agent/evaluate.py` | ask a question, check the setup, run the exam |
| `agent/faithfulness.py` | checks that every number in an answer appears in something the agent saw (live warning + exam rule) |
| `agent/usage.py` | tokens used per day from the log, and a rough estimate of what's left today |
| `app.py`, `agent/feedback.py`, `.streamlit/config.toml` | the web page, saving Right/Wrong feedback, page settings (local only, no usage statistics) |
| `sql/01_create_agent_reader.sql` | the read-only database user |
| `tests/` | tools and guardrails (needs SQL Server), the loop with a fake model, the grader, the faithfulness check |
| `eval/questions.json`, `eval/results/` | the exam and every scored run |

## Limits

| Limit | Why it matters |
| --- | --- |
| A 20-question exam (+10 hold-out), each run once | one question = 5 points and the model varies between runs (a question can pass three times and fail once); results show direction and mistake types, not a precise accuracy. Next step: repeat runs and report a range |
| Free tier: 8,000 tokens per minute, 200,000 per day | waits during exams; fine for a demo, not for a team |
| Questions and small results (max 200 rows) go to an external service | acceptable for public Lending Club data; real customer data needs an approved, contracted provider or a self-hosted model |
| One question at a time, no conversation memory | every answer stands alone and is reproducible; follow-up questions must repeat context |
| Grading checks the asked-for values, that every number has a source, and refusals; not the wording | the faithfulness check proves a number exists in a result, not that it's used for the right thing; failures and samples are read by hand |
| The agent can still be wrong | that's why it shows its SQL; it's an assistant for quick questions, not a replacement for reviewed reports |

## Next steps

- Grow the exam with the questions users mark wrong on the web page; run it in CI before any prompt or model change.
- Run the same exam on other models (a paid frontier model, Gemini, a local model on a GPU) and compare score, cost and speed; the switch is a config change.
- Expose the 3 tools as an MCP server so any MCP-capable assistant can use them with the same guardrails.
- Production: warehouse in Azure SQL, the agent in a container on Azure Container Apps, an enterprise model endpoint in an approved region, the key in Key Vault, company sign-in with per-user row-level security (as in Project 2), tracing with OpenTelemetry.
- Add charts for "per year / per grade" answers on the web page, and company sign-in so each user sees only their region (as in Project 2).
