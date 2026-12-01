-- Star schema dimensions: stg -> dw.dim_*
-- Run after 03 and 05. Drops the fact tables too, so run 07 afterwards.

USE BankDW;
GO

IF SCHEMA_ID('dw') IS NULL
    EXEC('CREATE SCHEMA dw');
GO

-- facts point to the dimensions, so they are dropped first
DROP TABLE IF EXISTS dw.fact_loan;
DROP TABLE IF EXISTS dw.fact_rejected_application;
DROP TABLE IF EXISTS dw.dim_date;
DROP TABLE IF EXISTS dw.dim_state;
DROP TABLE IF EXISTS dw.dim_loan_product;
DROP TABLE IF EXISTS dw.dim_purpose;
DROP TABLE IF EXISTS dw.dim_loan_status;
DROP TABLE IF EXISTS dw.dim_borrower_profile;
GO

-- D1. dim_date: one row per day, whole years covering both files
CREATE TABLE dw.dim_date (
    date_key        INT          NOT NULL PRIMARY KEY,   -- 20151201
    full_date       DATE         NOT NULL UNIQUE,
    [year]          SMALLINT     NOT NULL,
    [quarter]       TINYINT      NOT NULL,
    quarter_name    CHAR(7)      NOT NULL,               -- 2015-Q4
    [month]         TINYINT      NOT NULL,
    month_name      VARCHAR(10)  NOT NULL,
    year_month      CHAR(7)      NOT NULL,               -- 2015-12
    day_of_month    TINYINT      NOT NULL
);
GO

DECLARE @first DATE, @last DATE;

SELECT @first = DATEFROMPARTS(YEAR(MIN(d)), 1, 1),
       @last  = DATEFROMPARTS(YEAR(MAX(d)), 12, 31)
FROM (
    SELECT MIN(issue_date) AS d FROM stg.loans
    UNION ALL SELECT MAX(issue_date) FROM stg.loans
    UNION ALL SELECT MIN(application_date) FROM stg.rejected_applications
    UNION ALL SELECT MAX(application_date) FROM stg.rejected_applications
) AS all_dates;

INSERT INTO dw.dim_date
SELECT
    YEAR(d) * 10000 + MONTH(d) * 100 + DAY(d),
    d,
    YEAR(d),
    DATEPART(QUARTER, d),
    CONCAT(YEAR(d), '-Q', DATEPART(QUARTER, d)),
    MONTH(d),
    DATENAME(MONTH, d),
    FORMAT(d, 'yyyy-MM'),
    DAY(d)
FROM (
    SELECT DATEADD(DAY, value, @first) AS d
    FROM GENERATE_SERIES(0, DATEDIFF(DAY, @first, @last))
) AS days;
GO

-- D2. dim_state: 50 states + DC with census region; key 0 = Unknown
-- (22 rejected applications have no state)
CREATE TABLE dw.dim_state (
    state_key       SMALLINT     NOT NULL PRIMARY KEY,
    state_code      CHAR(2)      NOT NULL UNIQUE,
    state_name      VARCHAR(30)  NOT NULL,
    region          VARCHAR(10)  NOT NULL
);
GO

INSERT INTO dw.dim_state VALUES (0, '??', 'Unknown', 'Unknown');

INSERT INTO dw.dim_state
SELECT ROW_NUMBER() OVER (ORDER BY code), code, name, region
FROM (VALUES
    ('AL','Alabama','South'),        ('AK','Alaska','West'),            ('AZ','Arizona','West'),
    ('AR','Arkansas','South'),       ('CA','California','West'),        ('CO','Colorado','West'),
    ('CT','Connecticut','Northeast'),('DE','Delaware','South'),         ('DC','District of Columbia','South'),
    ('FL','Florida','South'),        ('GA','Georgia','South'),          ('HI','Hawaii','West'),
    ('ID','Idaho','West'),           ('IL','Illinois','Midwest'),       ('IN','Indiana','Midwest'),
    ('IA','Iowa','Midwest'),         ('KS','Kansas','Midwest'),         ('KY','Kentucky','South'),
    ('LA','Louisiana','South'),      ('ME','Maine','Northeast'),        ('MD','Maryland','South'),
    ('MA','Massachusetts','Northeast'),('MI','Michigan','Midwest'),     ('MN','Minnesota','Midwest'),
    ('MS','Mississippi','South'),    ('MO','Missouri','Midwest'),       ('MT','Montana','West'),
    ('NE','Nebraska','Midwest'),     ('NV','Nevada','West'),            ('NH','New Hampshire','Northeast'),
    ('NJ','New Jersey','Northeast'), ('NM','New Mexico','West'),        ('NY','New York','Northeast'),
    ('NC','North Carolina','South'), ('ND','North Dakota','Midwest'),   ('OH','Ohio','Midwest'),
    ('OK','Oklahoma','South'),       ('OR','Oregon','West'),            ('PA','Pennsylvania','Northeast'),
    ('RI','Rhode Island','Northeast'),('SC','South Carolina','South'),  ('SD','South Dakota','Midwest'),
    ('TN','Tennessee','South'),      ('TX','Texas','South'),            ('UT','Utah','West'),
    ('VT','Vermont','Northeast'),    ('VA','Virginia','South'),         ('WA','Washington','West'),
    ('WV','West Virginia','South'),  ('WI','Wisconsin','Midwest'),      ('WY','Wyoming','West')
) AS s(code, name, region);
GO

-- D3. dim_loan_product: term + sub-grade
CREATE TABLE dw.dim_loan_product (
    product_key     SMALLINT     NOT NULL PRIMARY KEY,
    term_months     TINYINT      NOT NULL,
    term_label      VARCHAR(10)  NOT NULL,               -- 36 months
    grade           CHAR(1)      NOT NULL,
    sub_grade       CHAR(2)      NOT NULL,
    CONSTRAINT uq_loan_product UNIQUE (term_months, sub_grade)
);
GO

INSERT INTO dw.dim_loan_product
SELECT ROW_NUMBER() OVER (ORDER BY term_months, sub_grade),
       term_months, CONCAT(term_months, ' months'), grade, sub_grade
FROM (SELECT DISTINCT term_months, grade, sub_grade FROM stg.loans) AS p;
GO

-- D4. dim_purpose
CREATE TABLE dw.dim_purpose (
    purpose_key     SMALLINT     NOT NULL PRIMARY KEY,
    purpose_code    VARCHAR(30)  NOT NULL UNIQUE,        -- debt_consolidation
    purpose_name    VARCHAR(30)  NOT NULL                -- Debt consolidation
);
GO

INSERT INTO dw.dim_purpose
SELECT ROW_NUMBER() OVER (ORDER BY purpose),
       purpose,
       UPPER(LEFT(purpose, 1)) + REPLACE(SUBSTRING(purpose, 2, 30), '_', ' ')
FROM (SELECT DISTINCT purpose FROM stg.loans) AS p;
GO

-- D5. dim_loan_status: status + flags (is_default NULL = still running)
CREATE TABLE dw.dim_loan_status (
    status_key          SMALLINT     NOT NULL PRIMARY KEY,
    loan_status         VARCHAR(20)  NOT NULL,
    is_finished         BIT          NOT NULL,
    is_default          BIT          NULL,
    meets_credit_policy BIT          NOT NULL,
    CONSTRAINT uq_loan_status UNIQUE (loan_status, meets_credit_policy)
);
GO

INSERT INTO dw.dim_loan_status
SELECT ROW_NUMBER() OVER (ORDER BY meets_credit_policy DESC, loan_status),
       loan_status, is_finished, is_default, meets_credit_policy
FROM (SELECT DISTINCT loan_status, is_finished, is_default, meets_credit_policy FROM stg.loans) AS s;
GO

-- D6. dim_borrower_profile: combinations of borrower traits (no borrower id in the data)
CREATE TABLE dw.dim_borrower_profile (
    profile_key         SMALLINT     NOT NULL PRIMARY KEY,
    home_ownership      VARCHAR(10)  NOT NULL,
    emp_length_years    TINYINT      NULL,
    emp_length_label    VARCHAR(10)  NOT NULL,
    income_verification VARCHAR(20)  NOT NULL,
    application_type    VARCHAR(20)  NOT NULL,
    CONSTRAINT uq_borrower_profile
        UNIQUE (home_ownership, emp_length_years, income_verification, application_type)
);
GO

INSERT INTO dw.dim_borrower_profile
SELECT ROW_NUMBER() OVER (ORDER BY home_ownership, emp_length_years, income_verification, application_type),
       home_ownership,
       emp_length_years,
       CASE
           WHEN emp_length_years IS NULL THEN 'Unknown'
           WHEN emp_length_years = 0     THEN '< 1 year'
           WHEN emp_length_years = 1     THEN '1 year'
           WHEN emp_length_years = 10    THEN '10+ years'
           ELSE CONCAT(emp_length_years, ' years')
       END,
       income_verification,
       application_type
FROM (SELECT DISTINCT home_ownership, emp_length_years, income_verification, application_type
      FROM stg.loans) AS b;
GO

-- K1. rows per dimension (expected: 4383, 52, 70, 14, 8, 256)
SELECT 'dim_date' AS dimension, COUNT(*) AS rows_ FROM dw.dim_date
UNION ALL SELECT 'dim_state',            COUNT(*) FROM dw.dim_state
UNION ALL SELECT 'dim_loan_product',     COUNT(*) FROM dw.dim_loan_product
UNION ALL SELECT 'dim_purpose',          COUNT(*) FROM dw.dim_purpose
UNION ALL SELECT 'dim_loan_status',      COUNT(*) FROM dw.dim_loan_status
UNION ALL SELECT 'dim_borrower_profile', COUNT(*) FROM dw.dim_borrower_profile;

-- K2. loan states missing from dim_state (expected: no rows)
SELECT DISTINCT l.state AS missing_state
FROM stg.loans AS l
WHERE NOT EXISTS (SELECT 1 FROM dw.dim_state AS s WHERE s.state_code = l.state);

-- K3. a look at the dimensions
SELECT * FROM dw.dim_state ORDER BY state_key;
SELECT * FROM dw.dim_loan_status ORDER BY status_key;
SELECT * FROM dw.dim_purpose ORDER BY purpose_key;
SELECT TOP (5) * FROM dw.dim_date ORDER BY date_key;
