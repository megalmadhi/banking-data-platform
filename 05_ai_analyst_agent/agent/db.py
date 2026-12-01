"""Database connection for the agent: always as the read-only user agent_reader.

Settings come from the .env file in the repo root (same as Project 1).
The connection opens with your Windows login, then immediately switches to agent_reader
WITH NO REVERT, so everything after that runs with read-only rights on the dw schema.
"""
import os
from pathlib import Path

import pyodbc
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

SERVER = os.getenv("MSSQL_SERVER", "localhost")
DATABASE = os.getenv("MSSQL_DATABASE", "BankDW")
DRIVER = os.getenv("MSSQL_DRIVER", "ODBC Driver 18 for SQL Server")

AGENT_USER = "agent_reader"
LOGIN_TIMEOUT_SECONDS = 10
QUERY_TIMEOUT_SECONDS = 30

# Connection pooling would reuse a connection that is already switched to agent_reader,
# and SQL Server cannot reset such a connection. A fresh connection per call is simple and safe.
pyodbc.pooling = False


def get_agent_connection() -> pyodbc.Connection:
    """Open a new connection that can only read the dw schema."""
    conn_str = (
        f"DRIVER={{{DRIVER}}};SERVER={SERVER};DATABASE={DATABASE};"
        "Trusted_Connection=yes;TrustServerCertificate=yes;"
    )
    conn = pyodbc.connect(conn_str, autocommit=True, timeout=LOGIN_TIMEOUT_SECONDS)
    conn.execute(f"EXECUTE AS USER = '{AGENT_USER}' WITH NO REVERT;")

    acting_as = conn.execute("SELECT USER_NAME()").fetchone()[0]
    if acting_as != AGENT_USER:
        conn.close()
        raise RuntimeError(f"Expected to act as {AGENT_USER}, but acting as {acting_as}.")

    conn.timeout = QUERY_TIMEOUT_SECONDS
    return conn
