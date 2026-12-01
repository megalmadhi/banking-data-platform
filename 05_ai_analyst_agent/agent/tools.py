"""The 3 tools the AI agent may call.

The AI never touches the database itself: it can only ASK for one of these functions,
and our code decides whether and how to run it. Each tool returns a plain dict
(it never raises), so an error can be sent back to the AI, which then fixes its request.

    get_schema(table_name=None)  -> the dw tables, or the columns of one table, with descriptions
    get_kpi_definition(name)     -> the bank's agreed definition + SQL of a KPI
    run_select(sql)              -> runs ONE read-only SELECT, max 200 rows, 30 s time-out
"""
import datetime
import decimal
import json
import re
from pathlib import Path

import pyodbc

from agent.db import get_agent_connection

MAX_ROWS = 200
KPI_FILE = Path(__file__).with_name("kpi_definitions.json")

# words that change data, change the database or run other code: never allowed in a query
FORBIDDEN_WORDS = {
    "INSERT", "UPDATE", "DELETE", "MERGE", "TRUNCATE", "DROP", "ALTER", "CREATE",
    "GRANT", "REVOKE", "DENY", "EXEC", "EXECUTE", "INTO", "BULK", "OPENROWSET",
    "OPENQUERY", "OPENDATASOURCE", "BACKUP", "RESTORE", "DBCC", "SHUTDOWN", "KILL",
    "WAITFOR", "USE", "REVERT", "SETUSER", "RECONFIGURE",
}


def get_schema(table_name: str | None = None) -> dict:
    """No name: list the dw tables and views. With a name: its columns, types, keys and meaning."""
    try:
        conn = get_agent_connection()
        try:
            tables = conn.execute("""
                SELECT o.name,
                       CASE o.type WHEN 'V' THEN 'view' ELSE 'table' END,
                       CAST(ep.value AS NVARCHAR(500))
                FROM sys.objects AS o
                LEFT JOIN sys.extended_properties AS ep
                       ON ep.major_id = o.object_id AND ep.minor_id = 0 AND ep.name = 'MS_Description'
                WHERE o.schema_id = SCHEMA_ID('dw') AND o.type IN ('U', 'V')
                ORDER BY o.name
            """).fetchall()
            known = {t[0].lower(): t[0] for t in tables}

            if not table_name:
                return {
                    "tables": [{"table": f"dw.{n}", "kind": k, "description": d} for n, k, d in tables],
                    "tip": "Call get_schema with one table name to see its columns.",
                }

            short = table_name.strip().strip("[]").lower()
            if short.startswith("dw."):
                short = short[3:]
            if short not in known:
                return {
                    "error": f"Unknown table '{table_name}'. Only tables in the dw schema can be used.",
                    "available_tables": [f"dw.{n}" for n in known.values()],
                }

            full_name = f"dw.{known[short]}"
            rows = conn.execute("""
                SELECT c.name, TYPE_NAME(c.user_type_id), c.max_length, c.precision, c.scale,
                       c.is_nullable,
                       CAST(ep.value AS NVARCHAR(500)),
                       OBJECT_NAME(fk.referenced_object_id),
                       COL_NAME(fk.referenced_object_id, fk.referenced_column_id)
                FROM sys.columns AS c
                LEFT JOIN sys.extended_properties AS ep
                       ON ep.major_id = c.object_id AND ep.minor_id = c.column_id AND ep.name = 'MS_Description'
                LEFT JOIN sys.foreign_key_columns AS fk
                       ON fk.parent_object_id = c.object_id AND fk.parent_column_id = c.column_id
                WHERE c.object_id = OBJECT_ID(?)
                ORDER BY c.column_id
            """, full_name).fetchall()

            columns = []
            for name, type_name, max_len, precision, scale, nullable, description, ref_table, ref_col in rows:
                columns.append({
                    "column": name,
                    "type": _type_label(type_name, max_len, precision, scale),
                    "null_allowed": bool(nullable),
                    "joins_to": f"dw.{ref_table}.{ref_col}" if ref_table else None,
                    "description": description,
                })
            return {"table": full_name, "columns": columns}
        finally:
            conn.close()
    except pyodbc.Error as e:
        return {"error": f"Database error: {_short_error(e)}"}


def get_kpi_definition(name: str) -> dict:
    """Return the agreed definition of a KPI, found by its name or a synonym."""
    kpis = json.loads(KPI_FILE.read_text(encoding="utf-8"))
    all_names = [k["name"] for k in kpis]
    wanted = (name or "").strip().lower()

    if wanted in ("", "list", "all"):
        return {"available_kpis": all_names}

    # 1. exact match on the name or a synonym
    for kpi in kpis:
        if wanted == kpi["name"].lower() or wanted in kpi["synonyms"]:
            return kpi

    # 2. the longest synonym found inside the request wins ("default rate of grade C" -> Default Rate)
    best, best_len = None, 0
    for kpi in kpis:
        for word in [kpi["name"].lower()] + kpi["synonyms"]:
            if word in wanted and len(word) > best_len:
                best, best_len = kpi, len(word)
    if best:
        return best

    return {
        "error": f"No agreed definition for '{name}'. Do not invent one; tell the user it is not a defined KPI.",
        "available_kpis": all_names,
    }


def check_select(sql: str) -> str | None:
    """Return why the query is not allowed, or None if it is a single read-only SELECT."""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        return "The query is empty."
    if "--" in text or "/*" in text:
        return "Comments are not allowed in the query. Remove them and try again."
    if ";" in text:
        return "Only ONE statement is allowed (no ';' inside the query)."

    words = re.findall(r"[A-Za-z_]+", text.upper())
    if words[0] not in ("SELECT", "WITH"):
        return "Only read-only queries are allowed: the query must start with SELECT or WITH."
    blocked = sorted(set(words) & FORBIDDEN_WORDS)
    if blocked:
        return f"Not allowed in a read-only query: {', '.join(blocked)}."
    return None


def run_select(sql: str) -> dict:
    """Run one read-only SELECT as agent_reader. Returns at most MAX_ROWS rows."""
    problem = check_select(sql)
    if problem:
        return {"error": problem}

    text = sql.strip().rstrip(";").strip()
    try:
        conn = get_agent_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(text)
            if cursor.description is None:
                return {"error": "The query returned no table."}
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchmany(MAX_ROWS + 1)  # one extra row tells us whether there were more
        finally:
            conn.close()
    except pyodbc.Error as e:
        return {"error": f"SQL Server error: {_short_error(e)}"}

    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]
    result = {
        "columns": columns,
        "rows": [[_plain(value) for value in row] for row in rows],
        "row_count": len(rows),
        "truncated": truncated,
    }
    if truncated:
        result["note"] = f"Only the first {MAX_ROWS} rows are shown. Aggregate (GROUP BY, SUM, COUNT) instead of listing rows."
    return result


def _type_label(type_name: str, max_len: int, precision: int, scale: int) -> str:
    if type_name in ("decimal", "numeric"):
        return f"DECIMAL({precision},{scale})"
    if type_name in ("varchar", "char"):
        return f"{type_name.upper()}({max_len})"
    if type_name in ("nvarchar", "nchar"):
        return f"{type_name.upper()}({max_len // 2})"
    return type_name.upper()


def _plain(value):
    """Turn database values into simple JSON values (numbers, text, dates as text)."""
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


def _short_error(error: pyodbc.Error) -> str:
    """The useful part of a pyodbc error, without the long driver prefix."""
    message = str(error.args[-1]) if error.args else str(error)
    if "HYT00" in str(error.args) or "timeout" in message.lower():
        return "The query took longer than the time limit and was stopped. Make it simpler or more filtered."
    message = re.sub(r"\[Microsoft\]\[ODBC Driver \d+ for SQL Server\]\[SQL Server\]", "", message)
    return re.sub(r"\s*\(\d+\)\s*\(SQLExecDirectW\)", "", message).strip()
