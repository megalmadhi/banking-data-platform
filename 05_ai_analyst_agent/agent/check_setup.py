"""Checks the 2 things the agent needs, without using any of the free daily quota:
1. the AI provider (Groq) accepts the key and offers the chosen model (listing models is not a chat request),
2. SQL Server answers as the read-only user agent_reader.

Run from the 05_ai_analyst_agent folder:  ..\\.venv\\Scripts\\python.exe -m agent.check_setup
"""
import os

import openai

from agent.db import get_agent_connection  # also loads the .env file


def check_ai_provider() -> bool:
    base_url = os.getenv("LLM_BASE_URL", "")
    model = os.getenv("LLM_MODEL", "")
    key = os.getenv("LLM_API_KEY", "")
    missing = [name for name, value in
               [("LLM_BASE_URL", base_url), ("LLM_MODEL", model), ("LLM_API_KEY", key)] if not value]
    if missing:
        print(f"AI provider: missing in .env: {', '.join(missing)}")
        return False
    try:
        client = openai.OpenAI(base_url=base_url, api_key=key)
        model_ids = [m.id for m in client.models.list()]
    except openai.AuthenticationError:
        print("AI provider: key REFUSED. Copy it again from the Groq console (no spaces, no quotes).")
        return False
    except openai.APIConnectionError:
        print(f"AI provider: could not reach {base_url}. Check the internet connection and LLM_BASE_URL.")
        return False
    if model not in model_ids:
        print(f"AI provider: key works, but model '{model}' is not offered. Available: {', '.join(sorted(model_ids))}")
        return False
    print(f"AI provider: OK ({base_url}, model {model} available)")
    return True


def check_database() -> bool:
    try:
        conn = get_agent_connection()
        try:
            user, loans = conn.execute("SELECT USER_NAME(), COUNT_BIG(*) FROM dw.fact_loan").fetchone()
        finally:
            conn.close()
    except Exception as e:  # any failure here means the same thing: the database part is not ready
        print(f"Database: FAILED. {e}")
        print("Is SQL Server running, and did you run sql/01_create_agent_reader.sql in SSMS?")
        return False
    print(f"Database: OK (acting as {user}, {loans:,} loans in dw.fact_loan)")
    return True


if __name__ == "__main__":
    ai_ok = check_ai_provider()
    db_ok = check_database()
    print("Setup complete." if ai_ok and db_ok else "Setup not complete yet: fix the line(s) above.")
