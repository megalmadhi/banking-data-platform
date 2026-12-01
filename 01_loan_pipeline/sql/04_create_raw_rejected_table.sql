-- raw.rejected_applications: exact copy of the rejected CSV, every column as text.
-- Run by load_raw.py rejected, which recreates the table empty before loading.

USE BankDW;
GO

IF SCHEMA_ID('raw') IS NULL
    EXEC('CREATE SCHEMA raw');
GO

DROP TABLE IF EXISTS raw.rejected_applications;
GO

-- same column order as the CSV (the loader relies on it)
CREATE TABLE raw.rejected_applications (
    amount_requested   VARCHAR(50),     -- 'Amount Requested'      e.g. 1000.0
    application_date   VARCHAR(50),     -- 'Application Date'      e.g. 2007-05-26
    loan_title         NVARCHAR(4000),  -- 'Loan Title'            free text, longest is 3,585 characters
    risk_score         VARCHAR(50),     -- 'Risk_Score'            FICO / Vantage score
    dti                VARCHAR(50),     -- 'Debt-To-Income Ratio'  e.g. 10%
    zip_code           VARCHAR(50),     -- 'Zip Code'              e.g. 481xx
    state              VARCHAR(50),     -- 'State'                 e.g. NM
    emp_length         VARCHAR(50),     -- 'Employment Length'     e.g. 4 years
    policy_code        VARCHAR(50),     -- 'Policy Code'           0 or 2

    -- added by the loader
    source_file        VARCHAR(200),
    loaded_at          DATETIME2(0)
);
GO
