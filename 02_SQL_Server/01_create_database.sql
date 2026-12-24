-- 01_create_database.sql
-- Creates CampusPulseDW only if it does not exist. Never drops anything.
-- Run against master. Windows authentication. Server defaults for files/collation.
SET NOCOUNT ON;
SET XACT_ABORT ON;
GO
IF DB_ID(N'CampusPulseDW') IS NULL
BEGIN
    PRINT N'[01] CampusPulseDW not found: creating it.';
    CREATE DATABASE [CampusPulseDW];
END
ELSE
BEGIN
    PRINT N'[01] CampusPulseDW already exists: inspecting only, nothing is modified.';
    DECLARE @sql nvarchar(max) = N'
        USE [CampusPulseDW];
        SELECT s.name AS SchemaName, o.type_desc AS ObjectType, COUNT(*) AS Objects
        FROM sys.objects AS o JOIN sys.schemas AS s ON s.schema_id = o.schema_id
        WHERE o.is_ms_shipped = 0
        GROUP BY s.name, o.type_desc ORDER BY s.name, o.type_desc;';
    EXEC (@sql);
END
GO
IF DATABASEPROPERTYEX(N'CampusPulseDW', 'Status') <> N'ONLINE'
    THROW 50001, N'CampusPulseDW is not ONLINE.', 1;
SELECT name AS DatabaseName, state_desc, collation_name, compatibility_level, recovery_model_desc
FROM sys.databases WHERE name = N'CampusPulseDW';
GO
