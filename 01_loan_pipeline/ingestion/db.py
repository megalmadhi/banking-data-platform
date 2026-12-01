"""Connection helper for the local SQL Server, shared by every pipeline script.

Settings come from the .env file in the repo root, never from the code.
Uses Windows Authentication (your Windows login), the same as SSMS.
Run `python 01_loan_pipeline/ingestion/db.py` to test the connection.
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


def get_connection(database: str = DATABASE) -> pyodbc.Connection:
    """Open a pyodbc connection (autocommit, so DDL like CREATE DATABASE works)."""
    conn_str = (
        f"DRIVER={{{DRIVER}}};SERVER={SERVER};DATABASE={database};"
        "Trusted_Connection=yes;TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str, autocommit=True)


if __name__ == "__main__":
    with get_connection("master") as conn:
        user, version = conn.execute("SELECT SUSER_SNAME(), @@VERSION").fetchone()
    print(f"Connected to {SERVER} as {user}\n{version.splitlines()[0]}")
