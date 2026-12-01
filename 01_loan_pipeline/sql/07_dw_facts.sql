-- Star schema facts: stg -> dw.fact_loan, dw.fact_rejected_application
-- Run after 06. Each text value is swapped for its dimension key.

USE BankDW;
GO

DROP TABLE IF EXISTS dw.fact_loan;
DROP TABLE IF EXISTS dw.fact_rejected_application;
GO

-- F1. fact_loan: one row per loan
CREATE TABLE dw.fact_loan (
    loan_id                 BIGINT        NOT NULL PRIMARY KEY,   -- back to stg/raw

    issue_date_key          INT           NOT NULL REFERENCES dw.dim_date (date_key),
    state_key               SMALLINT      NOT NULL REFERENCES dw.dim_state (state_key),
    product_key             SMALLINT      NOT NULL REFERENCES dw.dim_loan_product (product_key),
    purpose_key             SMALLINT      NOT NULL REFERENCES dw.dim_purpose (purpose_key),
    status_key              SMALLINT      NOT NULL REFERENCES dw.dim_loan_status (status_key),
    profile_key             SMALLINT      NOT NULL REFERENCES dw.dim_borrower_profile (profile_key),

    loan_amount             DECIMAL(12,2) NOT NULL,
    funded_amount           DECIMAL(12,2) NOT NULL,
    interest_rate           DECIMAL(5,2)  NOT NULL,
    installment             DECIMAL(10,2) NOT NULL,
    annual_income           DECIMAL(14,2) NULL,
    dti                     DECIMAL(6,2)  NULL,
    fico_low                SMALLINT      NOT NULL,
    fico_high               SMALLINT      NOT NULL,
    revolving_util_pct      DECIMAL(6,2)  NULL,
    credit_history_months   INT           NULL,

    outstanding_principal   DECIMAL(12,2) NOT NULL,
    total_paid              DECIMAL(12,2) NOT NULL,
    principal_paid          DECIMAL(12,2) NOT NULL,
    interest_paid           DECIMAL(12,2) NOT NULL,
    recoveries              DECIMAL(12,2) NOT NULL,

    is_default              TINYINT       NULL,      -- 1/0, NULL = running; AVG = default rate
    flag_zero_income        BIT           NOT NULL,
    flag_high_dti           BIT           NOT NULL,
    flag_revol_util_over_100 BIT          NOT NULL,

    -- rules the database enforces on every insert
    CONSTRAINT ck_fact_loan_amounts CHECK (loan_amount > 0 AND funded_amount <= loan_amount),
    CONSTRAINT ck_fact_loan_rate    CHECK (interest_rate > 0 AND interest_rate <= 40),
    CONSTRAINT ck_fact_loan_fico    CHECK (fico_low BETWEEN 300 AND 850 AND fico_low <= fico_high),
    CONSTRAINT ck_fact_loan_default CHECK (is_default IN (0, 1))
);
GO

INSERT INTO dw.fact_loan WITH (TABLOCK)
SELECT
    l.loan_id,

    YEAR(l.issue_date) * 10000 + MONTH(l.issue_date) * 100 + DAY(l.issue_date),
    ISNULL(s.state_key, 0),
    p.product_key,
    pu.purpose_key,
    st.status_key,
    b.profile_key,

    l.loan_amount,
    l.funded_amount,
    l.interest_rate,
    l.installment,
    l.annual_income,
    l.dti,
    l.fico_low,
    l.fico_high,
    l.revolving_util_pct,
    l.credit_history_months,

    l.outstanding_principal,
    l.total_paid,
    l.principal_paid,
    l.interest_paid,
    l.recoveries,

    l.is_default,
    l.flag_zero_income,
    l.flag_high_dti,
    l.flag_revol_util_over_100
FROM stg.loans AS l
LEFT JOIN dw.dim_state AS s
       ON s.state_code = l.state
JOIN dw.dim_loan_product AS p
       ON p.term_months = l.term_months AND p.sub_grade = l.sub_grade
JOIN dw.dim_purpose AS pu
       ON pu.purpose_code = l.purpose
JOIN dw.dim_loan_status AS st
       ON st.loan_status = l.loan_status AND st.meets_credit_policy = l.meets_credit_policy
JOIN dw.dim_borrower_profile AS b
       ON  b.home_ownership      = l.home_ownership
       AND b.emp_length_years    IS NOT DISTINCT FROM l.emp_length_years   -- NULL matches NULL
       AND b.income_verification = l.income_verification
       AND b.application_type    = l.application_type;
GO

-- F2. fact_rejected_application: one row per rejected application
CREATE TABLE dw.fact_rejected_application (
    application_id          BIGINT        NOT NULL PRIMARY KEY,

    application_date_key    INT           NOT NULL REFERENCES dw.dim_date (date_key),
    state_key               SMALLINT      NOT NULL REFERENCES dw.dim_state (state_key),

    amount_requested        DECIMAL(12,2) NOT NULL,
    risk_score              SMALLINT      NULL,
    dti                     DECIMAL(10,2) NULL,
    emp_length_years        TINYINT       NULL,
    flag_high_dti           BIT           NOT NULL,

    CONSTRAINT ck_fact_rejected_amount CHECK (amount_requested >= 0),
    CONSTRAINT ck_fact_rejected_score  CHECK (risk_score BETWEEN 300 AND 990)
);
GO

INSERT INTO dw.fact_rejected_application WITH (TABLOCK)
SELECT
    r.application_id,
    YEAR(r.application_date) * 10000 + MONTH(r.application_date) * 100 + DAY(r.application_date),
    ISNULL(s.state_key, 0),                                         -- no state -> 0 Unknown
    r.amount_requested,
    r.risk_score,
    r.dti,
    r.emp_length_years,
    r.flag_high_dti
FROM stg.rejected_applications AS r
LEFT JOIN dw.dim_state AS s
       ON s.state_code = r.state;
GO

-- K1. rows: staging vs fact (must be equal)
SELECT 'loans' AS fact,
       (SELECT COUNT_BIG(*) FROM stg.loans)    AS stg_rows,
       (SELECT COUNT_BIG(*) FROM dw.fact_loan) AS fact_rows
UNION ALL
SELECT 'rejected',
       (SELECT COUNT_BIG(*) FROM stg.rejected_applications),
       (SELECT COUNT_BIG(*) FROM dw.fact_rejected_application);

-- K2. rows on the Unknown state (expected: loans 0, rejected 22)
SELECT 'loans' AS fact, COUNT_BIG(*) AS unknown_state FROM dw.fact_loan WHERE state_key = 0
UNION ALL
SELECT 'rejected', COUNT_BIG(*) FROM dw.fact_rejected_application WHERE state_key = 0;

-- K3. total loan amount: staging vs fact (must be equal)
SELECT (SELECT SUM(loan_amount) FROM stg.loans)    AS stg_total,
       (SELECT SUM(loan_amount) FROM dw.fact_loan) AS fact_total;

-- Q1. default rate by grade (finished loans only)
SELECT p.grade,
       COUNT(*)                                               AS loans,
       CAST(100.0 * AVG(CAST(f.is_default AS FLOAT)) AS DECIMAL(5,2)) AS default_rate_pct
FROM dw.fact_loan AS f
JOIN dw.dim_loan_product AS p ON p.product_key = f.product_key
GROUP BY p.grade
ORDER BY p.grade;

-- Q2. approval rate by region: both facts share dim_state
SELECT s.region,
       SUM(x.accepted)                                                     AS accepted,
       SUM(x.rejected)                                                     AS rejected,
       CAST(100.0 * SUM(x.accepted) / SUM(x.accepted + x.rejected) AS DECIMAL(5,2)) AS approval_rate_pct
FROM (
    SELECT state_key, COUNT_BIG(*) AS accepted, 0 AS rejected FROM dw.fact_loan GROUP BY state_key
    UNION ALL
    SELECT state_key, 0, COUNT_BIG(*) FROM dw.fact_rejected_application GROUP BY state_key
) AS x
JOIN dw.dim_state AS s ON s.state_key = x.state_key
GROUP BY s.region
ORDER BY approval_rate_pct DESC;
