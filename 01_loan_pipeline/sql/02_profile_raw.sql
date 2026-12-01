-- Profiling raw.loans before cleaning. Read-only.
-- Findings are fixed in 03 (F1-F11).

USE BankDW;
GO

-- Q1. How many rows did we load?
SELECT COUNT(*) AS total_rows
FROM raw.loans;
GO

-- Q2. Are there rows that are not real loans? (id should be a number)
SELECT TOP 10 id, loan_amnt, issue_d
FROM raw.loans
WHERE TRY_CAST(id AS BIGINT) IS NULL;
GO

-- Q3. Is the loan id unique? (duplicates would break the warehouse)
SELECT COUNT(*)                      AS rows_with_id,
       COUNT(DISTINCT id)            AS distinct_ids,
       COUNT(*) - COUNT(DISTINCT id) AS duplicates
FROM raw.loans
WHERE TRY_CAST(id AS BIGINT) IS NOT NULL;
GO

-- Q4. How many loans were issued per year? (issue_d looks like 'Dec-2015')
SELECT RIGHT(issue_d, 4) AS issue_year,
       COUNT(*)          AS loans
FROM raw.loans
WHERE issue_d IS NOT NULL
GROUP BY RIGHT(issue_d, 4)
ORDER BY issue_year;
GO

-- Q5. What loan statuses exist, and how often?
SELECT loan_status,
       COUNT(*) AS loans,
       CAST(100.0 * COUNT(*) / SUM(COUNT(*)) OVER () AS DECIMAL(5,2)) AS pct
FROM raw.loans
GROUP BY loan_status
ORDER BY loans DESC;
GO

-- Q6. How much is missing in the important columns? (% of NULL)
SELECT CAST(100.0 * SUM(CASE WHEN loan_amnt  IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS loan_amnt_null_pct,
       CAST(100.0 * SUM(CASE WHEN int_rate   IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS int_rate_null_pct,
       CAST(100.0 * SUM(CASE WHEN annual_inc IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS annual_inc_null_pct,
       CAST(100.0 * SUM(CASE WHEN emp_title  IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS emp_title_null_pct,
       CAST(100.0 * SUM(CASE WHEN emp_length IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS emp_length_null_pct,
       CAST(100.0 * SUM(CASE WHEN dti        IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS dti_null_pct,
       CAST(100.0 * SUM(CASE WHEN revol_util IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS revol_util_null_pct,
       CAST(100.0 * SUM(CASE WHEN mort_acc   IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS mort_acc_null_pct
FROM raw.loans;
GO

-- Q7. Text columns we must convert: what values do they contain?
SELECT 'term' AS column_name, term AS value, COUNT(*) AS loans
FROM raw.loans GROUP BY term
UNION ALL
SELECT 'emp_length', emp_length, COUNT(*) FROM raw.loans GROUP BY emp_length
UNION ALL
SELECT 'home_ownership', home_ownership, COUNT(*) FROM raw.loans GROUP BY home_ownership
UNION ALL
SELECT 'verification_status', verification_status, COUNT(*) FROM raw.loans GROUP BY verification_status
ORDER BY column_name, loans DESC;
GO

-- Q8. Numbers: smallest, largest and typical values (only real loans)
WITH nums AS (
    SELECT TRY_CAST(loan_amnt  AS DECIMAL(12,2)) AS loan_amnt,
           TRY_CAST(int_rate   AS DECIMAL(6,2))  AS int_rate,
           TRY_CAST(annual_inc AS DECIMAL(14,2)) AS annual_inc,
           TRY_CAST(dti        AS DECIMAL(8,2))  AS dti
    FROM raw.loans
    WHERE TRY_CAST(id AS BIGINT) IS NOT NULL
)
SELECT DISTINCT
       MIN(loan_amnt)  OVER () AS min_loan,
       MAX(loan_amnt)  OVER () AS max_loan,
       CAST(AVG(loan_amnt) OVER () AS DECIMAL(12,0)) AS avg_loan,
       MIN(int_rate)   OVER () AS min_rate,
       MAX(int_rate)   OVER () AS max_rate,
       MIN(annual_inc) OVER () AS min_income,
       MAX(annual_inc) OVER () AS max_income,
       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY annual_inc) OVER () AS median_income,
       MIN(dti)        OVER () AS min_dti,
       MAX(dti)        OVER () AS max_dti
FROM nums;
GO

-- Q9. Suspicious values: zero income, negative DTI, revol_util over 100%
SELECT SUM(CASE WHEN TRY_CAST(annual_inc AS DECIMAL(14,2)) = 0  THEN 1 ELSE 0 END) AS zero_income,
       SUM(CASE WHEN TRY_CAST(dti        AS DECIMAL(8,2))  < 0  THEN 1 ELSE 0 END) AS negative_dti,
       SUM(CASE WHEN TRY_CAST(dti        AS DECIMAL(8,2)) > 100 THEN 1 ELSE 0 END) AS dti_over_100,
       SUM(CASE WHEN TRY_CAST(revol_util AS DECIMAL(8,2)) > 100 THEN 1 ELSE 0 END) AS revol_util_over_100
FROM raw.loans
WHERE TRY_CAST(id AS BIGINT) IS NOT NULL;
GO
