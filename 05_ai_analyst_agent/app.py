"""Ask BankDW in the browser: a small chat page on top of the same agent.

Run from the 05_ai_analyst_agent folder:
    ..\\.venv\\Scripts\\python.exe -m streamlit run app.py
then the browser opens at http://localhost:8501 (only reachable from this laptop).

The page adds nothing to the agent's powers: every question goes through agent.ask(), so the
read-only database user, the SQL check and all limits apply exactly as on the command line.
"""
import os

import streamlit as st

from agent.agent import MAX_STEPS, ask
from agent.feedback import save_feedback

EXAMPLES = [
    "What is the default rate?",
    "Show the default rate for each grade from A to G.",
    "What was the approval rate in 2013?",
    "Which loan purpose has the highest default rate?",
    "What is the expected loss on the loans still running?",
    "How much money is still owed on grade C loans?",
]

st.set_page_config(page_title="Ask BankDW", page_icon=":bar_chart:", layout="wide")

if "history" not in st.session_state:
    st.session_state.history = []      # one entry per answered question
if "pending" not in st.session_state:
    st.session_state.pending = None    # a question chosen from the example buttons
if "votes" not in st.session_state:
    st.session_state.votes = {}        # run_id -> "right" / "wrong"

with st.sidebar:
    st.header("Ask BankDW")
    st.write("Questions in plain English about the Lending Club loan warehouse (2.26 million loans, "
             "27.6 million rejected applications, 2007-2018).")
    st.subheader("Try a question")
    for example in EXAMPLES:
        if st.button(example):
            st.session_state.pending = example
    st.subheader("How an answer is made")
    st.markdown(
        "1. The bank's own KPI definition is looked up (the same as the Power BI dashboard).\n"
        "2. A read-only SQL query is written and run.\n"
        "3. You get the number, the filters used, and the exact SQL that ran."
    )
    st.subheader("Safety")
    st.markdown(
        "- The database user can only **read**.\n"
        "- Only a single SELECT is allowed; max 200 rows, 30 seconds.\n"
        f"- At most {MAX_STEPS} steps per question; every step is logged."
    )
    used = sum(h["tokens"]["input"] + h["tokens"]["output"] for h in st.session_state.history)
    st.caption(f"Model: {os.getenv('LLM_MODEL')}  \nQuestions this session: "
               f"{len(st.session_state.history)}  \nTokens this session: {used:,}")
    if st.button("Clear the conversation"):
        st.session_state.history = []
        st.rerun()

st.title("Ask BankDW")
st.caption("Each question is answered on its own: repeat the details in a follow-up "
           "(\"default rate of grade B in 2014\", not \"and for 2014?\").")


def show_answer(item: dict) -> None:
    with st.chat_message("user"):
        st.write(item["question"])
    with st.chat_message("assistant"):
        if item["status"] == "ok":
            st.markdown(item["answer"])
        else:
            st.warning(item["answer"])
        if item.get("unsupported_numbers"):
            st.warning("Check before using: these numbers appear in no query result: "
                       + ", ".join(f"{v:,.2f}".rstrip("0").rstrip(".") for v in item["unsupported_numbers"]))
        if item["sql_used"]:
            with st.expander("SQL that ran"):
                for sql in item["sql_used"]:
                    st.code(sql, language="sql")
        else:
            st.caption("No query was run, so this answer contains no number from the warehouse.")
        if item.get("trace"):
            with st.expander(f"Steps ({len(item['trace'])})"):
                for t in item["trace"]:
                    st.markdown(f"**{t['step']}. {t['tool']}** `{t['arguments']}`  \n-> {t['outcome']}")
        tokens = item["tokens"]["input"] + item["tokens"]["output"]
        st.caption(f"{item['steps']} step(s) | {tokens:,} tokens | {item['seconds']} s | log id {item['run_id']}")

        run_id = item["run_id"]
        voted = st.session_state.votes.get(run_id)
        if voted:
            st.caption(f"Thanks, your feedback was saved: this answer is marked as {voted}.")
        else:
            st.markdown("**Was this answer correct?**")
            st.caption("Optional. Your vote is saved in logs/feedback.jsonl so the team can review wrong answers "
                       "and add them to the agent's test questions. It does not change this answer.")
            left, right, _ = st.columns([1, 1, 4])
            for column, vote, label in ((left, "right", "Yes, correct"), (right, "wrong", "No, it's wrong")):
                if column.button(label, key=f"{vote}_{run_id}"):
                    save_feedback(run_id, item["question"], item["answer"], item["sql_used"], vote)
                    st.session_state.votes[run_id] = vote
                    st.rerun()


for item in st.session_state.history:
    show_answer(item)

question = st.chat_input("Ask a question about the loan warehouse")
if st.session_state.pending:
    question, st.session_state.pending = st.session_state.pending, None

if question:
    with st.spinner("Looking up definitions and querying the warehouse... "
                    "(the free AI tier may add short waits)"):
        result = ask(question, verbose=False)
    st.session_state.history.append(result)
    st.rerun()
