-- Rebuilds everything after the raw load, in order: staging -> dimensions -> facts -> tests -> dictionary.
-- In SSMS turn on Query > SQLCMD Mode first, check the folder below, then F5. Takes about 10 minutes.
-- Stops at the first error. The raw tables are loaded before this with load_raw.py.

-- set this to the sql folder of your copy of the repository
:setvar sqlfolder C:\banking-data-platform\01_loan_pipeline\sql
:on error exit
GO

-- without SQLCMD Mode $(sqlfolder) is not replaced: stop here and run nothing below
IF '$(sqlfolder)' = '$' + '(sqlfolder)'
BEGIN
    RAISERROR('SQLCMD Mode is off. Turn on Query > SQLCMD Mode and run again. Nothing was run.', 16, 1);
    SET NOEXEC ON;
END
GO

PRINT '03 staging loans';
GO
:r $(sqlfolder)\03_staging.sql
GO
PRINT '05 staging rejected';
GO
:r $(sqlfolder)\05_staging_rejected.sql
GO
PRINT '06 dimensions';
GO
:r $(sqlfolder)\06_dw_dimensions.sql
GO
PRINT '07 facts';
GO
:r $(sqlfolder)\07_dw_facts.sql
GO
PRINT '08 data quality tests';
GO
:r $(sqlfolder)\08_dq_tests.sql
GO
PRINT '09 data dictionary';
GO
:r $(sqlfolder)\09_data_dictionary.sql
GO

-- final check: stop with an error if any test failed in this run
USE BankDW;
DECLARE @failed INT = (
    SELECT COUNT(*) FROM dw.dq_test_log
    WHERE status = 'FAIL' AND run_at = (SELECT MAX(run_at) FROM dw.dq_test_log)
);
IF @failed > 0
    RAISERROR('%d data quality test(s) failed, see dw.dq_test_log', 16, 1, @failed);
ELSE
    PRINT 'All steps done, no failed tests.';
GO

SET NOEXEC OFF;
GO
