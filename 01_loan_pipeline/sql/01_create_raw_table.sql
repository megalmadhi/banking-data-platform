-- raw.loans: exact copy of the loans CSV, every column as text.
-- Run by load_raw.py, which recreates the table empty before loading.

USE BankDW;
GO

IF SCHEMA_ID('raw') IS NULL
    EXEC('CREATE SCHEMA raw');
GO

DROP TABLE IF EXISTS raw.loans;
GO

CREATE TABLE raw.loans (
    -- loan identity and terms
    id                      VARCHAR(100),
    loan_amnt               VARCHAR(50),
    funded_amnt             VARCHAR(50),
    term                    VARCHAR(50),
    int_rate                VARCHAR(50),
    installment             VARCHAR(50),
    grade                   VARCHAR(50),
    sub_grade               VARCHAR(50),
    purpose                 VARCHAR(100),
    title                   NVARCHAR(500),
    issue_d                 VARCHAR(50),
    loan_status             VARCHAR(100),
    initial_list_status     VARCHAR(50),
    application_type        VARCHAR(50),
    disbursement_method     VARCHAR(50),

    -- borrower
    emp_title               NVARCHAR(500),
    emp_length              VARCHAR(50),
    home_ownership          VARCHAR(50),
    annual_inc              VARCHAR(50),
    verification_status     VARCHAR(50),
    zip_code                VARCHAR(50),
    addr_state              VARCHAR(50),

    -- credit history
    dti                     VARCHAR(50),
    delinq_2yrs             VARCHAR(50),
    earliest_cr_line        VARCHAR(50),
    fico_range_low          VARCHAR(50),
    fico_range_high         VARCHAR(50),
    inq_last_6mths          VARCHAR(50),
    open_acc                VARCHAR(50),
    pub_rec                 VARCHAR(50),
    revol_bal               VARCHAR(50),
    revol_util              VARCHAR(50),
    total_acc               VARCHAR(50),
    mort_acc                VARCHAR(50),
    pub_rec_bankruptcies    VARCHAR(50),

    -- repayment
    out_prncp               VARCHAR(50),
    total_pymnt             VARCHAR(50),
    total_rec_prncp         VARCHAR(50),
    total_rec_int           VARCHAR(50),
    total_rec_late_fee      VARCHAR(50),
    recoveries              VARCHAR(50),
    collection_recovery_fee VARCHAR(50),
    last_pymnt_d            VARCHAR(50),
    last_pymnt_amnt         VARCHAR(50),
    hardship_flag           VARCHAR(50),
    debt_settlement_flag    VARCHAR(50),

    -- added by the loader
    source_file             VARCHAR(200),
    loaded_at               DATETIME2(0)
);
GO
