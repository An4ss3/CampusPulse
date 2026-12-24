-- 07_create_views.sql
-- Read views. CREATE OR ALTER: safe to re-run, contains no data.
-- ML rule: features available BEFORE the final exam (CC, TP, attendance, student attributes) are separated
-- from historical targets. No view exposes NoteExamen / NoteFinaleModule / MoyenneSemestre / DecisionHistorique
-- next to features, and the S5 view has no target column at all.
USE [CampusPulseDW];
SET NOCOUNT ON;
GO
CREATE OR ALTER VIEW [dw].[vw_PerformanceModule] AS
SELECT  f.PerformanceKey, f.IDInscription,
        p.CodePeriode, p.AnneeUniversitaire, p.CodeSemestre, p.NumeroSemestre, p.Statut, p.PeriodeOrdre,
        fi.CodeFiliere, fi.NomFiliere, fi.Departement,
        m.CodeModule, m.LibelleModule, f.Coefficient, f.Credits,
        e.CodeEtudiant, e.Ville, e.TypeBac,
        f.NoteCC, f.NoteTP, f.NoteExamen, f.NoteFinaleModule,
        f.QualiteCC, f.QualiteTP, f.QualiteExamen,
        f.NbSeances, f.NbAbsences, f.TauxAbsence, f.QualiteAssiduite,
        CASE WHEN f.NoteFinaleModule IS NULL THEN CONVERT(bit, 0) ELSE CONVERT(bit, 1) END AS NoteFinaleCalculee,
        CASE WHEN f.NoteFinaleModule >= 12 THEN CONVERT(bit, 1) WHEN f.NoteFinaleModule IS NULL THEN NULL ELSE CONVERT(bit, 0) END AS ModuleValide12
FROM dw.FactPerformanceModule f
JOIN dw.DimPeriode  p  ON p.PeriodeKey  = f.PeriodeKey
JOIN dw.DimFiliere  fi ON fi.FiliereKey = f.FiliereKey
JOIN dw.DimModule   m  ON m.ModuleKey   = f.ModuleKey
JOIN dw.DimEtudiant e  ON e.EtudiantKey = f.EtudiantKey;
GO
CREATE OR ALTER VIEW [dw].[vw_ResultatSemestre] AS
SELECT  r.ResultatKey, r.IDInscription,
        p.CodePeriode, p.AnneeUniversitaire, p.CodeSemestre, p.NumeroSemestre, p.Statut, p.PeriodeOrdre,
        fi.CodeFiliere, fi.NomFiliere, fi.Departement,
        e.CodeEtudiant, e.Ville, e.TypeBac,
        r.IsHistorique, r.NbModulesAttendus, r.NbModulesNoteFinale, r.CoefficientTotalAttendu,
        r.MoyenneSemestre, r.DecisionHistorique, r.CibleEligible,
        r.MoyenneCC, r.MoyenneTP, r.TauxAbsence,
        r.NbModulesCC, r.NbModulesTP, r.NbModulesExamen, r.NbModulesAssiduite,
        CASE WHEN r.IsHistorique = 0 THEN N'EN_COURS (aucune decision)'
             WHEN r.CibleEligible = 1 THEN N'OBSERVE'
             ELSE N'NON_CALCULABLE' END AS StatutResultat
FROM dw.FactResultatSemestre r
JOIN dw.DimPeriode  p  ON p.PeriodeKey  = r.PeriodeKey
JOIN dw.DimFiliere  fi ON fi.FiliereKey = r.FiliereKey
JOIN dw.DimEtudiant e  ON e.EtudiantKey = r.EtudiantKey;
GO
CREATE OR ALTER VIEW [dw].[vw_Assiduite] AS
SELECT  f.PerformanceKey, f.IDInscription,
        p.CodePeriode, p.AnneeUniversitaire, p.CodeSemestre, p.NumeroSemestre,
        fi.CodeFiliere, fi.NomFiliere, m.CodeModule, m.LibelleModule, e.CodeEtudiant,
        f.NbSeances, f.NbAbsences, f.TauxAbsence, f.QualiteAssiduite,
        CASE WHEN f.QualiteAssiduite = 'OK' THEN CONVERT(bit, 1) ELSE CONVERT(bit, 0) END AS AssiduiteValide
FROM dw.FactPerformanceModule f
JOIN dw.DimPeriode  p  ON p.PeriodeKey  = f.PeriodeKey
JOIN dw.DimFiliere  fi ON fi.FiliereKey = f.FiliereKey
JOIN dw.DimModule   m  ON m.ModuleKey   = f.ModuleKey
JOIN dw.DimEtudiant e  ON e.EtudiantKey = f.EtudiantKey;
GO
-- ML: pre-exam features per inscription (historical closed periods)
CREATE OR ALTER VIEW [dw].[vw_ML_Historique_Features] AS
SELECT  r.IDInscription, e.CodeEtudiant, p.CodePeriode, p.PeriodeOrdre, p.NumeroSemestre,
        fi.CodeFiliere, e.Ville, e.TypeBac,
        DATEDIFF(day, e.DateEntree, p.DateDebut) AS AncienneteJours,
        r.NbModulesAttendus, r.CoefficientTotalAttendu,
        r.MoyenneCC, r.MoyenneTP, r.TauxAbsence,
        r.NbModulesCC, r.NbModulesTP, r.NbModulesAssiduite
FROM dw.FactResultatSemestre r
JOIN dw.DimPeriode  p  ON p.PeriodeKey  = r.PeriodeKey AND p.Statut = N'Cloturee'
JOIN dw.DimFiliere  fi ON fi.FiliereKey = r.FiliereKey
JOIN dw.DimEtudiant e  ON e.EtudiantKey = r.EtudiantKey
WHERE r.IsHistorique = 1;
GO
-- ML: historical targets only (join on IDInscription with the features view). Keep only Cible_Eligible = 1 for training.
CREATE OR ALTER VIEW [dw].[vw_ML_Historique_Cibles] AS
SELECT  r.IDInscription,
        r.CibleEligible      AS Cible_Eligible,
        r.DecisionHistorique AS Cible_Decision,
        r.MoyenneSemestre    AS Cible_MoyenneSemestre
FROM dw.FactResultatSemestre r
WHERE r.IsHistorique = 1;
GO
-- ML: module-level pre-exam features (historical and open periods). Exam and final note are deliberately absent.
CREATE OR ALTER VIEW [dw].[vw_ML_Modules_PreExamen] AS
SELECT  f.IDInscription, p.CodePeriode, p.PeriodeOrdre, m.CodeModule, f.Coefficient,
        f.NoteCC, f.NoteTP, f.NbSeances, f.NbAbsences, f.TauxAbsence, f.QualiteCC, f.QualiteTP, f.QualiteAssiduite
FROM dw.FactPerformanceModule f
JOIN dw.DimPeriode p ON p.PeriodeKey = f.PeriodeKey
JOIN dw.DimModule  m ON m.ModuleKey  = f.ModuleKey;
GO
-- ML: S5 (open period) features. Same columns as vw_ML_Historique_Features, no target, no exam information.
CREATE OR ALTER VIEW [dw].[vw_ML_S5_Features] AS
SELECT  r.IDInscription, e.CodeEtudiant, p.CodePeriode, p.PeriodeOrdre, p.NumeroSemestre,
        fi.CodeFiliere, e.Ville, e.TypeBac,
        DATEDIFF(day, e.DateEntree, p.DateDebut) AS AncienneteJours,
        r.NbModulesAttendus, r.CoefficientTotalAttendu,
        r.MoyenneCC, r.MoyenneTP, r.TauxAbsence,
        r.NbModulesCC, r.NbModulesTP, r.NbModulesAssiduite
FROM dw.FactResultatSemestre r
JOIN dw.DimPeriode  p  ON p.PeriodeKey  = r.PeriodeKey AND p.Statut = N'En_cours'
JOIN dw.DimFiliere  fi ON fi.FiliereKey = r.FiliereKey
JOIN dw.DimEtudiant e  ON e.EtudiantKey = r.EtudiantKey
WHERE r.IsHistorique = 0;
GO
-- Predictions only (never mixed with observed values). TypeValeur is constant.
CREATE OR ALTER VIEW [dw].[vw_Predictions] AS
SELECT  N'PREDIT' AS TypeValeur,
        x.PredictionKey, x.IDInscription, e.CodeEtudiant, fi.CodeFiliere, fi.NomFiliere,
        p.CodePeriode, p.AnneeUniversitaire, p.CodeSemestre,
        x.PredictionRunID, x.ModelName, x.ModelVersion, x.DatePrediction,
        x.ClassePredite, x.ProbabiliteAdmis, x.ScoreConfiance, x.MoyennePredite
FROM dw.FactPrediction x
JOIN dw.DimPeriode  p  ON p.PeriodeKey  = x.PeriodeKey
JOIN dw.DimFiliere  fi ON fi.FiliereKey = x.FiliereKey
JOIN dw.DimEtudiant e  ON e.EtudiantKey = x.EtudiantKey;
GO
CREATE OR ALTER VIEW [dw].[vw_Predictions_Courantes] AS
SELECT * FROM (
    SELECT v.*, ROW_NUMBER() OVER (PARTITION BY v.IDInscription ORDER BY v.DatePrediction DESC, v.PredictionKey DESC) AS rn
    FROM dw.vw_Predictions v) t
WHERE t.rn = 1;
GO
PRINT N'[07] views ready.';
GO
