-- Data dictionary: stores a description on every dw table and column (MS_Description),
-- then lists the whole dictionary. Run after 07 (06/07 recreate the tables and lose the descriptions).

USE BankDW;
GO

DROP TABLE IF EXISTS #d;
CREATE TABLE #d (table_name SYSNAME, column_name SYSNAME, description NVARCHAR(500));

-- column_name '' = description of the table itself
INSERT INTO #d VALUES
    (N'fact_loan', N'', N'One row per loan (2,260,668 rows). Grain: loan.'),
    (N'fact_loan', N'loan_id', N'Lending Club loan ID (degenerate dimension). Links back to stg.loans and raw.loans.'),
    (N'fact_loan', N'issue_date_key', N'Month the loan was issued (always the 1st of the month), e.g. 20151201 → dim_date.'),
    (N'fact_loan', N'state_key', N'Borrower''s state → dim_state.'),
    (N'fact_loan', N'product_key', N'Term + sub-grade → dim_loan_product.'),
    (N'fact_loan', N'purpose_key', N'What the loan is for → dim_purpose.'),
    (N'fact_loan', N'status_key', N'Current status → dim_loan_status.'),
    (N'fact_loan', N'profile_key', N'Type of borrower → dim_borrower_profile.'),
    (N'fact_loan', N'loan_amount', N'Amount the borrower asked for (USD).'),
    (N'fact_loan', N'funded_amount', N'Amount actually lent (USD). Never above loan_amount.'),
    (N'fact_loan', N'interest_rate', N'Yearly interest rate in %, e.g. 13.99.'),
    (N'fact_loan', N'installment', N'Monthly payment (USD).'),
    (N'fact_loan', N'annual_income', N'Self-reported yearly income (USD). NULL for 4 loans from 2007.'),
    (N'fact_loan', N'dti', N'Debt-to-income ratio in %: monthly debt payments / monthly income. NULL = placeholder in the source (999 or negative).'),
    (N'fact_loan', N'fico_low', N'Lower end of the borrower''s FICO range at application (300-850).'),
    (N'fact_loan', N'fico_high', N'Upper end of the FICO range.'),
    (N'fact_loan', N'revolving_util_pct', N'Share of the credit card limit in use, in %. Can be above 100.'),
    (N'fact_loan', N'credit_history_months', N'Months between the first credit line and the issue date.'),
    (N'fact_loan', N'outstanding_principal', N'Principal still owed when the data was published (the file covers loans issued up to Dec 2018).'),
    (N'fact_loan', N'total_paid', N'Everything paid so far (principal + interest + fees).'),
    (N'fact_loan', N'principal_paid', N'Principal paid back so far.'),
    (N'fact_loan', N'interest_paid', N'Interest paid so far.'),
    (N'fact_loan', N'recoveries', N'Money recovered after a loan was charged off.'),
    (N'fact_loan', N'is_default', N'1 = Charged Off / Default, 0 = Fully Paid, NULL = still running. AVG(is_default) = default rate.'),
    (N'fact_loan', N'flag_zero_income', N'1 = income reported as 0 (kept, not deleted).'),
    (N'fact_loan', N'flag_high_dti', N'1 = DTI above 50 (real values, mostly joint applications).'),
    (N'fact_loan', N'flag_revol_util_over_100', N'1 = credit card use above 100% of the limit.'),
    (N'fact_rejected_application', N'', N'One row per rejected application (27,648,741 rows). Grain: application.'),
    (N'fact_rejected_application', N'application_id', N'Number created in staging (the source file has no ID).'),
    (N'fact_rejected_application', N'application_date_key', N'Day the application was made → dim_date.'),
    (N'fact_rejected_application', N'state_key', N'Applicant''s state → dim_state. 0 = Unknown (22 applications with an empty state).'),
    (N'fact_rejected_application', N'amount_requested', N'Amount asked for (USD). 0 in 1,288 rows (source issue, test T20).'),
    (N'fact_rejected_application', N'risk_score', N'FICO score before Nov 2013, Vantage score after (300-990). NULL = not given.'),
    (N'fact_rejected_application', N'dti', N'Debt-to-income ratio in %. NULL = placeholder in the source.'),
    (N'fact_rejected_application', N'emp_length_years', N'Years employed, 0-10 (10 = 10 or more). NULL = unknown.'),
    (N'fact_rejected_application', N'flag_high_dti', N'1 = DTI above 100%.'),
    (N'dim_date', N'', N'One row per calendar day, 2007-01-01 to 2018-12-31 (4,383 rows). Shared by both facts.'),
    (N'dim_date', N'date_key', N'The date as a number yyyymmdd, e.g. 20151201.'),
    (N'dim_date', N'full_date', N'The date.'),
    (N'dim_date', N'year', N'e.g. 2015.'),
    (N'dim_date', N'quarter', N'1-4.'),
    (N'dim_date', N'quarter_name', N'e.g. 2015-Q4.'),
    (N'dim_date', N'month', N'1-12.'),
    (N'dim_date', N'month_name', N'e.g. December.'),
    (N'dim_date', N'year_month', N'e.g. 2015-12. Sorts correctly as text.'),
    (N'dim_date', N'day_of_month', N'1-31.'),
    (N'dim_state', N'', N'One row per US state + DC, plus Unknown (52 rows). Shared by both facts.'),
    (N'dim_state', N'state_key', N'Surrogate key. 0 = Unknown.'),
    (N'dim_state', N'state_code', N'Two-letter code, e.g. NY. ''??'' for Unknown.'),
    (N'dim_state', N'state_name', N'e.g. New York.'),
    (N'dim_state', N'region', N'US Census region: Northeast, Midwest, South, West (Unknown for key 0).'),
    (N'dim_loan_product', N'', N'One row per term + sub-grade (70 rows).'),
    (N'dim_loan_product', N'product_key', N'Surrogate key.'),
    (N'dim_loan_product', N'term_months', N'36 or 60.'),
    (N'dim_loan_product', N'term_label', N'e.g. 36 months.'),
    (N'dim_loan_product', N'grade', N'Lending Club risk grade A (safest) to G (riskiest).'),
    (N'dim_loan_product', N'sub_grade', N'A1 to G5: five steps inside each grade.'),
    (N'dim_purpose', N'', N'One row per loan purpose (14 rows).'),
    (N'dim_purpose', N'purpose_key', N'Surrogate key.'),
    (N'dim_purpose', N'purpose_code', N'Value from the source, e.g. debt_consolidation.'),
    (N'dim_purpose', N'purpose_name', N'Readable name, e.g. Debt consolidation.'),
    (N'dim_loan_status', N'', N'One row per status combination (8 rows).'),
    (N'dim_loan_status', N'status_key', N'Surrogate key.'),
    (N'dim_loan_status', N'loan_status', N'Fully Paid, Charged Off, Default, Current, Late, In Grace Period.'),
    (N'dim_loan_status', N'is_finished', N'1 = the loan has ended (paid off or written off).'),
    (N'dim_loan_status', N'is_default', N'1 = defaulted, 0 = paid back, NULL = still running.'),
    (N'dim_loan_status', N'meets_credit_policy', N'0 = loan from before a policy change that would not be approved today.'),
    (N'dim_borrower_profile', N'', N'One row per combination of 4 borrower traits that occurs (256 rows). Junk dimension: the data has no borrower ID.'),
    (N'dim_borrower_profile', N'profile_key', N'Surrogate key.'),
    (N'dim_borrower_profile', N'home_ownership', N'RENT, MORTGAGE, OWN or OTHER.'),
    (N'dim_borrower_profile', N'emp_length_years', N'Years employed 0-10. NULL = unknown.'),
    (N'dim_borrower_profile', N'emp_length_label', N'Readable: < 1 year, 5 years, 10+ years, Unknown.'),
    (N'dim_borrower_profile', N'income_verification', N'Not Verified, Source Verified or Verified.'),
    (N'dim_borrower_profile', N'application_type', N'Individual or Joint App.'),
    (N'dq_test_log', N'', N'One row per data quality test per run of 08_dq_tests.sql (history).'),
    (N'dq_test_log', N'run_at', N'When the test run started.'),
    (N'dq_test_log', N'test_id', N'T01-T21.'),
    (N'dq_test_log', N'test_name', N'What the rule checks.'),
    (N'dq_test_log', N'severity', N'ERROR (must be 0) or WARN (known source issue, counted).'),
    (N'dq_test_log', N'failed_rows', N'Rows that break the rule.'),
    (N'dq_test_log', N'status', N'PASS, FAIL or WARN.');

DECLARE @t SYSNAME, @c SYSNAME, @x NVARCHAR(500), @exists BIT;
DECLARE d CURSOR LOCAL FAST_FORWARD FOR SELECT table_name, column_name, description FROM #d;
OPEN d;
FETCH NEXT FROM d INTO @t, @c, @x;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @exists = CASE WHEN EXISTS (
        SELECT 1 FROM sys.extended_properties
        WHERE name = 'MS_Description' AND major_id = OBJECT_ID('dw.' + @t)
          AND minor_id = CASE WHEN @c = '' THEN 0 ELSE COLUMNPROPERTY(OBJECT_ID('dw.' + @t), @c, 'ColumnId') END
    ) THEN 1 ELSE 0 END;

    IF @c = '' AND @exists = 1
        EXEC sp_updateextendedproperty 'MS_Description', @x, 'SCHEMA', 'dw', 'TABLE', @t;
    ELSE IF @c = ''
        EXEC sp_addextendedproperty    'MS_Description', @x, 'SCHEMA', 'dw', 'TABLE', @t;
    ELSE IF @exists = 1
        EXEC sp_updateextendedproperty 'MS_Description', @x, 'SCHEMA', 'dw', 'TABLE', @t, 'COLUMN', @c;
    ELSE
        EXEC sp_addextendedproperty    'MS_Description', @x, 'SCHEMA', 'dw', 'TABLE', @t, 'COLUMN', @c;

    FETCH NEXT FROM d INTO @t, @c, @x;
END
CLOSE d;
DEALLOCATE d;
GO

-- K1. dw columns without a description (expected: no rows)
SELECT t.name AS table_name, c.name AS column_name
FROM sys.tables AS t
JOIN sys.columns AS c ON c.object_id = t.object_id
LEFT JOIN sys.extended_properties AS ep
       ON ep.major_id = c.object_id AND ep.minor_id = c.column_id AND ep.name = 'MS_Description'
WHERE SCHEMA_NAME(t.schema_id) = 'dw' AND ep.value IS NULL;

-- K2. the tables
SELECT t.name AS table_name, CAST(ep.value AS NVARCHAR(500)) AS description
FROM sys.tables AS t
LEFT JOIN sys.extended_properties AS ep
       ON ep.major_id = t.object_id AND ep.minor_id = 0 AND ep.name = 'MS_Description'
WHERE SCHEMA_NAME(t.schema_id) = 'dw'
ORDER BY t.name;

-- K3. the full dictionary: every column with type, NULL, key and meaning
SELECT
    t.name AS table_name,
    c.column_id,
    c.name AS column_name,
    CASE
        WHEN ty.name IN ('decimal', 'numeric') THEN CONCAT('DECIMAL(', c.precision, ',', c.scale, ')')
        WHEN ty.name = 'nvarchar'               THEN CONCAT('NVARCHAR(', c.max_length / 2, ')')
        WHEN ty.name IN ('varchar', 'char')     THEN CONCAT(UPPER(ty.name), '(', c.max_length, ')')
        WHEN ty.name = 'datetime2'              THEN CONCAT('DATETIME2(', c.scale, ')')
        ELSE UPPER(ty.name)
    END AS data_type,
    CASE WHEN c.is_nullable = 1 THEN 'yes' ELSE 'no' END AS null_allowed,
    CASE
        WHEN pk.column_id IS NOT NULL THEN 'PK'
        WHEN fk.referenced_object_id IS NOT NULL THEN 'FK -> ' + OBJECT_NAME(fk.referenced_object_id)
        ELSE ''
    END AS key_type,
    CAST(ep.value AS NVARCHAR(500)) AS description
FROM sys.tables AS t
JOIN sys.columns AS c  ON c.object_id = t.object_id
JOIN sys.types   AS ty ON ty.user_type_id = c.user_type_id
LEFT JOIN (
    SELECT ic.object_id, ic.column_id
    FROM sys.indexes AS i
    JOIN sys.index_columns AS ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
    WHERE i.is_primary_key = 1
) AS pk ON pk.object_id = c.object_id AND pk.column_id = c.column_id
LEFT JOIN sys.foreign_key_columns AS fk
       ON fk.parent_object_id = c.object_id AND fk.parent_column_id = c.column_id
LEFT JOIN sys.extended_properties AS ep
       ON ep.major_id = c.object_id AND ep.minor_id = c.column_id AND ep.name = 'MS_Description'
WHERE SCHEMA_NAME(t.schema_id) = 'dw'
ORDER BY CASE WHEN t.name LIKE 'fact%' THEN 0 WHEN t.name LIKE 'dim%' THEN 1 ELSE 2 END, t.name, c.column_id;
