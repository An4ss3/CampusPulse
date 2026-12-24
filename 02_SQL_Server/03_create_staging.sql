-- 03_create_staging.sql
-- Staging: one table per Excel source. All business columns are NVARCHAR(255) NULL so that
-- raw anomalies (ABS, text in numeric fields, blanks, out-of-range values) are kept untouched.
-- Technical columns: BatchID (FK added in 06), SourceRowNumber = Excel row number (header = row 1).
-- No unique constraint on business keys: raw duplicates must be loadable, then rejected by Pentaho.
-- Rows of one batch are identified by (BatchID, SourceRowNumber).
USE [CampusPulseDW];
SET NOCOUNT ON;
GO
IF OBJECT_ID(N'stg.Filieres', N'U') IS NULL
BEGIN
    CREATE TABLE [stg].[Filieres] (
        [BatchID]          int           NOT NULL,
        [SourceRowNumber]  int           NOT NULL,
        [SourceFile]       nvarchar(260) NOT NULL CONSTRAINT [DF_stg_Filieres_SourceFile] DEFAULT (N'01_Filieres.xlsx'),
        [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_stg_Filieres_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    [CodeFiliere] nvarchar(255) NULL,
    [NomFiliere] nvarchar(255) NULL,
    [Departement] nvarchar(255) NULL,
        CONSTRAINT [PK_stg_Filieres] PRIMARY KEY CLUSTERED ([BatchID], [SourceRowNumber]),
        CONSTRAINT [CK_stg_Filieres_RowNumber] CHECK ([SourceRowNumber] >= 2)
    );
    CREATE NONCLUSTERED INDEX [IX_stg_Filieres_BusinessKey] ON [stg].[Filieres] ([BatchID], [CodeFiliere]);
END
GO
IF OBJECT_ID(N'stg.Etudiants', N'U') IS NULL
BEGIN
    CREATE TABLE [stg].[Etudiants] (
        [BatchID]          int           NOT NULL,
        [SourceRowNumber]  int           NOT NULL,
        [SourceFile]       nvarchar(260) NOT NULL CONSTRAINT [DF_stg_Etudiants_SourceFile] DEFAULT (N'02_Etudiants.xlsx'),
        [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_stg_Etudiants_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    [CodeEtudiant] nvarchar(255) NULL,
    [LibelleEtudiant] nvarchar(255) NULL,
    [CodeFiliere] nvarchar(255) NULL,
    [Ville] nvarchar(255) NULL,
    [TypeBac] nvarchar(255) NULL,
    [DateEntree] nvarchar(255) NULL,
        CONSTRAINT [PK_stg_Etudiants] PRIMARY KEY CLUSTERED ([BatchID], [SourceRowNumber]),
        CONSTRAINT [CK_stg_Etudiants_RowNumber] CHECK ([SourceRowNumber] >= 2)
    );
    CREATE NONCLUSTERED INDEX [IX_stg_Etudiants_BusinessKey] ON [stg].[Etudiants] ([BatchID], [CodeEtudiant]);
END
GO
IF OBJECT_ID(N'stg.Modules', N'U') IS NULL
BEGIN
    CREATE TABLE [stg].[Modules] (
        [BatchID]          int           NOT NULL,
        [SourceRowNumber]  int           NOT NULL,
        [SourceFile]       nvarchar(260) NOT NULL CONSTRAINT [DF_stg_Modules_SourceFile] DEFAULT (N'03_Modules.xlsx'),
        [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_stg_Modules_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    [CodeModule] nvarchar(255) NULL,
    [LibelleModule] nvarchar(255) NULL,
    [CodeFiliere] nvarchar(255) NULL,
    [CodeSemestre] nvarchar(255) NULL,
    [Coefficient] nvarchar(255) NULL,
    [Credits] nvarchar(255) NULL,
        CONSTRAINT [PK_stg_Modules] PRIMARY KEY CLUSTERED ([BatchID], [SourceRowNumber]),
        CONSTRAINT [CK_stg_Modules_RowNumber] CHECK ([SourceRowNumber] >= 2)
    );
    CREATE NONCLUSTERED INDEX [IX_stg_Modules_BusinessKey] ON [stg].[Modules] ([BatchID], [CodeModule]);
END
GO
IF OBJECT_ID(N'stg.Periodes', N'U') IS NULL
BEGIN
    CREATE TABLE [stg].[Periodes] (
        [BatchID]          int           NOT NULL,
        [SourceRowNumber]  int           NOT NULL,
        [SourceFile]       nvarchar(260) NOT NULL CONSTRAINT [DF_stg_Periodes_SourceFile] DEFAULT (N'04_Periodes.xlsx'),
        [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_stg_Periodes_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    [CodePeriode] nvarchar(255) NULL,
    [AnneeUniversitaire] nvarchar(255) NULL,
    [CodeSemestre] nvarchar(255) NULL,
    [DateDebut] nvarchar(255) NULL,
    [DateFin] nvarchar(255) NULL,
    [Statut] nvarchar(255) NULL,
        CONSTRAINT [PK_stg_Periodes] PRIMARY KEY CLUSTERED ([BatchID], [SourceRowNumber]),
        CONSTRAINT [CK_stg_Periodes_RowNumber] CHECK ([SourceRowNumber] >= 2)
    );
    CREATE NONCLUSTERED INDEX [IX_stg_Periodes_BusinessKey] ON [stg].[Periodes] ([BatchID], [CodePeriode]);
END
GO
IF OBJECT_ID(N'stg.Inscriptions', N'U') IS NULL
BEGIN
    CREATE TABLE [stg].[Inscriptions] (
        [BatchID]          int           NOT NULL,
        [SourceRowNumber]  int           NOT NULL,
        [SourceFile]       nvarchar(260) NOT NULL CONSTRAINT [DF_stg_Inscriptions_SourceFile] DEFAULT (N'05_Inscriptions.xlsx'),
        [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_stg_Inscriptions_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    [IDInscription] nvarchar(255) NULL,
    [CodeEtudiant] nvarchar(255) NULL,
    [CodePeriode] nvarchar(255) NULL,
    [DateInscription] nvarchar(255) NULL,
    [StatutInscription] nvarchar(255) NULL,
        CONSTRAINT [PK_stg_Inscriptions] PRIMARY KEY CLUSTERED ([BatchID], [SourceRowNumber]),
        CONSTRAINT [CK_stg_Inscriptions_RowNumber] CHECK ([SourceRowNumber] >= 2)
    );
    CREATE NONCLUSTERED INDEX [IX_stg_Inscriptions_BusinessKey] ON [stg].[Inscriptions] ([BatchID], [IDInscription]);
END
GO
IF OBJECT_ID(N'stg.Notes_CC_TP', N'U') IS NULL
BEGIN
    CREATE TABLE [stg].[Notes_CC_TP] (
        [BatchID]          int           NOT NULL,
        [SourceRowNumber]  int           NOT NULL,
        [SourceFile]       nvarchar(260) NOT NULL CONSTRAINT [DF_stg_Notes_CC_TP_SourceFile] DEFAULT (N'06_Notes_CC_TP.xlsx'),
        [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_stg_Notes_CC_TP_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    [IDNote] nvarchar(255) NULL,
    [IDInscription] nvarchar(255) NULL,
    [CodeModule] nvarchar(255) NULL,
    [NoteCC] nvarchar(255) NULL,
    [NoteTP] nvarchar(255) NULL,
    [DateSaisie] nvarchar(255) NULL,
        CONSTRAINT [PK_stg_Notes_CC_TP] PRIMARY KEY CLUSTERED ([BatchID], [SourceRowNumber]),
        CONSTRAINT [CK_stg_Notes_CC_TP_RowNumber] CHECK ([SourceRowNumber] >= 2)
    );
    CREATE NONCLUSTERED INDEX [IX_stg_Notes_CC_TP_BusinessKey] ON [stg].[Notes_CC_TP] ([BatchID], [IDNote]);
END
GO
IF OBJECT_ID(N'stg.Assiduite', N'U') IS NULL
BEGIN
    CREATE TABLE [stg].[Assiduite] (
        [BatchID]          int           NOT NULL,
        [SourceRowNumber]  int           NOT NULL,
        [SourceFile]       nvarchar(260) NOT NULL CONSTRAINT [DF_stg_Assiduite_SourceFile] DEFAULT (N'07_Assiduite.xlsx'),
        [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_stg_Assiduite_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    [IDAssiduite] nvarchar(255) NULL,
    [IDInscription] nvarchar(255) NULL,
    [CodeModule] nvarchar(255) NULL,
    [NbSeances] nvarchar(255) NULL,
    [NbAbsences] nvarchar(255) NULL,
    [DateMAJ] nvarchar(255) NULL,
        CONSTRAINT [PK_stg_Assiduite] PRIMARY KEY CLUSTERED ([BatchID], [SourceRowNumber]),
        CONSTRAINT [CK_stg_Assiduite_RowNumber] CHECK ([SourceRowNumber] >= 2)
    );
    CREATE NONCLUSTERED INDEX [IX_stg_Assiduite_BusinessKey] ON [stg].[Assiduite] ([BatchID], [IDAssiduite]);
END
GO
IF OBJECT_ID(N'stg.Examens_Finaux', N'U') IS NULL
BEGIN
    CREATE TABLE [stg].[Examens_Finaux] (
        [BatchID]          int           NOT NULL,
        [SourceRowNumber]  int           NOT NULL,
        [SourceFile]       nvarchar(260) NOT NULL CONSTRAINT [DF_stg_Examens_Finaux_SourceFile] DEFAULT (N'08_Examens_Finaux.xlsx'),
        [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_stg_Examens_Finaux_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    [IDExamen] nvarchar(255) NULL,
    [IDInscription] nvarchar(255) NULL,
    [CodeModule] nvarchar(255) NULL,
    [NoteExamen] nvarchar(255) NULL,
    [DateExamen] nvarchar(255) NULL,
        CONSTRAINT [PK_stg_Examens_Finaux] PRIMARY KEY CLUSTERED ([BatchID], [SourceRowNumber]),
        CONSTRAINT [CK_stg_Examens_Finaux_RowNumber] CHECK ([SourceRowNumber] >= 2)
    );
    CREATE NONCLUSTERED INDEX [IX_stg_Examens_Finaux_BusinessKey] ON [stg].[Examens_Finaux] ([BatchID], [IDExamen]);
END
GO
PRINT N'[03] staging tables ready.';
GO

