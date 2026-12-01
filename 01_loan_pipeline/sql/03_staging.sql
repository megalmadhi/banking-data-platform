-- raw.loans -> stg.loans (typed and cleaned). Fixes from profiling (02):
--   F1  remove 33 summary rows that are not loans
--   F2  loan id -> BIGINT primary key
--   F3  'Dec-2015' text -> real DATE
--   F4  9 loan statuses -> 6 simple statuses + is_default flag
--   F5  'Current' loans: outcome unknown -> is_default = NULL
--   F6  ' 36 months' -> 36
--   F7  '10+ years' -> 10, '< 1 year' -> 0
--   F8  home_ownership ANY / NONE / OTHER -> OTHER
--   F9  income = 0 -> kept, flagged
--   F10 dti = 999 or negative -> NULL (DTI above 50 is real: joint applications)
--   F11 revol_util > 100% -> kept, flagged

USE BankDW;
GO

IF SCHEMA_ID('stg') IS NULL
    EXEC('CREATE SCHEMA stg');
GO

DROP TABLE IF EXISTS stg.loans;
GO

CREATE TABLE stg.loans (
    loan_id                  BIGINT        NOT NULL PRIMARY KEY,   -- F2

    -- loan
    issue_date               DATE          NOT NULL,               -- F3
    loan_amount              DECIMAL(12,2) NOT NULL,
    funded_amount            DECIMAL(12,2) NOT NULL,
    term_months              TINYINT       NOT NULL,               -- F6
    interest_rate            DECIMAL(5,2)  NOT NULL,               -- in %, e.g. 13.99
    installment              DECIMAL(10,2) NOT NULL,               -- monthly payment
    grade                    CHAR(1)       NOT NULL,
    sub_grade                CHAR(2)       NOT NULL,
    purpose                  VARCHAR(30)   NOT NULL,
    loan_title               NVARCHAR(500) NULL,
    application_type         VARCHAR(20)   NOT NULL,               -- Individual / Joint App
    list_status              VARCHAR(20)   NOT NULL,               -- whole / fractional
    disbursement_method      VARCHAR(20)   NOT NULL,

    -- status
    loan_status_raw          VARCHAR(100)  NOT NULL,               -- original text, kept for traceability
    loan_status              VARCHAR(20)   NOT NULL,               -- F4
    meets_credit_policy      BIT           NOT NULL,
    is_finished              BIT           NOT NULL,               -- 1 = paid off or written off
    is_default               BIT           NULL,                   -- F5: 1 default, 0 paid, NULL still running

    -- borrower
    emp_title                NVARCHAR(100) NULL,
    emp_length_years         TINYINT       NULL,                   -- F7
    home_ownership           VARCHAR(10)   NOT NULL,               -- F8
    annual_income            DECIMAL(14,2) NULL,                   -- 4 loans from 2007 have no income
    income_verification      VARCHAR(20)   NOT NULL,
    zip3                     CHAR(3)       NULL,                   -- '190xx' -> '190'
    state                    CHAR(2)       NOT NULL,

    -- credit history at application
    dti                      DECIMAL(6,2)  NULL,                   -- F10
    earliest_credit_line     DATE          NULL,
    credit_history_months    INT           NULL,
    fico_low                 SMALLINT      NOT NULL,
    fico_high                SMALLINT      NOT NULL,
    delinq_2yrs              SMALLINT      NULL,
    inq_last_6mths           SMALLINT      NULL,
    open_accounts            SMALLINT      NULL,
    public_records           SMALLINT      NULL,
    revolving_balance        DECIMAL(14,2) NULL,
    revolving_util_pct       DECIMAL(6,2)  NULL,
    total_accounts           SMALLINT      NULL,
    mortgage_accounts        SMALLINT      NULL,
    bankruptcies             SMALLINT      NULL,

    -- repayment so far
    outstanding_principal    DECIMAL(12,2) NOT NULL,
    total_paid               DECIMAL(12,2) NOT NULL,
    principal_paid           DECIMAL(12,2) NOT NULL,
    interest_paid            DECIMAL(12,2) NOT NULL,
    late_fees_paid           DECIMAL(12,2) NOT NULL,
    recoveries               DECIMAL(12,2) NOT NULL,
    collection_recovery_fee  DECIMAL(12,2) NOT NULL,
    last_payment_date        DATE          NULL,
    last_payment_amount      DECIMAL(12,2) NULL,
    had_hardship_plan        BIT           NOT NULL,
    had_debt_settlement      BIT           NOT NULL,

    -- data-quality flags (F9, F10, F11): we keep the row but mark it
    flag_zero_income         BIT           NOT NULL,
    flag_high_dti            BIT           NOT NULL,
    flag_revol_util_over_100 BIT           NOT NULL,

    loaded_at                DATETIME2(0)  NOT NULL
);
GO

-- TRY_CAST gives NULL instead of an error for values that don't convert
WITH base AS (
    SELECT
        TRY_CAST(id AS BIGINT)                                             AS loan_id,
        TRY_CONVERT(DATE, '01 ' + REPLACE(issue_d, '-', ' '), 106)         AS issue_date,       -- 'Dec-2015' -> 2015-12-01
        TRY_CONVERT(DATE, '01 ' + REPLACE(earliest_cr_line, '-', ' '), 106) AS earliest_credit_line,
        TRY_CONVERT(DATE, '01 ' + REPLACE(last_pymnt_d, '-', ' '), 106)    AS last_payment_date,
        TRY_CAST(dti AS DECIMAL(8,2))                                      AS dti_num,
        TRY_CAST(revol_util AS DECIMAL(8,2))                               AS revol_util_num,
        TRY_CAST(annual_inc AS DECIMAL(14,2))                              AS income_num,
        *
    FROM raw.loans
)
INSERT INTO stg.loans WITH (TABLOCK)
SELECT
    loan_id,

    issue_date,
    TRY_CAST(loan_amnt   AS DECIMAL(12,2)),
    TRY_CAST(funded_amnt AS DECIMAL(12,2)),
    CAST(LEFT(LTRIM(term), 2) AS TINYINT),                                -- ' 36 months' -> 36
    TRY_CAST(int_rate    AS DECIMAL(5,2)),
    TRY_CAST(installment AS DECIMAL(10,2)),
    grade,
    sub_grade,
    purpose,
    NULLIF(LTRIM(RTRIM(title)), ''),
    application_type,
    CASE initial_list_status WHEN 'w' THEN 'whole' WHEN 'f' THEN 'fractional' END,
    disbursement_method,

    loan_status,
    CASE                                                                  -- F4
        WHEN loan_status LIKE '%Fully Paid'  THEN 'Fully Paid'
        WHEN loan_status LIKE '%Charged Off' THEN 'Charged Off'
        WHEN loan_status = 'Default'         THEN 'Default'
        WHEN loan_status LIKE 'Late%'        THEN 'Late'
        WHEN loan_status = 'In Grace Period' THEN 'In Grace Period'
        WHEN loan_status = 'Current'         THEN 'Current'
    END,
    CASE WHEN loan_status LIKE 'Does not meet%' THEN 0 ELSE 1 END,
    CASE WHEN loan_status LIKE '%Fully Paid' OR loan_status LIKE '%Charged Off'
              OR loan_status = 'Default' THEN 1 ELSE 0 END,
    CASE                                                                  -- F5
        WHEN loan_status LIKE '%Charged Off' OR loan_status = 'Default' THEN 1
        WHEN loan_status LIKE '%Fully Paid'                             THEN 0
        ELSE NULL                                                       -- still running
    END,

    NULLIF(LTRIM(RTRIM(emp_title)), ''),
    CASE                                                                  -- F7
        WHEN emp_length = '< 1 year'  THEN 0
        WHEN emp_length = '10+ years' THEN 10
        ELSE TRY_CAST(LEFT(emp_length, 1) AS TINYINT)                     -- '3 years' -> 3, NULL stays NULL
    END,
    CASE WHEN home_ownership IN ('MORTGAGE', 'RENT', 'OWN')               -- F8
         THEN home_ownership ELSE 'OTHER' END,
    income_num,
    verification_status,
    LEFT(zip_code, 3),
    addr_state,

    CASE WHEN dti_num < 0 OR dti_num >= 999 THEN NULL ELSE dti_num END,   -- F10
    earliest_credit_line,
    DATEDIFF(MONTH, earliest_credit_line, issue_date),
    CAST(TRY_CAST(fico_range_low  AS DECIMAL(6,1)) AS SMALLINT),          -- '675.0' -> 675
    CAST(TRY_CAST(fico_range_high AS DECIMAL(6,1)) AS SMALLINT),
    CAST(TRY_CAST(delinq_2yrs          AS DECIMAL(8,1)) AS SMALLINT),
    CAST(TRY_CAST(inq_last_6mths       AS DECIMAL(8,1)) AS SMALLINT),
    CAST(TRY_CAST(open_acc             AS DECIMAL(8,1)) AS SMALLINT),
    CAST(TRY_CAST(pub_rec              AS DECIMAL(8,1)) AS SMALLINT),
    TRY_CAST(revol_bal AS DECIMAL(14,2)),
    revol_util_num,
    CAST(TRY_CAST(total_acc            AS DECIMAL(8,1)) AS SMALLINT),
    CAST(TRY_CAST(mort_acc             AS DECIMAL(8,1)) AS SMALLINT),
    CAST(TRY_CAST(pub_rec_bankruptcies AS DECIMAL(8,1)) AS SMALLINT),

    TRY_CAST(out_prncp               AS DECIMAL(12,2)),
    TRY_CAST(total_pymnt             AS DECIMAL(12,2)),
    TRY_CAST(total_rec_prncp         AS DECIMAL(12,2)),
    TRY_CAST(total_rec_int           AS DECIMAL(12,2)),
    CAST(ROUND(TRY_CAST(total_rec_late_fee AS FLOAT), 2) AS DECIMAL(12,2)), -- 108 values like '2e-10' -> 0.00
    TRY_CAST(recoveries              AS DECIMAL(12,2)),
    TRY_CAST(collection_recovery_fee AS DECIMAL(12,2)),
    last_payment_date,
    TRY_CAST(last_pymnt_amnt AS DECIMAL(12,2)),
    CASE WHEN hardship_flag        = 'Y' THEN 1 ELSE 0 END,
    CASE WHEN debt_settlement_flag = 'Y' THEN 1 ELSE 0 END,

    CASE WHEN income_num = 0       THEN 1 ELSE 0 END,                     -- F9
    CASE WHEN dti_num > 50         THEN 1 ELSE 0 END,                     -- F10
    CASE WHEN revol_util_num > 100 THEN 1 ELSE 0 END,                     -- F11

    loaded_at
FROM base
WHERE loan_id IS NOT NULL;                                                -- F1
GO

-- Checks

-- C1. raw vs clean rows (difference = the 33 summary rows)
SELECT (SELECT COUNT(*) FROM raw.loans) AS raw_rows,
       (SELECT COUNT(*) FROM stg.loans) AS clean_rows,
       (SELECT COUNT(*) FROM raw.loans) - (SELECT COUNT(*) FROM stg.loans) AS removed_rows;
GO

-- C2. statuses and default flag
SELECT loan_status, is_finished, is_default, COUNT(*) AS loans
FROM stg.loans
GROUP BY loan_status, is_finished, is_default
ORDER BY loans DESC;
GO

-- C3. default rate per year; AVG skips NULL, so running loans are left out
SELECT YEAR(issue_date)                                       AS issue_year,
       COUNT(*)                                               AS loans,
       SUM(CAST(is_finished AS INT))                          AS finished_loans,
       CAST(100.0 * AVG(CAST(is_default AS FLOAT)) AS DECIMAL(5,2)) AS default_rate_pct
FROM stg.loans
GROUP BY YEAR(issue_date)
ORDER BY issue_year;
GO

-- C4. rows changed by each fix
SELECT SUM(CASE WHEN emp_length_years IS NULL THEN 1 ELSE 0 END) AS unknown_emp_length,
       SUM(CASE WHEN home_ownership = 'OTHER' THEN 1 ELSE 0 END) AS home_other,
       SUM(CASE WHEN dti IS NULL THEN 1 ELSE 0 END)             AS dti_null,
       SUM(CAST(flag_zero_income AS INT))                       AS zero_income,
       SUM(CAST(flag_high_dti AS INT))                          AS high_dti_joint,
       SUM(CAST(flag_revol_util_over_100 AS INT))               AS revol_util_over_100,
       MIN(credit_history_months)                               AS min_history_months,
       MAX(credit_history_months)                               AS max_history_months
FROM stg.loans;
GO
