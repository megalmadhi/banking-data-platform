"""Run a T-SQL file against SQL Server and print the result of every query.

The file is split into batches on 'GO' lines, exactly like SSMS does.

Usage:  python 01_loan_pipeline/ingestion/run_sql.py 01_loan_pipeline/sql/02_profile_raw.sql
"""
import re
import sys
from pathlib import Path

import pandas as pd

from db import get_connection

GO_LINE = re.compile(r"^\s*GO\s*$", re.IGNORECASE | re.MULTILINE)


def split_batches(sql_text: str) -> list[str]:
    """Split a script on lines that contain only GO; drop empty pieces."""
    return [b.strip() for b in GO_LINE.split(sql_text) if b.strip()]


def run_file(path: Path, database: str = "master") -> None:
    """Run every batch; the scripts switch database themselves with USE."""
    batches = split_batches(path.read_text(encoding="utf-8"))
    pd.set_option("display.width", 200, "display.max_columns", 50, "display.max_rows", 100)
    with get_connection(database) as conn:
        cur = conn.cursor()
        for i, batch in enumerate(batches, 1):
            cur.execute(batch)
            while True:                      # a batch can return several result sets
                if cur.description:
                    cols = [c[0] for c in cur.description]
                    df = pd.DataFrame.from_records(cur.fetchall(), columns=cols)
                    print(f"\n--- batch {i}\n{df.to_string(index=False)}")
                if not cur.nextset():
                    break
        print(f"\n{path.name}: {len(batches)} batches OK")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python run_sql.py <file.sql>")
    run_file(Path(sys.argv[1]))
