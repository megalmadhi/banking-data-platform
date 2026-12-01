-- Project 2: the numbers the Power BI measures must show, calculated in SQL.
-- Run in SSMS on BankDW (read-only). Compare each result with the same measure in Power BI.

USE BankDW;
GO

-- R1. whole book: size and default rate
SELECT COUNT_BIG(*)                                              AS loans,
       SUM(f.funded_amount)                                      AS total_lent,
       SUM(f.outstanding_principal)                              AS exposure,
       SUM(CASE WHEN s.is_finished = 1 THEN 1 ELSE 0 END)        AS finished_loans,
       SUM(CASE WHEN f.is_default = 1 THEN 1 ELSE 0 END)         AS defaults,
       CAST(100.0 * AVG(CAST(f.is_default AS FLOAT)) AS DECIMAL(6,2)) AS default_rate_pct,
       CAST(SUM(f.interest_rate * f.funded_amount) / SUM(f.funded_amount) AS DECIMAL(6,2)) AS avg_rate_weighted_pct
FROM dw.fact_loan AS f
JOIN dw.dim_loan_status AS s ON s.status_key = f.status_key;

-- R2. losses on defaulted loans
SELECT SUM(f.funded_amount - f.principal_paid)                   AS exposure_at_default,
       SUM(f.recoveries)                                         AS recoveries,
       SUM(f.funded_amount - f.principal_paid - f.recoveries)    AS net_loss,
       CAST(100.0 * SUM(f.funded_amount - f.principal_paid - f.recoveries)
                  / SUM(f.funded_amount - f.principal_paid) AS DECIMAL(6,2)) AS loss_rate_pct
FROM dw.fact_loan AS f
WHERE f.is_default = 1;

-- R3. per grade, mature years only (issued up to 2015): default rate, loss rate, interest vs loss
SELECT p.grade,
       COUNT_BIG(*)                                                         AS loans,
       CAST(100.0 * AVG(CAST(f.is_default AS FLOAT)) AS DECIMAL(6,2))       AS default_rate_pct,
       CAST(100.0 * SUM(CASE WHEN f.is_default = 1 THEN f.funded_amount - f.principal_paid - f.recoveries END)
                  / SUM(CASE WHEN f.is_default = 1 THEN f.funded_amount - f.principal_paid END) AS DECIMAL(6,2)) AS loss_rate_pct,
       CAST(SUM(f.interest_rate * f.funded_amount) / SUM(f.funded_amount) AS DECIMAL(6,2)) AS avg_rate_weighted_pct
FROM dw.fact_loan AS f
JOIN dw.dim_loan_product AS p ON p.product_key = f.product_key
JOIN dw.dim_date AS d         ON d.date_key    = f.issue_date_key
WHERE d.[year] <= 2015
GROUP BY p.grade
ORDER BY p.grade;

-- R4. expected loss on today's exposure: exposure x mature default rate x mature loss rate, per grade
WITH hist AS (
    SELECT p.grade,
           AVG(CAST(f.is_default AS FLOAT)) AS pd,
           SUM(CASE WHEN f.is_default = 1 THEN f.funded_amount - f.principal_paid - f.recoveries END)
             / SUM(CASE WHEN f.is_default = 1 THEN f.funded_amount - f.principal_paid END) AS lgd
    FROM dw.fact_loan AS f
    JOIN dw.dim_loan_product AS p ON p.product_key = f.product_key
    JOIN dw.dim_date AS d         ON d.date_key    = f.issue_date_key
    WHERE d.[year] <= 2015
    GROUP BY p.grade
),
expo AS (
    SELECT p.grade, SUM(f.outstanding_principal) AS exposure
    FROM dw.fact_loan AS f
    JOIN dw.dim_loan_product AS p ON p.product_key = f.product_key
    GROUP BY p.grade
)
SELECT e.grade,
       e.exposure,
       CAST(e.exposure * h.pd * h.lgd AS DECIMAL(18,2)) AS expected_loss
FROM expo AS e
JOIN hist AS h ON h.grade = e.grade
ORDER BY e.grade;

-- R5. approval rate per year (loans / (loans + rejected))
WITH l AS (
    SELECT d.[year], COUNT_BIG(*) AS loans
    FROM dw.fact_loan AS f
    JOIN dw.dim_date AS d ON d.date_key = f.issue_date_key
    GROUP BY d.[year]
),
r AS (
    SELECT d.[year], SUM(m.applications) AS rejected
    FROM dw.fact_rejected_monthly AS m
    JOIN dw.dim_date AS d ON d.date_key = m.month_date_key
    GROUP BY d.[year]
)
SELECT l.[year],
       l.loans,
       r.rejected,
       CAST(100.0 * l.loans / (l.loans + r.rejected) AS DECIMAL(6,2)) AS approval_rate_pct
FROM l
JOIN r ON r.[year] = l.[year]
ORDER BY l.[year];

-- if R5 is empty: run these 3 alone (select them, F5)
SELECT COUNT_BIG(*) AS view_rows FROM dw.fact_rejected_monthly;                       -- expect a few thousand
SELECT MIN(month_date_key) AS first_month, MAX(month_date_key) AS last_month FROM dw.fact_rejected_monthly;  -- expect keys like 20070501 (always ending in 01)
SELECT COUNT_BIG(*) AS months_found_in_dim_date
FROM (SELECT DISTINCT month_date_key FROM dw.fact_rejected_monthly) AS m
JOIN dw.dim_date AS d ON d.date_key = m.month_date_key;                                -- expect the number of months (up to 144 for 2007-2018)
