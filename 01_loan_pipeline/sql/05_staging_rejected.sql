-- raw.rejected_applications -> stg.rejected_applications (typed and cleaned). Fixes:
--   R1  no ID column in the file -> we create one (IDENTITY = auto number)
--   R2  '2007-05-26' text -> real DATE
--   R3  dti '10%' text -> number 10.00
--   R4  dti -1 / 9999 / 99999 / millions = placeholders -> NULL
--   R5  dti above 100% -> kept, flagged
--   R6  risk score 0 or empty -> NULL (not a real score)
--   R7  '10+ years' -> 10, '< 1 year' -> 0 (same rule as the accepted loans)
--   R8  '481xx' -> '481' (only 3 digits are known, like in stg.loans)
--   R9  policy_code empty for 918 rows -> kept as NULL (found by the NOT NULL rule)

USE BankDW;
GO

IF SCHEMA_ID('stg') IS NULL
    EXEC('CREATE SCHEMA stg');
GO

DROP TABLE IF EXISTS stg.rejected_applications;
GO

CREATE TABLE stg.rejected_applications (
    application_id      BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,  -- R1
    application_date    DATE          NOT NULL,                     -- R2
    amount_requested    DECIMAL(12,2) NOT NULL,
    loan_title          NVARCHAR(500) NULL,                         -- free text typed by the applicant
    risk_score          SMALLINT      NULL,                         -- R6 (FICO before Nov 2013, Vantage after)
    dti                 DECIMAL(10,2) NULL,                         -- R3, R4 in %
    zip3                CHAR(3)       NULL,                         -- R8
    state               CHAR(2)       NULL,
    emp_length_years    TINYINT       NULL,                         -- R7
    policy_code         TINYINT       NULL,                         -- R9: 0 = standard product, 2 = new product type, NULL = empty in file (918 rows, March 2017)

    flag_high_dti       BIT           NOT NULL,                     -- R5
    loaded_at           DATETIME2(0)  NOT NULL
);
GO

WITH base AS (
    SELECT
        TRY_CAST(application_date AS DATE)                           AS app_date,
        TRY_CAST(REPLACE(dti, '%', '') AS DECIMAL(14,2))             AS dti_num,     -- '10%' -> 10.00
        CAST(TRY_CAST(risk_score AS DECIMAL(6,1)) AS SMALLINT)       AS score_num,   -- '693.0' -> 693
        *
    FROM raw.rejected_applications
)
INSERT INTO stg.rejected_applications WITH (TABLOCK)
    (application_date, amount_requested, loan_title, risk_score, dti, zip3, state,
     emp_length_years, policy_code, flag_high_dti, loaded_at)
SELECT
    app_date,
    TRY_CAST(amount_requested AS DECIMAL(12,2)),
    LEFT(NULLIF(LTRIM(RTRIM(loan_title)), ''), 500),                      -- a few titles are 3,000+ characters
    NULLIF(score_num, 0),                                                 -- R6
    CASE WHEN dti_num < 0 OR dti_num >= 9999 THEN NULL ELSE dti_num END,  -- R4
    NULLIF(LEFT(zip_code, 3), ''),
    NULLIF(state, ''),
    CASE                                                                  -- R7
        WHEN emp_length = '< 1 year'  THEN 0
        WHEN emp_length = '10+ years' THEN 10
        ELSE TRY_CAST(LEFT(emp_length, 1) AS TINYINT)
    END,
    CAST(TRY_CAST(policy_code AS DECIMAL(3,1)) AS TINYINT),               -- '0.0' -> 0
    CASE WHEN dti_num > 100 AND dti_num < 9999 THEN 1 ELSE 0 END,         -- R5
    loaded_at
FROM base
WHERE app_date IS NOT NULL;
GO

-- Checks

-- C1. raw vs clean rows
SELECT (SELECT COUNT_BIG(*) FROM raw.rejected_applications) AS raw_rows,
       (SELECT COUNT_BIG(*) FROM stg.rejected_applications) AS clean_rows;
GO

-- C2. rows changed by each fix
SELECT SUM(CASE WHEN risk_score IS NULL THEN 1 ELSE 0 END)       AS no_risk_score,
       SUM(CASE WHEN dti IS NULL THEN 1 ELSE 0 END)              AS dti_null,
       SUM(CAST(flag_high_dti AS INT))                           AS dti_over_100,
       SUM(CASE WHEN emp_length_years IS NULL THEN 1 ELSE 0 END) AS unknown_emp_length,
       SUM(CASE WHEN state IS NULL THEN 1 ELSE 0 END)            AS no_state,
       MIN(application_date)                                     AS first_date,
       MAX(application_date)                                     AS last_date
FROM stg.rejected_applications;
GO

-- C3. approval rate per year = accepted / (accepted + rejected)
SELECT y.yr                                                         AS year,
       y.accepted,
       y.rejected,
       CAST(100.0 * y.accepted / (y.accepted + y.rejected) AS DECIMAL(5,2)) AS approval_rate_pct
FROM (
    SELECT yr, SUM(acc) AS accepted, SUM(rej) AS rejected
    FROM (
        SELECT YEAR(issue_date) AS yr, 1 AS acc, 0 AS rej FROM stg.loans
        UNION ALL
        SELECT YEAR(application_date), 0, 1 FROM stg.rejected_applications
    ) t
    GROUP BY yr
) y
ORDER BY y.yr;
GO

-- C4. accepted vs rejected applicants
SELECT 'accepted' AS decision,
       COUNT_BIG(*)                                          AS applications,
       AVG(loan_amount)                                      AS avg_amount,
       AVG(CAST(fico_low AS FLOAT))                          AS avg_score,
       AVG(dti)                                              AS avg_dti
FROM stg.loans
UNION ALL
SELECT 'rejected',
       COUNT_BIG(*),
       AVG(amount_requested),
       AVG(CAST(risk_score AS FLOAT)),
       AVG(dti)
FROM stg.rejected_applications;
GO
