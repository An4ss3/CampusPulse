-- 05_create_facts.sql
-- Facts (constellation: 3 facts sharing DimEtudiant, DimFiliere, DimPeriode; DimModule shared by performance).
-- Observed values (FactPerformanceModule, FactResultatSemestre) and predicted values (FactPrediction) are separate.
-- Business rules enforced by CHECK:
--   NoteFinaleModule = 0.30*CC + 0.20*TP + 0.50*Exam  (NULL unless the 3 notes are valid)
--   Admis <=> SUM(NoteFinale*Coef) >= 12*SUM(Coef) (exact comparison, no rounding)
--   No historical decision for open periods (IsHistorique = 0).
-- FK to etl.BatchExecution is added in 06.
USE [CampusPulseDW];
SET NOCOUNT ON;
GO
IF OBJECT_ID(N'dw.FactPerformanceModule', N'U') IS NULL
CREATE TABLE [dw].[FactPerformanceModule] (
    [PerformanceKey]    bigint IDENTITY(1,1) NOT NULL,
    [IDInscription]     nvarchar(30)  NOT NULL,   -- degenerate dimension
    [EtudiantKey]       int           NOT NULL,
    [FiliereKey]        int           NOT NULL,
    [ModuleKey]         int           NOT NULL,
    [PeriodeKey]        int           NOT NULL,
    [IDNote]            nvarchar(20)  NULL,
    [IDAssiduite]       nvarchar(20)  NULL,
    [IDExamen]          nvarchar(20)  NULL,
    [Coefficient]       tinyint       NOT NULL,
    [Credits]           tinyint       NULL,
    [NoteCC]            decimal(5,2)  NULL,
    [NoteTP]            decimal(5,2)  NULL,
    [NoteExamen]        decimal(5,2)  NULL,
    [QualiteCC]         varchar(20)   NOT NULL,
    [QualiteTP]         varchar(20)   NOT NULL,
    [QualiteExamen]     varchar(20)   NOT NULL,
    [NoteFinaleModule]  decimal(9,6)  NULL,
    [NbSeances]         smallint      NULL,
    [NbAbsences]        smallint      NULL,
    [QualiteAssiduite]  varchar(24)   NOT NULL,
    [TauxAbsence]       AS (CASE WHEN [NbSeances] > 0 AND [NbAbsences] IS NOT NULL
                                 THEN CONVERT(decimal(9,6), [NbAbsences]) / [NbSeances] END) PERSISTED,
    [LoadBatchID]       int           NOT NULL,
    [LoadedAt]          datetime2(0)  NOT NULL CONSTRAINT [DF_FactPerf_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_FactPerformanceModule] PRIMARY KEY CLUSTERED ([PerformanceKey]),
    CONSTRAINT [UQ_FactPerf_Grain] UNIQUE ([IDInscription], [ModuleKey]),
    CONSTRAINT [FK_FactPerf_Etudiant] FOREIGN KEY ([EtudiantKey]) REFERENCES [dw].[DimEtudiant] ([EtudiantKey]),
    CONSTRAINT [FK_FactPerf_Filiere]  FOREIGN KEY ([FiliereKey])  REFERENCES [dw].[DimFiliere]  ([FiliereKey]),
    CONSTRAINT [FK_FactPerf_Module]   FOREIGN KEY ([ModuleKey])   REFERENCES [dw].[DimModule]   ([ModuleKey]),
    CONSTRAINT [FK_FactPerf_Periode]  FOREIGN KEY ([PeriodeKey])  REFERENCES [dw].[DimPeriode]  ([PeriodeKey]),
    CONSTRAINT [CK_FactPerf_Coef]     CHECK ([Coefficient] > 0),
    CONSTRAINT [CK_FactPerf_NoteCC]   CHECK ([NoteCC] BETWEEN 0 AND 20),
    CONSTRAINT [CK_FactPerf_NoteTP]   CHECK ([NoteTP] BETWEEN 0 AND 20),
    CONSTRAINT [CK_FactPerf_NoteEx]   CHECK ([NoteExamen] BETWEEN 0 AND 20),
    CONSTRAINT [CK_FactPerf_QCC] CHECK ([QualiteCC] IN ('OK','MANQUANT','ABS','NON_NUMERIQUE','HORS_BAREME','LIGNE_ABSENTE')),
    CONSTRAINT [CK_FactPerf_QTP] CHECK ([QualiteTP] IN ('OK','MANQUANT','ABS','NON_NUMERIQUE','HORS_BAREME','LIGNE_ABSENTE')),
    CONSTRAINT [CK_FactPerf_QEx] CHECK ([QualiteExamen] IN ('OK','MANQUANT','ABS','NON_NUMERIQUE','HORS_BAREME','LIGNE_ABSENTE','NON_APPLICABLE')),
    CONSTRAINT [CK_FactPerf_QAss] CHECK ([QualiteAssiduite] IN ('OK','ABSENCES_MANQUANTES','ABSENCES_NEGATIVES','ABSENCES_NON_ENTIERES',
                                                              'ABSENCES_SUP_SEANCES','SEANCES_INVALIDE','LIGNE_ABSENTE')),
    CONSTRAINT [CK_FactPerf_QCC_Val] CHECK (([QualiteCC] = 'OK' AND [NoteCC] IS NOT NULL) OR ([QualiteCC] <> 'OK' AND [NoteCC] IS NULL)),
    CONSTRAINT [CK_FactPerf_QTP_Val] CHECK (([QualiteTP] = 'OK' AND [NoteTP] IS NOT NULL) OR ([QualiteTP] <> 'OK' AND [NoteTP] IS NULL)),
    CONSTRAINT [CK_FactPerf_QEx_Val] CHECK (([QualiteExamen] = 'OK' AND [NoteExamen] IS NOT NULL) OR ([QualiteExamen] <> 'OK' AND [NoteExamen] IS NULL)),
    CONSTRAINT [CK_FactPerf_Seances] CHECK ([NbSeances] IS NULL OR [NbSeances] > 0),
    CONSTRAINT [CK_FactPerf_Absences] CHECK ([NbAbsences] IS NULL OR [NbAbsences] >= 0),
    CONSTRAINT [CK_FactPerf_AbsSeances] CHECK ([NbAbsences] IS NULL OR [NbSeances] IS NULL OR [NbAbsences] <= [NbSeances]),
    CONSTRAINT [CK_FactPerf_QAss_Val] CHECK (([QualiteAssiduite] = 'OK' AND [NbAbsences] IS NOT NULL AND [NbSeances] IS NOT NULL)
                                          OR ([QualiteAssiduite] <> 'OK' AND ([NbAbsences] IS NULL OR [NbSeances] IS NULL))),
    CONSTRAINT [CK_FactPerf_NoteFinale] CHECK (
        ([NoteFinaleModule] IS NULL AND ([NoteCC] IS NULL OR [NoteTP] IS NULL OR [NoteExamen] IS NULL))
        OR ([NoteFinaleModule] IS NOT NULL AND [NoteCC] IS NOT NULL AND [NoteTP] IS NOT NULL AND [NoteExamen] IS NOT NULL
            AND [NoteFinaleModule] BETWEEN 0 AND 20
            AND ABS([NoteFinaleModule] - (0.30 * [NoteCC] + 0.20 * [NoteTP] + 0.50 * [NoteExamen])) < 0.000001))
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactPerf_Etudiant' AND object_id = OBJECT_ID(N'dw.FactPerformanceModule'))
    CREATE NONCLUSTERED INDEX [IX_FactPerf_Etudiant] ON [dw].[FactPerformanceModule] ([EtudiantKey]);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactPerf_Filiere' AND object_id = OBJECT_ID(N'dw.FactPerformanceModule'))
    CREATE NONCLUSTERED INDEX [IX_FactPerf_Filiere] ON [dw].[FactPerformanceModule] ([FiliereKey]);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactPerf_Module' AND object_id = OBJECT_ID(N'dw.FactPerformanceModule'))
    CREATE NONCLUSTERED INDEX [IX_FactPerf_Module] ON [dw].[FactPerformanceModule] ([ModuleKey]);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactPerf_Periode' AND object_id = OBJECT_ID(N'dw.FactPerformanceModule'))
    CREATE NONCLUSTERED INDEX [IX_FactPerf_Periode] ON [dw].[FactPerformanceModule] ([PeriodeKey]);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_FactPerf_IDNote' AND object_id = OBJECT_ID(N'dw.FactPerformanceModule'))
    CREATE UNIQUE NONCLUSTERED INDEX [UX_FactPerf_IDNote] ON [dw].[FactPerformanceModule] ([IDNote]) WHERE [IDNote] IS NOT NULL;
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_FactPerf_IDAssiduite' AND object_id = OBJECT_ID(N'dw.FactPerformanceModule'))
    CREATE UNIQUE NONCLUSTERED INDEX [UX_FactPerf_IDAssiduite] ON [dw].[FactPerformanceModule] ([IDAssiduite]) WHERE [IDAssiduite] IS NOT NULL;
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_FactPerf_IDExamen' AND object_id = OBJECT_ID(N'dw.FactPerformanceModule'))
    CREATE UNIQUE NONCLUSTERED INDEX [UX_FactPerf_IDExamen] ON [dw].[FactPerformanceModule] ([IDExamen]) WHERE [IDExamen] IS NOT NULL;
GO
IF OBJECT_ID(N'dw.FactResultatSemestre', N'U') IS NULL
CREATE TABLE [dw].[FactResultatSemestre] (
    [ResultatKey]              int IDENTITY(1,1) NOT NULL,
    [IDInscription]            nvarchar(30)  NOT NULL,   -- degenerate dimension, grain = 1 inscription
    [EtudiantKey]              int           NOT NULL,
    [FiliereKey]               int           NOT NULL,
    [PeriodeKey]               int           NOT NULL,
    [IsHistorique]             bit           NOT NULL,   -- 1 = closed period (exam results exist), 0 = open period
    [NbModulesAttendus]        tinyint       NOT NULL,
    [NbModulesNoteFinale]      tinyint       NOT NULL,
    [CoefficientTotalAttendu]  smallint      NOT NULL,
    [SommeNotesPonderees]      decimal(14,6) NULL,       -- SUM(NoteFinaleModule*Coefficient), only if target eligible
    [SommeCoefficients]        smallint      NULL,
    [MoyenneSemestre]          decimal(12,8) NULL,       -- information only; the decision uses the exact sums
    [DecisionHistorique]       nvarchar(10)  NULL,
    [CibleEligible]            bit           NOT NULL,   -- 1 = target reliably computable (usable as ML label)
    [MoyenneCC]                decimal(10,6) NULL,       -- pre-exam aggregates (coefficient-weighted over valid values)
    [MoyenneTP]                decimal(10,6) NULL,
    [NbModulesCC]              tinyint       NOT NULL,
    [NbModulesTP]              tinyint       NOT NULL,
    [NbModulesExamen]          tinyint       NOT NULL,
    [NbModulesAssiduite]       tinyint       NOT NULL,
    [TauxAbsence]              decimal(9,6)  NULL,       -- SUM(absences)/SUM(seances) over valid attendance rows
    [LoadBatchID]              int           NOT NULL,
    [LoadedAt]                 datetime2(0)  NOT NULL CONSTRAINT [DF_FactRes_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_FactResultatSemestre] PRIMARY KEY CLUSTERED ([ResultatKey]),
    CONSTRAINT [UQ_FactRes_Inscription] UNIQUE ([IDInscription]),
    CONSTRAINT [FK_FactRes_Etudiant] FOREIGN KEY ([EtudiantKey]) REFERENCES [dw].[DimEtudiant] ([EtudiantKey]),
    CONSTRAINT [FK_FactRes_Filiere]  FOREIGN KEY ([FiliereKey])  REFERENCES [dw].[DimFiliere]  ([FiliereKey]),
    CONSTRAINT [FK_FactRes_Periode]  FOREIGN KEY ([PeriodeKey])  REFERENCES [dw].[DimPeriode]  ([PeriodeKey]),
    CONSTRAINT [CK_FactRes_Decision] CHECK ([DecisionHistorique] IS NULL OR [DecisionHistorique] IN (N'Admis', N'Non admis')),
    CONSTRAINT [CK_FactRes_Modules]  CHECK ([NbModulesNoteFinale] <= [NbModulesAttendus]),
    CONSTRAINT [CK_FactRes_Moyenne]  CHECK ([MoyenneSemestre] IS NULL OR [MoyenneSemestre] BETWEEN 0 AND 20),
    CONSTRAINT [CK_FactRes_TauxAbs]  CHECK ([TauxAbsence] IS NULL OR [TauxAbsence] BETWEEN 0 AND 1),
    CONSTRAINT [CK_FactRes_MoyCC]    CHECK ([MoyenneCC] IS NULL OR [MoyenneCC] BETWEEN 0 AND 20),
    CONSTRAINT [CK_FactRes_MoyTP]    CHECK ([MoyenneTP] IS NULL OR [MoyenneTP] BETWEEN 0 AND 20),
    CONSTRAINT [CK_FactRes_Cible] CHECK (
        ([CibleEligible] = 1 AND [IsHistorique] = 1 AND [NbModulesAttendus] > 0
            AND [NbModulesNoteFinale] = [NbModulesAttendus]
            AND [SommeNotesPonderees] IS NOT NULL AND [SommeCoefficients] = [CoefficientTotalAttendu]
            AND [MoyenneSemestre] IS NOT NULL
            AND (([DecisionHistorique] = N'Admis'     AND [SommeNotesPonderees] >= 12 * [SommeCoefficients])
              OR ([DecisionHistorique] = N'Non admis' AND [SommeNotesPonderees] <  12 * [SommeCoefficients])))
        OR ([CibleEligible] = 0 AND [SommeNotesPonderees] IS NULL AND [SommeCoefficients] IS NULL
            AND [MoyenneSemestre] IS NULL AND [DecisionHistorique] IS NULL))
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactRes_Etudiant' AND object_id = OBJECT_ID(N'dw.FactResultatSemestre'))
    CREATE NONCLUSTERED INDEX [IX_FactRes_Etudiant] ON [dw].[FactResultatSemestre] ([EtudiantKey]);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactRes_Filiere' AND object_id = OBJECT_ID(N'dw.FactResultatSemestre'))
    CREATE NONCLUSTERED INDEX [IX_FactRes_Filiere] ON [dw].[FactResultatSemestre] ([FiliereKey]);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactRes_Periode' AND object_id = OBJECT_ID(N'dw.FactResultatSemestre'))
    CREATE NONCLUSTERED INDEX [IX_FactRes_Periode] ON [dw].[FactResultatSemestre] ([PeriodeKey]);
-- one inscription per student and period is guaranteed by the staging rules; enforce it via keys:
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_FactRes_EtudiantPeriode' AND object_id = OBJECT_ID(N'dw.FactResultatSemestre'))
    CREATE UNIQUE NONCLUSTERED INDEX [UX_FactRes_EtudiantPeriode] ON [dw].[FactResultatSemestre] ([EtudiantKey], [PeriodeKey]);
GO
IF OBJECT_ID(N'dw.FactPrediction', N'U') IS NULL
CREATE TABLE [dw].[FactPrediction] (
    [PredictionKey]     bigint IDENTITY(1,1) NOT NULL,
    [IDInscription]     nvarchar(30)  NOT NULL,   -- degenerate dimension (open-period inscription)
    [EtudiantKey]       int           NOT NULL,
    [FiliereKey]        int           NOT NULL,
    [PeriodeKey]        int           NOT NULL,
    [PredictionRunID]   nvarchar(40)  NOT NULL,   -- one value per execution of the ML script
    [ModelName]         nvarchar(100) NOT NULL,
    [ModelVersion]      nvarchar(50)  NOT NULL,
    [DatePrediction]    datetime2(0)  NOT NULL,
    [ClassePredite]     nvarchar(10)  NOT NULL,
    [ProbabiliteAdmis]  decimal(7,6)  NULL,
    [ScoreConfiance]    decimal(7,6)  NULL,
    [MoyennePredite]    decimal(9,6)  NULL,
    [IsPredit]          bit           NOT NULL CONSTRAINT [DF_FactPred_IsPredit] DEFAULT (1),
    [LoadBatchID]       int           NOT NULL,
    [LoadedAt]          datetime2(0)  NOT NULL CONSTRAINT [DF_FactPred_LoadedAt] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_FactPrediction] PRIMARY KEY CLUSTERED ([PredictionKey]),
    CONSTRAINT [UQ_FactPred_Grain] UNIQUE ([IDInscription], [ModelVersion], [PredictionRunID]),
    CONSTRAINT [FK_FactPred_Etudiant] FOREIGN KEY ([EtudiantKey]) REFERENCES [dw].[DimEtudiant] ([EtudiantKey]),
    CONSTRAINT [FK_FactPred_Filiere]  FOREIGN KEY ([FiliereKey])  REFERENCES [dw].[DimFiliere]  ([FiliereKey]),
    CONSTRAINT [FK_FactPred_Periode]  FOREIGN KEY ([PeriodeKey])  REFERENCES [dw].[DimPeriode]  ([PeriodeKey]),
    CONSTRAINT [CK_FactPred_Classe]   CHECK ([ClassePredite] IN (N'Admis', N'Non admis')),
    CONSTRAINT [CK_FactPred_Proba]    CHECK ([ProbabiliteAdmis] IS NULL OR [ProbabiliteAdmis] BETWEEN 0 AND 1),
    CONSTRAINT [CK_FactPred_Score]    CHECK ([ScoreConfiance] IS NULL OR [ScoreConfiance] BETWEEN 0 AND 1),
    CONSTRAINT [CK_FactPred_Moyenne]  CHECK ([MoyennePredite] IS NULL OR [MoyennePredite] BETWEEN 0 AND 20),
    CONSTRAINT [CK_FactPred_IsPredit] CHECK ([IsPredit] = 1)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactPred_Etudiant' AND object_id = OBJECT_ID(N'dw.FactPrediction'))
    CREATE NONCLUSTERED INDEX [IX_FactPred_Etudiant] ON [dw].[FactPrediction] ([EtudiantKey]);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactPred_Filiere' AND object_id = OBJECT_ID(N'dw.FactPrediction'))
    CREATE NONCLUSTERED INDEX [IX_FactPred_Filiere] ON [dw].[FactPrediction] ([FiliereKey]);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_FactPred_Periode' AND object_id = OBJECT_ID(N'dw.FactPrediction'))
    CREATE NONCLUSTERED INDEX [IX_FactPred_Periode] ON [dw].[FactPrediction] ([PeriodeKey]);
GO
PRINT N'[05] facts ready.';
GO
