"""Load a Lending Club CSV into BankDW (ELT: Extract + Load, no cleaning).

Two datasets:
  loans     accepted loans    -> raw.loans                  (2.26M rows, 46 of 151 columns)
  rejected  rejected requests -> raw.rejected_applications  (~27.6M rows, all 9 columns)

Steps:
  1. Run the SQL files that create the database and the raw table
  2. Read the CSV in chunks (too big to read at once); a .csv.gz also works
  3. Write them to a tab-separated file (tabs/newlines inside text are replaced)
  4. Bulk-load that file with Microsoft's bcp tool (much faster than INSERTs)
  5. Check that rows in the database == rows read from the CSV

Running it twice gives the same result (the table is recreated each time).

Usage:  python 01_loan_pipeline/ingestion/load_raw.py            (accepted loans)
        python 01_loan_pipeline/ingestion/load_raw.py rejected   (rejected applications)
"""
import logging
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from db import DATABASE, SERVER, get_connection
from run_sql import run_file

PIPELINE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = PIPELINE_DIR / "data" / "raw"
SQL_DIR = PIPELINE_DIR / "sql"
LOG_PATH = PIPELINE_DIR / "logs" / "load_raw.log"
CHUNK_SIZE = 500_000

DATASETS = {
    "loans": {
        "file": "accepted_2007_to_2018Q4.csv",
        "table": "raw.loans",
        "sql": "01_create_raw_table.sql",
        "same_names": True,     # CSV header names = table column names
    },
    "rejected": {
        "file": "rejected_2007_to_2018Q4.csv",
        "table": "raw.rejected_applications",
        "sql": "04_create_raw_rejected_table.sql",
        "same_names": False,    # CSV names have spaces -> matched by position
    },
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG_PATH, encoding="utf-8"), logging.StreamHandler()],
)
log = logging.getLogger("load_raw")


def find_csv(name: str) -> Path:
    """Use the .csv if it is there, otherwise the zipped .csv.gz (pandas unzips it)."""
    for path in (RAW_DIR / name, RAW_DIR / f"{name}.gz"):
        if path.exists():
            return path
    log.error("File not found in %s: %s or %s.gz", RAW_DIR, name, name)
    sys.exit(1)


def table_columns(table: str) -> list[str]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT name FROM sys.columns WHERE object_id = OBJECT_ID(?) ORDER BY column_id", table
        ).fetchall()
    return [r[0] for r in rows if r[0] not in ("source_file", "loaded_at")]


def write_tsv(csv_path: Path, tsv_path: Path, columns: list[str], same_names: bool) -> int:
    """CSV -> tab-separated UTF-8 file in the same column order as the table."""
    loaded_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    usecols = columns if same_names else None
    rows = 0
    with open(tsv_path, "w", encoding="utf-8", newline="\n") as out:
        chunks = pd.read_csv(csv_path, usecols=usecols, dtype=str,
                             chunksize=CHUNK_SIZE, keep_default_na=False)
        for n, chunk in enumerate(chunks, 1):
            if same_names:
                chunk = chunk[columns]
            else:
                if len(chunk.columns) != len(columns):
                    log.error("CSV has %d columns, table has %d", len(chunk.columns), len(columns))
                    sys.exit(1)
                chunk.columns = columns
            chunk = chunk.replace(r"[\t\r\n]+", " ", regex=True)
            chunk["source_file"] = csv_path.name
            chunk["loaded_at"] = loaded_at
            chunk.to_csv(out, sep="\t", index=False, header=False, lineterminator="\n")
            rows += len(chunk)
            log.info("chunk %d prepared, %s rows so far", n, f"{rows:,}")
    return rows


def bulk_load(table: str, tsv_path: Path) -> None:
    cmd = ["bcp", f"{DATABASE}.{table}", "in", str(tsv_path),
           "-S", SERVER, "-T",            # -T = Windows login
           "-c", "-C", "65001",           # text file, UTF-8
           "-t", "\\t", "-r", "0x0a",     # tab between fields, LF between rows
           "-b", "500000", "-h", "TABLOCK", "-u"]
    log.info("bcp bulk load into %s started", table)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or "Error" in result.stdout:
        log.error("bcp failed:\n%s\n%s", result.stdout[-2000:], result.stderr[-2000:])
        sys.exit(1)
    copied = [line for line in result.stdout.splitlines() if "rows copied" in line]
    log.info("bcp: %s", copied[-1] if copied else "finished")


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "loans"
    if name not in DATASETS:
        sys.exit(f"Unknown dataset '{name}'. Choose one of: {', '.join(DATASETS)}")
    ds = DATASETS[name]
    csv_path = find_csv(ds["file"])
    tsv_path = PIPELINE_DIR / "data" / "processed" / f"{ds['table'].replace('.', '_')}.tsv"
    start = time.time()

    log.info("Loading %s -> %s", csv_path.name, ds["table"])
    run_file(SQL_DIR / "00_create_database.sql")
    run_file(SQL_DIR / ds["sql"])

    rows_read = write_tsv(csv_path, tsv_path, table_columns(ds["table"]), ds["same_names"])
    bulk_load(ds["table"], tsv_path)

    with get_connection() as conn:
        rows_in_db = conn.execute(f"SELECT COUNT_BIG(*) FROM {ds['table']}").fetchone()[0]
    if rows_in_db != rows_read:
        log.error("Row count mismatch: file %s vs database %s", rows_read, rows_in_db)
        sys.exit(1)

    tsv_path.unlink()                       # temporary file, no longer needed
    log.info("Done: %s rows in %s (%.0f s)", f"{rows_in_db:,}", ds["table"], time.time() - start)


if __name__ == "__main__":
    main()
