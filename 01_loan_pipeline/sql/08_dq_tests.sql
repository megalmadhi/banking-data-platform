-- Data quality tests on the star schema. Run after 07.
-- Each test counts the rows that break a rule. ERROR tests must be 0; WARN tests are known, documented issues.
-- Every run is also saved in dw.dq_test_log.

USE BankDW;
GO

IF OBJECT_ID('dw.dq_test_log') IS NULL
    CREATE TABLE dw.dq_test_log (
        run_at       DATETIME2(0)  NOT NULL,
        test_id      VARCHAR(5)    NOT NULL,
        test_name    VARCHAR(120)  NOT NULL,
        severity     VARCHAR(5)    NOT NULL,      -- ERROR / WARN
        failed_rows  BIGINT        NOT NULL,
        status       VARCHAR(4)    NOT NULL       -- PASS / FAIL / WARN
    );
GO

DROP TABLE IF EXISTS #r;
CREATE TABLE #r (test_id VARCHAR(5), test_name VARCHAR(120), severity VARCHAR(5), failed_rows BIGINT);

-- completeness: nothing lost between staging and the warehouse
INSERT INTO #r SELECT 'T01', 'fact_loan rows = stg.loans rows', 'ERROR',
    ABS((SELECT COUNT_BIG(*) FROM dw.fact_loan) - (SELECT COUNT_BIG(*) FROM stg.loans));

INSERT INTO #r SELECT 'T02', 'fact_rejected_application rows = stg rows', 'ERROR',
    ABS((SELECT COUNT_BIG(*) FROM dw.fact_rejected_application) - (SELECT COUNT_BIG(*) FROM stg.rejected_applications));

INSERT INTO #r SELECT 'T03', 'total loan amount: fact = staging', 'ERROR',
    CASE WHEN (SELECT SUM(loan_amount) FROM dw.fact_loan) = (SELECT SUM(loan_amount) FROM stg.loans) THEN 0 ELSE 1 END;

-- uniqueness and keys
INSERT INTO #r SELECT 'T04', 'duplicate loan_id in fact_loan', 'ERROR',
    COUNT_BIG(*) - COUNT_BIG(DISTINCT loan_id) FROM dw.fact_loan;

INSERT INTO #r SELECT 'T05', 'foreign keys disabled or not trusted', 'ERROR',
    COUNT_BIG(*) FROM sys.foreign_keys
    WHERE SCHEMA_NAME(schema_id) = 'dw' AND (is_disabled = 1 OR is_not_trusted = 1);

INSERT INTO #r SELECT 'T06', 'Unknown state row (key 0) missing', 'ERROR',
    CASE WHEN EXISTS (SELECT 1 FROM dw.dim_state WHERE state_key = 0) THEN 0 ELSE 1 END;

-- validity: values in a possible range
INSERT INTO #r SELECT 'T07', 'loan amount or installment <= 0', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan WHERE loan_amount <= 0 OR installment <= 0;

INSERT INTO #r SELECT 'T08', 'interest rate outside 0-40%', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan WHERE interest_rate <= 0 OR interest_rate > 40;

INSERT INTO #r SELECT 'T09', 'FICO outside 300-850 or low > high', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan WHERE fico_low < 300 OR fico_high > 850 OR fico_low > fico_high;

INSERT INTO #r SELECT 'T10', 'negative payments or recoveries', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan
    WHERE total_paid < 0 OR principal_paid < 0 OR interest_paid < 0 OR recoveries < 0;

INSERT INTO #r SELECT 'T11', 'negative income or DTI', 'ERROR',
    (SELECT COUNT_BIG(*) FROM dw.fact_loan WHERE annual_income < 0 OR dti < 0)
  + (SELECT COUNT_BIG(*) FROM dw.fact_rejected_application WHERE dti < 0);

INSERT INTO #r SELECT 'T12', 'rejected risk score outside 300-990', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_rejected_application WHERE risk_score < 300 OR risk_score > 990;

INSERT INTO #r SELECT 'T13', 'issue or application date in the future', 'ERROR',
    (SELECT COUNT_BIG(*) FROM dw.fact_loan WHERE issue_date_key > CONVERT(INT, FORMAT(GETDATE(), 'yyyyMMdd')))
  + (SELECT COUNT_BIG(*) FROM dw.fact_rejected_application WHERE application_date_key > CONVERT(INT, FORMAT(GETDATE(), 'yyyyMMdd')));

-- consistency: related values agree
INSERT INTO #r SELECT 'T14', 'funded amount > requested loan amount', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan WHERE funded_amount > loan_amount;

INSERT INTO #r SELECT 'T15', 'principal paid > funded amount (+1.00 for rounding)', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan WHERE principal_paid > funded_amount + 1;

INSERT INTO #r SELECT 'T16', 'outstanding principal > funded amount', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan WHERE outstanding_principal > funded_amount;

INSERT INTO #r SELECT 'T17', 'Fully Paid loan with principal still outstanding', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan AS f
    JOIN dw.dim_loan_status AS s ON s.status_key = f.status_key
    WHERE s.loan_status = 'Fully Paid' AND f.outstanding_principal > 0;

INSERT INTO #r SELECT 'T18', 'is_default in fact differs from dim_loan_status', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan AS f
    JOIN dw.dim_loan_status AS s ON s.status_key = f.status_key
    WHERE NOT (f.is_default IS NOT DISTINCT FROM s.is_default);

INSERT INTO #r SELECT 'T19', 'recoveries on a loan that did not default', 'ERROR',
    COUNT_BIG(*) FROM dw.fact_loan WHERE recoveries > 0 AND (is_default = 0 OR is_default IS NULL);

-- known issues in the source, kept and counted
INSERT INTO #r SELECT 'T20', 'rejected applications asking for 0', 'WARN',
    COUNT_BIG(*) FROM dw.fact_rejected_application WHERE amount_requested = 0;

INSERT INTO #r SELECT 'T21', 'rejected applications with no state (Unknown)', 'WARN',
    COUNT_BIG(*) FROM dw.fact_rejected_application WHERE state_key = 0;
GO

DECLARE @now DATETIME2(0) = SYSDATETIME();

INSERT INTO dw.dq_test_log
SELECT @now, test_id, test_name, severity, failed_rows,
       CASE WHEN failed_rows = 0 THEN 'PASS' WHEN severity = 'WARN' THEN 'WARN' ELSE 'FAIL' END
FROM #r;

-- R1. this run, one line per test
SELECT test_id, test_name, severity, failed_rows, status
FROM dw.dq_test_log
WHERE run_at = @now
ORDER BY test_id;

-- R2. summary of this run (FAIL must be 0)
SELECT status, COUNT(*) AS tests
FROM dw.dq_test_log
WHERE run_at = @now
GROUP BY status;
