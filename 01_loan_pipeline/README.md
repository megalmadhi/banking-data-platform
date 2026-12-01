# Project 1 - Loan Data Pipeline

Turns two raw Lending Club files (2.26M accepted loans, 27.6M rejected applications, 3.3 GB) into a clean,
tested **star schema** in **SQL Server** (`BankDW`), ready for Power BI.
Python only loads the files; **all cleaning and modeling is T-SQL**.

```mermaid
flowchart LR
    A[accepted loans CSV<br/>1.6 GB] -->|load_raw.py<br/>Python + bcp| R1[raw.loans]
    B[rejected apps CSV<br/>1.7 GB] -->|load_raw.py rejected| R2[raw.rejected_applications]
    R1 -->|03_staging.sql| S1[stg.loans]
    R2 -->|05_staging_rejected.sql| S2[stg.rejected_applications]
    S1 --> D[06 dimensions]
    S2 --> D
    D --> F[07 facts]
    F --> T[08 data quality tests]
    F --> P[Power BI<br/>Project 2]
```

| Layer | Schema | What it holds |
|---|---|---|
| Raw | `raw` | The CSV files exactly as received, all text (audit trail) |
| Staging | `stg` | Cleaned and typed: 11 fixes for loans (F1-F11), 9 for rejected (R1-R9) |
| Warehouse | `dw` | Kimball star schema: 2 facts, 6 dimensions, foreign keys, CHECK constraints |

## Star schema

The full ERD (diagram of the tables and their keys) and every column are in **[DATA_DICTIONARY.md](DATA_DICTIONARY.md)**.

| Table | Grain (one row =) | Rows |
|---|---|---|
| `fact_loan` | one loan | 2,260,668 |
| `fact_rejected_application` | one rejected application | 27,648,741 |
| `dim_date` | one day, 2007-2018 | 4,383 |
| `dim_state` | one state (+ Unknown) | 52 |
| `dim_loan_product` | term + sub-grade | 70 |
| `dim_purpose` | loan purpose | 14 |
| `dim_loan_status` | status combination | 8 |
| `dim_borrower_profile` | combination of borrower traits | 256 |

`dim_date` and `dim_state` are shared by both facts (conformed dimensions), which makes approval rates possible.

## Screenshots

**Star schema** (SSMS database diagram)

![Star schema](images/star_schema.png)

**The tables in SQL Server**: raw → stg → dw

![Tables in SSMS](images/ssms_tables.png)

**Data quality tests**: 19 PASS, 2 WARN, 0 FAIL

![Data quality tests](images/dq_tests.png)

**First insight**: default rate rises from 6% (grade A) to almost 50% (grade G)

![Default rate by grade](images/default_by_grade.png)

## How to run

One time setup (from the repo root): see the main [README](../README.md) (`.env`, `.venv`, `pip install -r requirements.txt`).
Put the two CSV files in `01_loan_pipeline/data/raw/`.

1. Load the raw tables (Python + bcp, ~20 min, only when the files change):
   ```powershell
   .\.venv\Scripts\python.exe 01_loan_pipeline\ingestion\load_raw.py            # accepted loans -> raw.loans
   .\.venv\Scripts\python.exe 01_loan_pipeline\ingestion\load_raw.py rejected   # rejected file  -> raw.rejected_applications
   ```
2. Build everything else in SSMS: open `sql/10_run_all.sql`, set `sqlfolder` to your copy's `sql` folder, turn on **Query → SQLCMD Mode**, press F5 (~10 min).
   It runs 03 → 05 → 06 → 07 → 08 → 09 and stops at the first error or failed test.

Each SQL file can also be run on its own in SSMS (F5) in that order. Loader logs: `01_loan_pipeline/logs/`.

## Files

| File | What it does |
|---|---|
| `ingestion/load_raw.py` | CSV → tab file → `bcp` bulk load into a raw table; logs progress, checks row counts |
| `ingestion/db.py` | SQL Server connection (Windows login, settings in `.env`) |
| `ingestion/run_sql.py` | Runs a `.sql` file from Python (splits on `GO` like SSMS) |
| `sql/00_create_database.sql` | Creates `BankDW` |
| `sql/01_create_raw_table.sql` | `raw.loans` (46 text columns), run by the loader |
| `sql/02_profile_raw.sql` | Profiling queries Q1-Q9 (read-only) |
| `sql/03_staging.sql` | `raw.loans` → `stg.loans` (fixes F1-F11, quality flags, checks) |
| `sql/04_create_raw_rejected_table.sql` | `raw.rejected_applications` (9 text columns), run by the loader |
| `sql/05_staging_rejected.sql` | rejected raw → `stg.rejected_applications` (fixes R1-R9), approval rate |
| `sql/06_dw_dimensions.sql` | The 6 dimensions with surrogate keys |
| `sql/07_dw_facts.sql` | The 2 fact tables with foreign keys and CHECK constraints, reconciliation checks |
| `sql/08_dq_tests.sql` | 21 data quality tests, logged to `dw.dq_test_log` |
| `sql/09_data_dictionary.sql` | Stores a description on every warehouse table and column, lists the dictionary |
| `sql/10_run_all.sql` | Runs 03-09 in order (SSMS, SQLCMD mode) |
| `DATA_DICTIONARY.md` | ERD + every table and column of the warehouse, as a document |

## Data quality

| Where | What |
|---|---|
| Loader | Rows in the table = rows read from the file, or it stops |
| Staging | `TRY_CAST`, `NOT NULL` rules, placeholders → NULL, suspicious values flagged (never deleted) |
| Warehouse | Primary keys, foreign keys, `UNIQUE` dimension values, CHECK constraints |
| `08_dq_tests.sql` | 21 tests (completeness, uniqueness, validity, consistency): **19 PASS, 2 WARN, 0 FAIL** |

The 2 warnings are known source issues, kept and counted: 1,288 rejected applications asking for $0 and
22 with an empty state (mapped to an Unknown state).

## Key findings

| Finding | Number |
|---|---|
| Default rate by grade (finished loans) | A 6.0% → B 13.4% → C 22.4% → D 30.4% → E 38.4% → F 45.2% → G 49.7% |
| Default rate by issue year | 13.7% (2009) → 23.3% (2016); 2018 looks low (15.8%) only because most of those loans are still running |
| Approval rate by year | 15.1% (2013) → 5.0% (2018): the lender became much stricter |
| Approval rate by region | West 8.6%, Northeast 8.3%, Midwest 7.5%, South 6.7% |
| Accepted vs rejected | Rejected applicants: ~65 points lower credit score, DTI about twice as high |

## Profiling findings → cleaning fixes

| # | Finding | Fix in staging |
|---|---|---|
| F1 | 33 rows are summary lines, not loans | removed |
| F2 | `id` unique for all 2,260,668 loans | primary key |
| F3 | Dates as text `Dec-2015` | real dates |
| F4 | 9 statuses incl. "Does not meet the credit policy" | 6 statuses + `is_default` |
| F5 | ~39% still `Current` | `is_default` = NULL, excluded from default rates |
| F6 | `term` = ` 36 months` | 36 / 60 |
| F7 | `emp_length` = `< 1 year` ... `10+ years` | 0-10, NULL = unknown |
| F8 | rare `ANY` / `NONE` / `OTHER` home ownership | grouped as `OTHER` |
| F9 | 1,667 incomes of 0 | kept, flagged |
| F10 | DTI -1 and 999 placeholders; DTI > 50 are real joint applications | placeholders → NULL; > 50 flagged |
| F11 | credit card use above 100% for 7,343 loans | kept, flagged |
| R1-R9 | rejected file: no ID, text dates, `10%` DTI, placeholders, risk score 0, `481xx` zips, 918 empty policy codes | see `sql/05_staging_rejected.sql` |

## How I'd take this to production
This pipeline loads a one-time public snapshot, so it is built as a full, re-runnable reload. With a live source, the next steps would be:

| Area | Today | In production |
|---|---|---|
| Loading | full reload of 2 CSV files | **incremental** loads with a watermark (only new or changed loans), `MERGE` into staging |
| History | final status only | a **monthly snapshot fact** (balance and status per loan per month) + **SCD type 2** on dimensions that change |
| Running it | `10_run_all.sql` by hand | **orchestration** (SQL Server Agent, Azure Data Factory or Airflow): load → stage → warehouse → tests → refresh Power BI, with retries and alerts |
| Data quality | 21 tests, logged | tests as **gates** (a FAIL stops the run and alerts) + freshness and volume checks |
| Code changes | run in SSMS | Git + **CI**: every change builds the warehouse in a test database (SQL Server in Docker) and runs the tests before it is merged |
| Environments, security | one local database, Windows login | dev / test / prod, secrets in a vault, read-only logins for BI and the AI agent, masking of personal fields |
| Speed | row-store tables | **columnstore** indexes and partitioning by issue year on the fact tables |
| Platform | laptop SQL Server | Azure SQL Database (or Fabric/Synapse) with the same star schema |

These steps weren't built because the source is a static snapshot: nothing new arrives and nothing changes, so a full,
re-runnable reload is the simpler and always-correct design. They become worth building as soon as the data starts moving.

## Documentation

- [DATA_DICTIONARY.md](DATA_DICTIONARY.md): ERD and every warehouse table and column
