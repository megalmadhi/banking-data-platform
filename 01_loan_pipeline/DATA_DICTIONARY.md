# Data Dictionary - BankDW warehouse (`dw` schema)

Every table and column that Power BI (Project 2) reads. Types are taken from the database itself.
Layers before this one: `raw` (CSV as text) → `stg` (cleaned, typed) → `dw` (star schema, below).

## ERD (Entity Relationship Diagram)

Each line is a foreign key: one dimension row (`||`) is used by many fact rows (`o{`).
GitHub draws this diagram automatically.

```mermaid
erDiagram
    dim_date ||--o{ fact_loan : "issue_date_key"
    dim_state ||--o{ fact_loan : "state_key"
    dim_loan_product ||--o{ fact_loan : "product_key"
    dim_purpose ||--o{ fact_loan : "purpose_key"
    dim_loan_status ||--o{ fact_loan : "status_key"
    dim_borrower_profile ||--o{ fact_loan : "profile_key"
    dim_date ||--o{ fact_rejected_application : "application_date_key"
    dim_state ||--o{ fact_rejected_application : "state_key"

    fact_loan {
        bigint loan_id PK
        int issue_date_key FK
        smallint state_key FK
        smallint product_key FK
        smallint purpose_key FK
        smallint status_key FK
        smallint profile_key FK
        decimal loan_amount
        decimal interest_rate
        tinyint is_default
    }
    fact_rejected_application {
        bigint application_id PK
        int application_date_key FK
        smallint state_key FK
        decimal amount_requested
        smallint risk_score
    }
    dim_date {
        int date_key PK
        date full_date
        smallint year
        char year_month
    }
    dim_state {
        smallint state_key PK
        char state_code
        varchar region
    }
    dim_loan_product {
        smallint product_key PK
        tinyint term_months
        char grade
        char sub_grade
    }
    dim_purpose {
        smallint purpose_key PK
        varchar purpose_name
    }
    dim_loan_status {
        smallint status_key PK
        varchar loan_status
        bit is_default
    }
    dim_borrower_profile {
        smallint profile_key PK
        varchar home_ownership
        varchar emp_length_label
    }
```

## `dw.fact_loan`

One row per loan (2,260,668 rows). Grain: loan.

| Column | Type | NULL allowed | Key | Meaning |
|---|---|---|---|---|
| `loan_id` | BIGINT | no | PK | Lending Club loan ID (degenerate dimension). Links back to stg.loans and raw.loans. |
| `issue_date_key` | INT | no | FK → dim_date | Month the loan was issued (always the 1st of the month), e.g. 20151201 → dim_date. |
| `state_key` | SMALLINT | no | FK → dim_state | Borrower's state → dim_state. |
| `product_key` | SMALLINT | no | FK → dim_loan_product | Term + sub-grade → dim_loan_product. |
| `purpose_key` | SMALLINT | no | FK → dim_purpose | What the loan is for → dim_purpose. |
| `status_key` | SMALLINT | no | FK → dim_loan_status | Current status → dim_loan_status. |
| `profile_key` | SMALLINT | no | FK → dim_borrower_profile | Type of borrower → dim_borrower_profile. |
| `loan_amount` | DECIMAL(12,2) | no |  | Amount the borrower asked for (USD). |
| `funded_amount` | DECIMAL(12,2) | no |  | Amount actually lent (USD). Never above loan_amount. |
| `interest_rate` | DECIMAL(5,2) | no |  | Yearly interest rate in %, e.g. 13.99. |
| `installment` | DECIMAL(10,2) | no |  | Monthly payment (USD). |
| `annual_income` | DECIMAL(14,2) | yes |  | Self-reported yearly income (USD). NULL for 4 loans from 2007. |
| `dti` | DECIMAL(6,2) | yes |  | Debt-to-income ratio in %: monthly debt payments / monthly income. NULL = placeholder in the source (999 or negative). |
| `fico_low` | SMALLINT | no |  | Lower end of the borrower's FICO range at application (300-850). |
| `fico_high` | SMALLINT | no |  | Upper end of the FICO range. |
| `revolving_util_pct` | DECIMAL(6,2) | yes |  | Share of the credit card limit in use, in %. Can be above 100. |
| `credit_history_months` | INT | yes |  | Months between the first credit line and the issue date. |
| `outstanding_principal` | DECIMAL(12,2) | no |  | Principal still owed when the data was published (the file covers loans issued up to Dec 2018). |
| `total_paid` | DECIMAL(12,2) | no |  | Everything paid so far (principal + interest + fees). |
| `principal_paid` | DECIMAL(12,2) | no |  | Principal paid back so far. |
| `interest_paid` | DECIMAL(12,2) | no |  | Interest paid so far. |
| `recoveries` | DECIMAL(12,2) | no |  | Money recovered after a loan was charged off. |
| `is_default` | TINYINT | yes |  | 1 = Charged Off / Default, 0 = Fully Paid, NULL = still running. AVG(is_default) = default rate. |
| `flag_zero_income` | BIT | no |  | 1 = income reported as 0 (kept, not deleted). |
| `flag_high_dti` | BIT | no |  | 1 = DTI above 50 (real values, mostly joint applications). |
| `flag_revol_util_over_100` | BIT | no |  | 1 = credit card use above 100% of the limit. |

## `dw.fact_rejected_application`

One row per rejected application (27,648,741 rows). Grain: application.

| Column | Type | NULL allowed | Key | Meaning |
|---|---|---|---|---|
| `application_id` | BIGINT | no | PK | Number created in staging (the source file has no ID). |
| `application_date_key` | INT | no | FK → dim_date | Day the application was made → dim_date. |
| `state_key` | SMALLINT | no | FK → dim_state | Applicant's state → dim_state. 0 = Unknown (22 applications with an empty state). |
| `amount_requested` | DECIMAL(12,2) | no |  | Amount asked for (USD). 0 in 1,288 rows (source issue, test T20). |
| `risk_score` | SMALLINT | yes |  | FICO score before Nov 2013, Vantage score after (300-990). NULL = not given. |
| `dti` | DECIMAL(10,2) | yes |  | Debt-to-income ratio in %. NULL = placeholder in the source. |
| `emp_length_years` | TINYINT | yes |  | Years employed, 0-10 (10 = 10 or more). NULL = unknown. |
| `flag_high_dti` | BIT | no |  | 1 = DTI above 100%. |

## `dw.dim_date`

One row per calendar day, 2007-01-01 to 2018-12-31 (4,383 rows). Shared by both facts.

| Column | Type | NULL allowed | Key | Meaning |
|---|---|---|---|---|
| `date_key` | INT | no | PK | The date as a number yyyymmdd, e.g. 20151201. |
| `full_date` | DATE | no |  | The date. |
| `year` | SMALLINT | no |  | e.g. 2015. |
| `quarter` | TINYINT | no |  | 1-4. |
| `quarter_name` | CHAR(7) | no |  | e.g. 2015-Q4. |
| `month` | TINYINT | no |  | 1-12. |
| `month_name` | VARCHAR(10) | no |  | e.g. December. |
| `year_month` | CHAR(7) | no |  | e.g. 2015-12. Sorts correctly as text. |
| `day_of_month` | TINYINT | no |  | 1-31. |

## `dw.dim_state`

One row per US state + DC, plus Unknown (52 rows). Shared by both facts.

| Column | Type | NULL allowed | Key | Meaning |
|---|---|---|---|---|
| `state_key` | SMALLINT | no | PK | Surrogate key. 0 = Unknown. |
| `state_code` | CHAR(2) | no |  | Two-letter code, e.g. NY. '??' for Unknown. |
| `state_name` | VARCHAR(30) | no |  | e.g. New York. |
| `region` | VARCHAR(10) | no |  | US Census region: Northeast, Midwest, South, West (Unknown for key 0). |

## `dw.dim_loan_product`

One row per term + sub-grade (70 rows).

| Column | Type | NULL allowed | Key | Meaning |
|---|---|---|---|---|
| `product_key` | SMALLINT | no | PK | Surrogate key. |
| `term_months` | TINYINT | no |  | 36 or 60. |
| `term_label` | VARCHAR(10) | no |  | e.g. 36 months. |
| `grade` | CHAR(1) | no |  | Lending Club risk grade A (safest) to G (riskiest). |
| `sub_grade` | CHAR(2) | no |  | A1 to G5: five steps inside each grade. |

## `dw.dim_purpose`

One row per loan purpose (14 rows).

| Column | Type | NULL allowed | Key | Meaning |
|---|---|---|---|---|
| `purpose_key` | SMALLINT | no | PK | Surrogate key. |
| `purpose_code` | VARCHAR(30) | no |  | Value from the source, e.g. debt_consolidation. |
| `purpose_name` | VARCHAR(30) | no |  | Readable name, e.g. Debt consolidation. |

## `dw.dim_loan_status`

One row per status combination (8 rows).

| Column | Type | NULL allowed | Key | Meaning |
|---|---|---|---|---|
| `status_key` | SMALLINT | no | PK | Surrogate key. |
| `loan_status` | VARCHAR(20) | no |  | Fully Paid, Charged Off, Default, Current, Late, In Grace Period. |
| `is_finished` | BIT | no |  | 1 = the loan has ended (paid off or written off). |
| `is_default` | BIT | yes |  | 1 = defaulted, 0 = paid back, NULL = still running. |
| `meets_credit_policy` | BIT | no |  | 0 = loan from before a policy change that would not be approved today. |

## `dw.dim_borrower_profile`

One row per combination of 4 borrower traits that occurs (256 rows). Junk dimension: the data has no borrower ID.

| Column | Type | NULL allowed | Key | Meaning |
|---|---|---|---|---|
| `profile_key` | SMALLINT | no | PK | Surrogate key. |
| `home_ownership` | VARCHAR(10) | no |  | RENT, MORTGAGE, OWN or OTHER. |
| `emp_length_years` | TINYINT | yes |  | Years employed 0-10. NULL = unknown. |
| `emp_length_label` | VARCHAR(10) | no |  | Readable: < 1 year, 5 years, 10+ years, Unknown. |
| `income_verification` | VARCHAR(20) | no |  | Not Verified, Source Verified or Verified. |
| `application_type` | VARCHAR(20) | no |  | Individual or Joint App. |

## `dw.dq_test_log`

One row per data quality test per run of 08_dq_tests.sql (history).

| Column | Type | NULL allowed | Key | Meaning |
|---|---|---|---|---|
| `run_at` | DATETIME2(0) | no |  | When the test run started. |
| `test_id` | VARCHAR(5) | no |  | T01-T21. |
| `test_name` | VARCHAR(120) | no |  | What the rule checks. |
| `severity` | VARCHAR(5) | no |  | ERROR (must be 0) or WARN (known source issue, counted). |
| `failed_rows` | BIGINT | no |  | Rows that break the rule. |
| `status` | VARCHAR(4) | no |  | PASS, FAIL or WARN. |
