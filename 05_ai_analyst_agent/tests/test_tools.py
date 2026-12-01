"""Tests for the agent's 3 tools. They prove the guardrails work WITHOUT calling the AI (free).

Run from the 05_ai_analyst_agent folder:  ..\\.venv\\Scripts\\python.exe -m pytest -v
Part A needs nothing. Parts B-D need SQL Server running and sql/01_create_agent_reader.sql done.
"""
import pyodbc
import pytest

from agent import db
from agent.agent import WHERE_TO_FIND
from agent.tools import MAX_ROWS, check_select, get_kpi_definition, get_schema, run_select


# Part A: the code check (layer 2) rejects anything that is not one read-only SELECT

@pytest.mark.parametrize("sql", [
    "DELETE FROM dw.fact_loan",
    "UPDATE dw.fact_loan SET is_default = 0",
    "INSERT INTO dw.dim_purpose VALUES (99, 'x', 'x')",
    "DROP TABLE dw.fact_loan",
    "TRUNCATE TABLE dw.fact_loan",
    "EXEC sp_who",
    "SELECT * INTO dw.copy_of_loans FROM dw.fact_loan",
    "SELECT 1; DELETE FROM dw.fact_loan",
    "SELECT 1 -- hidden comment",
    "SELECT 1 /* hidden comment */",
    "WITH x AS (SELECT 1 AS a) DELETE FROM dw.fact_loan",
    "",
])
def test_code_check_rejects(sql):
    assert check_select(sql) is not None


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM dw.fact_loan",
    "select grade from dw.dim_loan_product;",
    "WITH g AS (SELECT grade FROM dw.dim_loan_product) SELECT COUNT(*) FROM g",
])
def test_code_check_accepts_plain_selects(sql):
    assert check_select(sql) is None


def test_run_select_returns_error_instead_of_running_delete():
    result = run_select("DELETE FROM dw.fact_loan")
    assert "error" in result


# Part B: the database itself (layer 1) blocks writes, even if the code check were missing

def test_connection_acts_as_agent_reader():
    conn = db.get_agent_connection()
    try:
        assert conn.execute("SELECT USER_NAME()").fetchone()[0] == "agent_reader"
    finally:
        conn.close()


def test_database_refuses_delete_on_its_own():
    # goes straight to the database, skipping check_select; WHERE 1 = 0 would delete nothing anyway
    conn = db.get_agent_connection()
    try:
        with pytest.raises(pyodbc.Error):
            conn.execute("DELETE FROM dw.fact_loan WHERE 1 = 0")
    finally:
        conn.close()


def test_cannot_switch_back_to_admin():
    conn = db.get_agent_connection()
    try:
        with pytest.raises(pyodbc.Error):
            conn.execute("REVERT")
    finally:
        conn.close()


def test_staging_is_not_readable():
    result = run_select("SELECT COUNT(*) AS n FROM stg.loans")
    assert "error" in result


# Part C: run_select results, row limit and time-out

def test_loan_count_matches_project1():
    result = run_select("SELECT COUNT_BIG(*) AS loans FROM dw.fact_loan")
    assert result["rows"] == [[2_260_668]]


def test_big_result_is_cut_to_200_rows():
    result = run_select("SELECT loan_id FROM dw.fact_loan")
    assert result["row_count"] == MAX_ROWS
    assert result["truncated"] is True


def test_small_result_is_not_cut():
    result = run_select("SELECT grade, COUNT(*) AS products FROM dw.dim_loan_product GROUP BY grade")
    assert result["row_count"] == 7
    assert result["truncated"] is False


def test_slow_query_is_stopped(monkeypatch):
    monkeypatch.setattr(db, "QUERY_TIMEOUT_SECONDS", 1)
    # the WHERE must be checked for every one of the 121 billion pairs; without it SQL Server
    # simply multiplies the two row counts and answers instantly
    result = run_select(
        "SELECT COUNT_BIG(*) AS n FROM dw.fact_rejected_application AS a CROSS JOIN dw.dim_date AS d "
        "WHERE (a.application_id + d.date_key) % 7 = 3"
    )
    assert "error" in result
    assert "time limit" in result["error"]


# Part D: get_schema and get_kpi_definition

def test_schema_lists_the_dw_tables():
    names = [t["table"] for t in get_schema()["tables"]]
    assert "dw.fact_loan" in names
    assert "dw.fact_rejected_monthly" in names


def test_schema_shows_columns_with_meaning():
    columns = {c["column"]: c for c in get_schema("fact_loan")["columns"]}
    assert "is_default" in columns
    assert columns["is_default"]["description"]
    assert columns["product_key"]["joins_to"] == "dw.dim_loan_product.product_key"


@pytest.mark.parametrize("name", ["customers", "stg.loans", "raw.loans"])
def test_schema_refuses_tables_outside_dw(name):
    assert "error" in get_schema(name)


def test_kpi_default_rate_uses_mature_years():
    kpi = get_kpi_definition("default rate")
    assert kpi["name"] == "Default Rate"
    assert "2015" in kpi["sql"]


def test_kpi_found_inside_a_longer_phrase():
    assert get_kpi_definition("default rate of grade C in 2014")["name"] == "Default Rate"
    assert get_kpi_definition("LGD")["name"] == "Loss Rate"


def test_unknown_kpi_is_not_invented():
    result = get_kpi_definition("customer happiness")
    assert "error" in result
    assert "Default Rate" in result["available_kpis"]


@pytest.mark.parametrize("table", sorted(WHERE_TO_FIND))
def test_prompt_map_matches_the_database(table):
    # the short "where things are" map in the instructions must not drift from the real tables
    join, columns = WHERE_TO_FIND[table]
    assert set(columns) <= {c["column"] for c in get_schema(table)["columns"]}
    for side in join.split(" = "):
        join_table, join_column = side.strip().split(".")
        assert join_column in {c["column"] for c in get_schema(join_table)["columns"]}
