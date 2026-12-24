-- 06_create_etl_metadata.sql
-- etl.BatchExecution : one row per Pentaho run. SourceSetHash identifies the set of Excel files (anti double load).
-- etl.SourceFileLog  : one row per source file and batch (hash, row count) for traceability.
-- etl.RejectLog      : every rejected / nulled / flagged value (rule, raw value, Excel row).
-- etl.QualityControl : reconciliation controls (expected vs actual) written by Pentaho.
-- Replay strategy: a batch with Status='SUCCESS' and the same (BatchType, SourceSetHash) cannot be inserted twice
-- (filtered unique index). DW loads are upserts on UNIQUE business keys, so a re-run never duplicates rows.
USE [CampusPulseDW];
SET NOCOUNT ON;
GO
IF OBJECT_ID(N'etl.BatchExecution', N'U') IS NULL
CREATE TABLE [etl].[BatchExecution] (
    [BatchID]        int IDENTITY(1,1) NOT NULL,
    [JobName]        nvarchar(100) NOT NULL,
    [BatchType]      nvarchar(20)  NOT NULL,
    [SourceSetHash]  char(64)      NULL,
    [StartedAt]      datetime2(0)  NOT NULL CONSTRAINT [DF_BatchExec_StartedAt] DEFAULT (SYSUTCDATETIME()),
    [EndedAt]        datetime2(0)  NULL,
    [Status]         nvarchar(10)  NOT NULL CONSTRAINT [DF_BatchExec_Status] DEFAULT (N'RUNNING'),
    [ExecutedBy]     nvarchar(128) NOT NULL CONSTRAINT [DF_BatchExec_By] DEFAULT (SUSER_SNAME()),
    [Message]        nvarchar(1000) NULL,
    CONSTRAINT [PK_BatchExecution] PRIMARY KEY CLUSTERED ([BatchID]),
    CONSTRAINT [CK_BatchExec_Type]   CHECK ([BatchType] IN (N'SOURCES_DW', N'PREDICTIONS')),
    CONSTRAINT [CK_BatchExec_Status] CHECK ([Status] IN (N'RUNNING', N'SUCCESS', N'FAILED')),
    CONSTRAINT [CK_BatchExec_Dates]  CHECK ([EndedAt] IS NULL OR [EndedAt] >= [StartedAt]),
    CONSTRAINT [CK_BatchExec_Hash]   CHECK ([SourceSetHash] IS NULL OR [SourceSetHash] NOT LIKE '%[^0-9a-f]%')
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_BatchExec_SuccessSourceSet' AND object_id = OBJECT_ID(N'etl.BatchExecution'))
    CREATE UNIQUE NONCLUSTERED INDEX [UX_BatchExec_SuccessSourceSet]
        ON [etl].[BatchExecution] ([BatchType], [SourceSetHash])
        WHERE [Status] = N'SUCCESS' AND [SourceSetHash] IS NOT NULL;
GO
IF OBJECT_ID(N'etl.SourceFileLog', N'U') IS NULL
CREATE TABLE [etl].[SourceFileLog] (
    [SourceFileLogID] int IDENTITY(1,1) NOT NULL,
    [BatchID]         int           NOT NULL,
    [SourceName]      nvarchar(30)  NOT NULL,
    [SourceFile]      nvarchar(260) NOT NULL,
    [FileSHA256]      char(64)      NOT NULL,
    [RowsRead]        int           NOT NULL,
    [LoggedAt]        datetime2(0)  NOT NULL CONSTRAINT [DF_SourceFileLog_At] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_SourceFileLog] PRIMARY KEY CLUSTERED ([SourceFileLogID]),
    CONSTRAINT [UQ_SourceFileLog] UNIQUE ([BatchID], [SourceName]),
    CONSTRAINT [FK_SourceFileLog_Batch] FOREIGN KEY ([BatchID]) REFERENCES [etl].[BatchExecution] ([BatchID]),
    CONSTRAINT [CK_SourceFileLog_Rows] CHECK ([RowsRead] >= 0)
);
GO
IF OBJECT_ID(N'etl.RejectLog', N'U') IS NULL
CREATE TABLE [etl].[RejectLog] (
    [RejectID]         bigint IDENTITY(1,1) NOT NULL,
    [BatchID]          int            NOT NULL,
    [SourceName]       nvarchar(30)   NOT NULL,
    [SourceFile]       nvarchar(260)  NULL,
    [SourceRowNumber]  int            NULL,       -- Excel row; NULL for derived findings (missing expected row, target not computable)
    [BusinessKey]      nvarchar(100)  NOT NULL,
    [ColumnName]       nvarchar(60)   NOT NULL,
    [RawValue]         nvarchar(500)  NULL,
    [RuleCode]         nvarchar(50)   NOT NULL,
    [Action]           nvarchar(40)   NOT NULL,
    [Description]      nvarchar(500)  NULL,
    [RejectedAt]       datetime2(0)   NOT NULL CONSTRAINT [DF_RejectLog_At] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_RejectLog] PRIMARY KEY CLUSTERED ([RejectID]),
    CONSTRAINT [UQ_RejectLog_Event] UNIQUE ([BatchID], [SourceName], [RuleCode], [BusinessKey], [ColumnName], [SourceRowNumber]),
    CONSTRAINT [FK_RejectLog_Batch] FOREIGN KEY ([BatchID]) REFERENCES [etl].[BatchExecution] ([BatchID]),
    CONSTRAINT [CK_RejectLog_Action] CHECK ([Action] IN (N'CORRIGER', N'REJETER_LIGNE', N'REJETER_LIGNE_CASCADE', N'METTRE_A_NULL',
                                                       N'CONSERVER_AVEC_INDICATEUR', N'EXCLURE_APPRENTISSAGE')),
    CONSTRAINT [CK_RejectLog_Row] CHECK ([SourceRowNumber] IS NULL OR [SourceRowNumber] >= 2)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_RejectLog_Rule' AND object_id = OBJECT_ID(N'etl.RejectLog'))
    CREATE NONCLUSTERED INDEX [IX_RejectLog_Rule] ON [etl].[RejectLog] ([RuleCode], [SourceName]);
GO
IF OBJECT_ID(N'etl.QualityControl', N'U') IS NULL
CREATE TABLE [etl].[QualityControl] (
    [ControlID]      bigint IDENTITY(1,1) NOT NULL,
    [BatchID]        int            NOT NULL,
    [ControlCode]    nvarchar(60)   NOT NULL,
    [ControlName]    nvarchar(200)  NOT NULL,
    [TargetTable]    nvarchar(128)  NULL,
    [ExpectedValue]  decimal(18,4)  NULL,
    [ActualValue]    decimal(18,4)  NULL,
    [Status]         nvarchar(10)   NOT NULL,
    [Details]        nvarchar(1000) NULL,
    [ExecutedAt]     datetime2(0)   NOT NULL CONSTRAINT [DF_QualityControl_At] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_QualityControl] PRIMARY KEY CLUSTERED ([ControlID]),
    CONSTRAINT [UQ_QualityControl] UNIQUE ([BatchID], [ControlCode]),
    CONSTRAINT [FK_QualityControl_Batch] FOREIGN KEY ([BatchID]) REFERENCES [etl].[BatchExecution] ([BatchID]),
    CONSTRAINT [CK_QualityControl_Status] CHECK ([Status] IN (N'PASS', N'FAIL', N'WARN', N'SKIPPED'))
);
GO
-- ---- FKs to etl.BatchExecution (added here because etl tables are created after staging/dw)
DECLARE @t TABLE (ord int IDENTITY, tbl sysname, fk sysname);
INSERT INTO @t (tbl, fk) VALUES
 (N'stg.Filieres',N'FK_stg_Filieres_Batch'),(N'stg.Etudiants',N'FK_stg_Etudiants_Batch'),(N'stg.Modules',N'FK_stg_Modules_Batch'),
 (N'stg.Periodes',N'FK_stg_Periodes_Batch'),(N'stg.Inscriptions',N'FK_stg_Inscriptions_Batch'),(N'stg.Notes_CC_TP',N'FK_stg_Notes_CC_TP_Batch'),
 (N'stg.Assiduite',N'FK_stg_Assiduite_Batch'),(N'stg.Examens_Finaux',N'FK_stg_Examens_Finaux_Batch'),
 (N'dw.DimFiliere',N'FK_DimFiliere_Batch'),(N'dw.DimEtudiant',N'FK_DimEtudiant_Batch'),(N'dw.DimModule',N'FK_DimModule_Batch'),
 (N'dw.DimPeriode',N'FK_DimPeriode_Batch'),(N'dw.FactPerformanceModule',N'FK_FactPerf_Batch'),
 (N'dw.FactResultatSemestre',N'FK_FactRes_Batch'),(N'dw.FactPrediction',N'FK_FactPred_Batch');
DECLARE @i int = 1, @n int = (SELECT COUNT(*) FROM @t), @tbl sysname, @fk sysname, @sql nvarchar(max);
WHILE @i <= @n
BEGIN
    SELECT @tbl = tbl, @fk = fk FROM @t WHERE ord = @i;
    IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = @fk)
    BEGIN
        SET @sql = N'ALTER TABLE ' + @tbl + N' ADD CONSTRAINT ' + QUOTENAME(@fk) +
                   CASE WHEN @tbl LIKE N'stg.%' THEN N' FOREIGN KEY ([BatchID])' ELSE N' FOREIGN KEY ([LoadBatchID])' END +
                   N' REFERENCES [etl].[BatchExecution] ([BatchID]);';
        EXEC (@sql);
    END
    SET @i += 1;
END
GO
PRINT N'[06] etl metadata and batch foreign keys ready.';
GO
