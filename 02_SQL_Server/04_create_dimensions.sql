-- 04_create_dimensions.sql
-- Dimensions (Type 1). Surrogate keys = IDENTITY int. Business keys are UNIQUE (replay-safe lookups).
-- No "unknown member" rows are inserted: rows with unresolved references are rejected by Pentaho.
-- Dimensions are NOT linked to each other: facts carry all keys (single filter path for Power BI).
-- FK to etl.BatchExecution is added in 06.
USE [CampusPulseDW];
SET NOCOUNT ON;
GO
IF OBJECT_ID(N'dw.DimFiliere', N'U') IS NULL
CREATE TABLE [dw].[DimFiliere] (
    [FiliereKey]   int IDENTITY(1,1) NOT NULL,
    [CodeFiliere]  nvarchar(20)  NOT NULL,
    [NomFiliere]   nvarchar(100) NOT NULL,
    [Departement]  nvarchar(100) NULL,
    [LoadBatchID]  int           NOT NULL,
    [LoadedAt]     datetime2(0)  NOT NULL CONSTRAINT [DF_DimFiliere_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_DimFiliere] PRIMARY KEY CLUSTERED ([FiliereKey]),
    CONSTRAINT [UQ_DimFiliere_Code] UNIQUE ([CodeFiliere]),
    CONSTRAINT [CK_DimFiliere_Code] CHECK (LEN([CodeFiliere]) > 0)
);
GO
IF OBJECT_ID(N'dw.DimEtudiant', N'U') IS NULL
CREATE TABLE [dw].[DimEtudiant] (
    [EtudiantKey]      int IDENTITY(1,1) NOT NULL,
    [CodeEtudiant]     nvarchar(20)  NOT NULL,
    [LibelleEtudiant]  nvarchar(100) NULL,
    [CodeFiliere]      nvarchar(20)  NOT NULL,   -- descriptive attribute, no FK (avoids a second path to DimFiliere)
    [Ville]            nvarchar(50)  NULL,
    [TypeBac]          nvarchar(50)  NULL,
    [DateEntree]       date          NULL,
    [LoadBatchID]      int           NOT NULL,
    [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_DimEtudiant_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_DimEtudiant] PRIMARY KEY CLUSTERED ([EtudiantKey]),
    CONSTRAINT [UQ_DimEtudiant_Code] UNIQUE ([CodeEtudiant]),
    CONSTRAINT [CK_DimEtudiant_Code] CHECK (LEN([CodeEtudiant]) > 0)
);
GO
IF OBJECT_ID(N'dw.DimModule', N'U') IS NULL
CREATE TABLE [dw].[DimModule] (
    [ModuleKey]        int IDENTITY(1,1) NOT NULL,
    [CodeModule]       nvarchar(30)  NOT NULL,
    [LibelleModule]    nvarchar(150) NULL,
    [CodeFiliere]      nvarchar(20)  NOT NULL,   -- descriptive attribute, no FK
    [CodeSemestre]     nvarchar(5)   NOT NULL,
    [NumeroSemestre]   AS (CONVERT(tinyint, SUBSTRING([CodeSemestre], 2, 2))) PERSISTED,
    [Coefficient]      tinyint       NOT NULL,
    [Credits]          tinyint       NULL,
    [LoadBatchID]      int           NOT NULL,
    [LoadedAt]         datetime2(0)  NOT NULL CONSTRAINT [DF_DimModule_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_DimModule] PRIMARY KEY CLUSTERED ([ModuleKey]),
    CONSTRAINT [UQ_DimModule_Code] UNIQUE ([CodeModule]),
    CONSTRAINT [CK_DimModule_Semestre] CHECK ([CodeSemestre] LIKE N'S[0-9]' OR [CodeSemestre] LIKE N'S[0-9][0-9]'),
    CONSTRAINT [CK_DimModule_Coefficient] CHECK ([Coefficient] > 0),
    CONSTRAINT [CK_DimModule_Credits] CHECK ([Credits] IS NULL OR [Credits] > 0)
);
GO
IF OBJECT_ID(N'dw.DimPeriode', N'U') IS NULL
CREATE TABLE [dw].[DimPeriode] (
    [PeriodeKey]          int IDENTITY(1,1) NOT NULL,
    [CodePeriode]         nvarchar(20)  NOT NULL,
    [AnneeUniversitaire]  nvarchar(9)   NOT NULL,
    [CodeSemestre]        nvarchar(5)   NOT NULL,
    [NumeroSemestre]      AS (CONVERT(tinyint, SUBSTRING([CodeSemestre], 2, 2))) PERSISTED,
    [DateDebut]           date          NOT NULL,
    [DateFin]             date          NOT NULL,
    [Statut]              nvarchar(10)  NOT NULL,
    [IsCloturee]          AS (CONVERT(bit, CASE WHEN [Statut] = N'Cloturee' THEN 1 ELSE 0 END)) PERSISTED,
    [PeriodeOrdre]        AS (CONVERT(int, LEFT([AnneeUniversitaire], 4)) * 10 + CONVERT(int, SUBSTRING([CodeSemestre], 2, 2))) PERSISTED,
    [LoadBatchID]         int           NOT NULL,
    [LoadedAt]            datetime2(0)  NOT NULL CONSTRAINT [DF_DimPeriode_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_DimPeriode] PRIMARY KEY CLUSTERED ([PeriodeKey]),
    CONSTRAINT [UQ_DimPeriode_Code] UNIQUE ([CodePeriode]),
    CONSTRAINT [UQ_DimPeriode_AnneeSemestre] UNIQUE ([AnneeUniversitaire], [CodeSemestre]),
    CONSTRAINT [CK_DimPeriode_Annee] CHECK ([AnneeUniversitaire] LIKE N'[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]'),
    CONSTRAINT [CK_DimPeriode_Semestre] CHECK ([CodeSemestre] LIKE N'S[0-9]' OR [CodeSemestre] LIKE N'S[0-9][0-9]'),
    CONSTRAINT [CK_DimPeriode_Dates] CHECK ([DateDebut] <= [DateFin]),
    CONSTRAINT [CK_DimPeriode_Statut] CHECK ([Statut] IN (N'Cloturee', N'En_cours'))
);
GO
PRINT N'[04] dimensions ready.';
GO
