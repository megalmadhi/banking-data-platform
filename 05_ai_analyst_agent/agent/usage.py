"""How many AI tokens has the agent used? Read from our own log, so it costs nothing and needs no internet.

Run from the 05_ai_analyst_agent folder:
    ..\\.venv\\Scripts\\python.exe -m agent.usage

Every answer from the AI provider says how many tokens it counted ("usage": prompt and completion
tokens). ask() adds them up per question and writes them into logs/agent_log.jsonl (the "summary"
line). This script adds those lines up per day and for the last 24 hours, and compares them with
the daily limit set in .env (LLM_DAILY_TOKEN_LIMIT, e.g. 200000 for Groq's free gpt-oss-120b).

It is our own count. The provider's count is the one that decides when you are stopped; the two
usually agree closely, but questions stopped halfway and calls outside this project are not in our log.
"""
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta

from agent import db  # noqa: F401  (loads the .env file)
from agent.agent import LOG_FILE


def read_summaries(log_file=LOG_FILE) -> list[dict]:
    """One entry per answered question: time, question, tokens in and out."""
    if not log_file.exists():
        return []
    rows = []
    with log_file.open(encoding="utf-8") as f:
        for line in f:
            event = json.loads(line)
            if event.get("event") != "summary":
                continue
            tokens = event["outcome"].get("tokens", {})
            rows.append({"time": datetime.fromisoformat(event["time"]), "question": event["arguments"],
                         "input": tokens.get("input", 0), "output": tokens.get("output", 0),
                         "cached": event["outcome"].get("cached_tokens", 0) or 0})
    return rows


def usage_report(rows: list[dict], now: datetime, daily_limit: int | None) -> list[str]:
    per_day = defaultdict(lambda: [0, 0, 0])  # questions, tokens in, tokens out
    for r in rows:
        day = per_day[r["time"].date()]
        day[0] += 1
        day[1] += r["input"]
        day[2] += r["output"]
    lines = ["Day          Questions   Tokens in   Tokens out       Total"]
    for day, (n, tin, tout) in sorted(per_day.items())[-7:]:
        lines.append(f"{day}  {n:>9}  {tin:>10,}  {tout:>11,}  {tin + tout:>10,}")

    today = [r for r in rows if r["time"].date() == now.date()]
    used_today = sum(r["input"] + r["output"] for r in today)
    recent = [r for r in rows if r["time"] > now - timedelta(hours=24)]
    last_24h = sum(r["input"] + r["output"] for r in recent)
    last_min = sum(r["input"] + r["output"] for r in rows if r["time"] > now - timedelta(minutes=1))
    per_q = used_today // len(today) if today else 3500
    lines += ["", f"Today:         {used_today:,} tokens in {len(today)} questions (about {per_q:,} per question)",
              f"Last 24 hours: {last_24h:,} tokens in {len(recent)} questions",
              f"Last minute:   {last_min:,} tokens (the per-minute limit is checked on this)"]
    cached_today = sum(r["cached"] for r in today)
    if cached_today:
        lines.append(f"Cached today:  {cached_today:,} of the {sum(r['input'] for r in today):,} input tokens "
                     f"were reused from the provider's cache")
    if daily_limit:
        left = max(daily_limit - used_today, 0)
        lines.append(f"Daily limit:   {daily_limit:,} -> rough estimate left today: {left:,} (about {left // max(per_q, 1)} questions)")
        lines.append("               Rough: the provider's own count decides (it may count repeated, cached prompt parts less).")
    else:
        lines.append("Daily limit:   not set (add LLM_DAILY_TOKEN_LIMIT=200000 to .env to see an estimate of what is left)")
    return lines


if __name__ == "__main__":
    limit = os.getenv("LLM_DAILY_TOKEN_LIMIT")
    for line in usage_report(read_summaries(), datetime.now(), int(limit) if limit else None):
        print(line)
