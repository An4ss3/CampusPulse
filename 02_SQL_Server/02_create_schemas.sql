-- 02_create_schemas.sql : stg (staging), dw (dimensions and facts), etl (batches, rejects, controls)
USE [CampusPulseDW];
SET NOCOUNT ON;
GO
IF SCHEMA_ID(N'stg') IS NULL EXEC (N'CREATE SCHEMA [stg] AUTHORIZATION [dbo]');
GO
IF SCHEMA_ID(N'dw')  IS NULL EXEC (N'CREATE SCHEMA [dw] AUTHORIZATION [dbo]');
GO
IF SCHEMA_ID(N'etl') IS NULL EXEC (N'CREATE SCHEMA [etl] AUTHORIZATION [dbo]');
GO
PRINT N'[02] schemas stg, dw, etl ready.';
GO
