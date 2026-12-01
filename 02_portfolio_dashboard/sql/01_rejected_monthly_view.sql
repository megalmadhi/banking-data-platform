-- Project 2: a small monthly summary of the 27.6M rejected applications, for Power BI.
-- One row per month and state instead of one row per application.
-- Run in SSMS on BankDW after Project 1 is built. Safe to run again.

USE BankDW;
GO

CREATE OR ALTER VIEW dw.fact_rejected_monthly
AS
SELECT
    (f.application_date_key / 100) * 100 + 1      AS month_date_key,   -- 20151215 -> 20151201
    f.state_key,
    COUNT_BIG(*)                                   AS applications,
    SUM(f.amount_requested)                        AS amount_requested,
    SUM(CAST(f.risk_score AS BIGINT))              AS risk_score_sum,   -- sum + count, not an average
    COUNT_BIG(f.risk_score)                        AS risk_score_count,
    SUM(CAST(f.flag_high_dti AS INT))              AS high_dti_applications
FROM dw.fact_rejected_application AS f
GROUP BY (f.application_date_key / 100) * 100 + 1,
         f.state_key;
GO

-- check 1: the summary must add up to the detail table (both numbers equal)
SELECT (SELECT SUM(applications) FROM dw.fact_rejected_monthly)  AS view_applications,
       (SELECT COUNT_BIG(*) FROM dw.fact_rejected_application)    AS fact_applications;

-- check 2: every month key must exist in dim_date (expect 0)
SELECT COUNT(*) AS months_missing_in_dim_date
FROM (SELECT DISTINCT month_date_key FROM dw.fact_rejected_monthly) AS m
LEFT JOIN dw.dim_date AS d ON d.date_key = m.month_date_key
WHERE d.date_key IS NULL;

-- how many rows Power BI will import (a few thousand instead of 27.6M)
SELECT COUNT(*) AS view_rows FROM dw.fact_rejected_monthly;
