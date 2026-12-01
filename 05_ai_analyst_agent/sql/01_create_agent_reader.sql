-- Project 5: a database user for the AI agent that can only READ the dw schema.
-- Run in SSMS on BankDW, logged in as yourself (Windows login). Safe to run again.

USE BankDW;
GO

-- A. the user. WITHOUT LOGIN = nobody can connect as it from outside.
-- The agent's Python code connects with your Windows login, then switches to this user
-- with EXECUTE AS ... WITH NO REVERT, so for the rest of that connection it can never switch back.
IF DATABASE_PRINCIPAL_ID('agent_reader') IS NULL
    CREATE USER agent_reader WITHOUT LOGIN;
GO

-- B. permissions: read dw, nothing else
GRANT SELECT ON SCHEMA::dw TO agent_reader;

-- an explicit NO to every change, even if someone grants more by mistake later (DENY beats GRANT)
DENY INSERT, UPDATE, DELETE, ALTER, EXECUTE, REFERENCES ON SCHEMA::dw TO agent_reader;

-- raw and staging hold uncleaned data: the agent must never answer from them
DENY SELECT ON SCHEMA::raw TO agent_reader;
DENY SELECT ON SCHEMA::stg TO agent_reader;
GO

-- C. a description for the Project 2 view (09_data_dictionary.sql only describes tables),
-- so the agent's get_schema tool can explain it like every other table
DROP TABLE IF EXISTS #d;
CREATE TABLE #d (column_name SYSNAME, description NVARCHAR(500));

-- column_name '' = description of the view itself
INSERT INTO #d VALUES
    (N'', N'Monthly summary of dw.fact_rejected_application: one row per month and state. Use it for rejected counts per year or month (fast), instead of the 27.6M-row table.'),
    (N'month_date_key', N'First day of the month as yyyymmdd, e.g. 20151201 -> dim_date.date_key.'),
    (N'state_key', N'Applicant''s state -> dim_state. 0 = Unknown.'),
    (N'applications', N'Number of rejected applications in that month and state. SUM it for totals.'),
    (N'amount_requested', N'Total amount asked for (USD) in that month and state.'),
    (N'risk_score_sum', N'Sum of risk scores. Average risk score = SUM(risk_score_sum) / SUM(risk_score_count), never an average of averages.'),
    (N'risk_score_count', N'Number of applications that gave a risk score.'),
    (N'high_dti_applications', N'Applications with debt-to-income above 100%.');

DECLARE @c SYSNAME, @x NVARCHAR(500), @exists BIT;
DECLARE d CURSOR LOCAL FAST_FORWARD FOR SELECT column_name, description FROM #d;
OPEN d;
FETCH NEXT FROM d INTO @c, @x;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @exists = CASE WHEN EXISTS (
        SELECT 1 FROM sys.extended_properties
        WHERE name = 'MS_Description' AND major_id = OBJECT_ID('dw.fact_rejected_monthly')
          AND minor_id = CASE WHEN @c = '' THEN 0 ELSE COLUMNPROPERTY(OBJECT_ID('dw.fact_rejected_monthly'), @c, 'ColumnId') END
    ) THEN 1 ELSE 0 END;

    IF @c = '' AND @exists = 1
        EXEC sp_updateextendedproperty 'MS_Description', @x, 'SCHEMA', 'dw', 'VIEW', 'fact_rejected_monthly';
    ELSE IF @c = ''
        EXEC sp_addextendedproperty    'MS_Description', @x, 'SCHEMA', 'dw', 'VIEW', 'fact_rejected_monthly';
    ELSE IF @exists = 1
        EXEC sp_updateextendedproperty 'MS_Description', @x, 'SCHEMA', 'dw', 'VIEW', 'fact_rejected_monthly', 'COLUMN', @c;
    ELSE
        EXEC sp_addextendedproperty    'MS_Description', @x, 'SCHEMA', 'dw', 'VIEW', 'fact_rejected_monthly', 'COLUMN', @c;

    FETCH NEXT FROM d INTO @c, @x;
END
CLOSE d;
DEALLOCATE d;
GO

-- D. checks: act as the agent for a moment, then switch back (REVERT)
EXECUTE AS USER = 'agent_reader';

-- check 1: reading dw works (expect agent_reader and 2,260,668)
SELECT USER_NAME() AS acting_as, COUNT_BIG(*) AS loans FROM dw.fact_loan;

-- check 2: deleting is refused (expect "blocked"). WHERE 1 = 0 would delete nothing anyway.
BEGIN TRY
    DELETE FROM dw.fact_loan WHERE 1 = 0;
    SELECT 'check 2: DELETE was ALLOWED - something is wrong' AS result;
END TRY
BEGIN CATCH
    SELECT 'check 2: DELETE blocked (good)' AS result, ERROR_MESSAGE() AS message;
END CATCH;

-- check 3: staging is invisible (expect "blocked")
BEGIN TRY
    SELECT COUNT_BIG(*) AS stg_rows FROM stg.loans;
    SELECT 'check 3: stg was READABLE - something is wrong' AS result;
END TRY
BEGIN CATCH
    SELECT 'check 3: stg blocked (good)' AS result, ERROR_MESSAGE() AS message;
END CATCH;

REVERT;

-- check 4: back to yourself (expect your Windows name, not agent_reader)
SELECT SUSER_SNAME() AS back_as;

-- check 5: the view now has a description (expect 1 row with text)
SELECT CAST(value AS NVARCHAR(500)) AS view_description
FROM sys.extended_properties
WHERE major_id = OBJECT_ID('dw.fact_rejected_monthly') AND minor_id = 0 AND name = 'MS_Description';
