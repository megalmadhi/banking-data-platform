-- Create the BankDW database (only if it is missing).

IF DB_ID('BankDW') IS NULL
    CREATE DATABASE BankDW;
GO

-- small log file; the data can always be rebuilt
ALTER DATABASE BankDW SET RECOVERY SIMPLE;
GO
