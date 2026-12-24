-- 09_validation_schema.sql
-- Verifies the physical schema through the SQL Server catalogs. Fails (THROW) if something is missing.
-- sqlcmd variable ExpectEmpty: 1 = business tables (stg/dw/etl) must contain no row (initial DDL state).
--                              0 = skip the emptiness test (after Pentaho loading).
USE [CampusPulseDW];
SET NOCOUNT ON;
GO
DECLARE @res TABLE (Check_ nvarchar(100), Expected nvarchar(60), Actual nvarchar(60), Status nvarchar(6));

-- Expected objects
DECLARE @tbl TABLE (name sysname);
INSERT @tbl VALUES (N'stg.Filieres'),(N'stg.Etudiants'),(N'stg.Modules'),(N'stg.Periodes'),(N'stg.Inscriptions'),(N'stg.Notes_CC_TP'),
 (N'stg.Assiduite'),(N'stg.Examens_Finaux'),(N'dw.DimFiliere'),(N'dw.DimEtudiant'),(N'dw.DimModule'),(N'dw.DimPeriode'),
 (N'dw.FactPerformanceModule'),(N'dw.FactResultatSemestre'),(N'dw.FactPrediction'),
 (N'etl.BatchExecution'),(N'etl.SourceFileLog'),(N'etl.RejectLog'),(N'etl.QualityControl');
DECLARE @vw TABLE (name sysname);
INSERT @vw VALUES (N'dw.vw_PerformanceModule'),(N'dw.vw_ResultatSemestre'),(N'dw.vw_Assiduite'),(N'dw.vw_ML_Historique_Features'),
 (N'dw.vw_ML_Historique_Cibles'),(N'dw.vw_ML_Modules_PreExamen'),(N'dw.vw_ML_S5_Features'),(N'dw.vw_Predictions'),(N'dw.vw_Predictions_Courantes');

INSERT @res SELECT N'schemas stg/dw/etl', N'3', CONVERT(nvarchar(60), COUNT(*)), CASE WHEN COUNT(*) = 3 THEN N'OK' ELSE N'FAIL' END
 FROM sys.schemas WHERE name IN (N'stg', N'dw', N'etl');
INSERT @res SELECT N'tables', CONVERT(nvarchar(60), (SELECT COUNT(*) FROM @tbl)), CONVERT(nvarchar(60), COUNT(*)),
 CASE WHEN COUNT(*) = (SELECT COUNT(*) FROM @tbl) THEN N'OK' ELSE N'FAIL' END
 FROM @tbl t WHERE OBJECT_ID(t.name, N'U') IS NOT NULL;
INSERT @res SELECT N'views', CONVERT(nvarchar(60), (SELECT COUNT(*) FROM @vw)), CONVERT(nvarchar(60), COUNT(*)),
 CASE WHEN COUNT(*) = (SELECT COUNT(*) FROM @vw) THEN N'OK' ELSE N'FAIL' END
 FROM @vw v WHERE OBJECT_ID(v.name, N'V') IS NOT NULL;
INSERT @res SELECT N'tables without primary key', N'0', CONVERT(nvarchar(60), COUNT(*)), CASE WHEN COUNT(*) = 0 THEN N'OK' ELSE N'FAIL' END
 FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id
 WHERE s.name IN (N'stg', N'dw', N'etl') AND NOT EXISTS (SELECT 1 FROM sys.key_constraints k WHERE k.parent_object_id = t.object_id AND k.type = 'PK');
INSERT @res SELECT N'untrusted or disabled constraints', N'0', CONVERT(nvarchar(60), COUNT(*)), CASE WHEN COUNT(*) = 0 THEN N'OK' ELSE N'FAIL' END
 FROM (SELECT is_disabled, is_not_trusted FROM sys.check_constraints UNION ALL SELECT is_disabled, is_not_trusted FROM sys.foreign_keys) c
 WHERE c.is_disabled = 1 OR c.is_not_trusted = 1;
INSERT @res SELECT N'FK dw facts -> dimensions (min 10)', N'>=10', CONVERT(nvarchar(60), COUNT(*)), CASE WHEN COUNT(*) >= 10 THEN N'OK' ELSE N'FAIL' END
 FROM sys.foreign_keys f JOIN sys.tables t ON t.object_id = f.parent_object_id AND SCHEMA_NAME(t.schema_id) = N'dw' AND t.name LIKE N'Fact%'
 JOIN sys.tables r ON r.object_id = f.referenced_object_id AND r.name LIKE N'Dim%';
INSERT @res SELECT N'grain/replay unique constraints (UQ_FactPerf_Grain, UQ_FactRes_Inscription, UQ_FactPred_Grain)', N'3', CONVERT(nvarchar(60), COUNT(*)),
 CASE WHEN COUNT(*) = 3 THEN N'OK' ELSE N'FAIL' END
 FROM sys.key_constraints WHERE name IN (N'UQ_FactPerf_Grain', N'UQ_FactRes_Inscription', N'UQ_FactPred_Grain');
INSERT @res SELECT N'UNIQUE business key on each dimension', N'4', CONVERT(nvarchar(60), COUNT(*)), CASE WHEN COUNT(*) = 4 THEN N'OK' ELSE N'FAIL' END
 FROM sys.key_constraints WHERE name IN (N'UQ_DimFiliere_Code', N'UQ_DimEtudiant_Code', N'UQ_DimModule_Code', N'UQ_DimPeriode_Code');
INSERT @res SELECT N'anti double-load index', N'1', CONVERT(nvarchar(60), COUNT(*)), CASE WHEN COUNT(*) = 1 THEN N'OK' ELSE N'FAIL' END
 FROM sys.indexes WHERE name = N'UX_BatchExec_SuccessSourceSet' AND is_unique = 1 AND has_filter = 1;
INSERT @res SELECT N'batch FK on staging/dw (15)', N'15', CONVERT(nvarchar(60), COUNT(*)), CASE WHEN COUNT(*) = 15 THEN N'OK' ELSE N'FAIL' END
 FROM sys.foreign_keys f WHERE f.name LIKE N'FK[_]%[_]Batch' AND f.referenced_object_id = OBJECT_ID(N'etl.BatchExecution') AND SCHEMA_NAME(OBJECTPROPERTY(f.parent_object_id, 'SchemaId')) IN (N'stg', N'dw');

-- Emptiness of business tables (no data loaded by SQL scripts)
IF $(ExpectEmpty) = 1
BEGIN
    DECLARE @rows bigint = 0, @sql nvarchar(max) = N'', @n bigint;
    SELECT @sql += N'SELECT @r = @r + COUNT_BIG(*) FROM ' + name + N';' FROM @tbl;
    EXEC sp_executesql @sql, N'@r bigint OUTPUT', @r = @rows OUTPUT;
    INSERT @res VALUES (N'rows in all stg/dw/etl tables (initial state)', N'0', CONVERT(nvarchar(60), @rows), CASE WHEN @rows = 0 THEN N'OK' ELSE N'FAIL' END);
END

SELECT Check_ AS [Check], Expected, Actual, Status FROM @res;
SELECT (SELECT COUNT(*) FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name IN (N'stg',N'dw',N'etl')) AS Tables_,
       (SELECT COUNT(*) FROM sys.views v JOIN sys.schemas s ON s.schema_id = v.schema_id WHERE s.name = N'dw') AS Views_,
       (SELECT COUNT(*) FROM sys.key_constraints k JOIN sys.tables t ON t.object_id = k.parent_object_id JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name IN (N'stg',N'dw',N'etl') AND k.type = 'PK') AS PrimaryKeys,
       (SELECT COUNT(*) FROM sys.key_constraints k JOIN sys.tables t ON t.object_id = k.parent_object_id JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name IN (N'stg',N'dw',N'etl') AND k.type = 'UQ') AS UniqueConstraints,
       (SELECT COUNT(*) FROM sys.foreign_keys f JOIN sys.tables t ON t.object_id = f.parent_object_id JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name IN (N'stg',N'dw',N'etl')) AS ForeignKeys,
       (SELECT COUNT(*) FROM sys.check_constraints c JOIN sys.tables t ON t.object_id = c.parent_object_id JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name IN (N'stg',N'dw',N'etl')) AS CheckConstraints,
       (SELECT COUNT(*) FROM sys.indexes i JOIN sys.tables t ON t.object_id = i.object_id JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name IN (N'stg',N'dw',N'etl') AND i.type > 0 AND i.is_primary_key = 0 AND i.is_unique_constraint = 0) AS OtherIndexes;

IF EXISTS (SELECT 1 FROM @res WHERE Status <> N'OK')
    THROW 50009, N'Schema validation failed: see the FAIL rows above.', 1;
PRINT N'[09] schema validation OK.';
GO

