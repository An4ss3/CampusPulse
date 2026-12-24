-- 08_quality_checks.sql
-- Read-only reconciliation checks, to run AFTER a Pentaho load. Inserts nothing.
-- Result set: ControlCode, ControlName, Expected, Actual, Status (PASS / FAIL / SKIPPED_EMPTY).
-- Expected is the value that must be reached (0 for violation counters).
USE [CampusPulseDW];
SET NOCOUNT ON;
GO
WITH n AS (
    SELECT (SELECT COUNT_BIG(*) FROM dw.FactPerformanceModule) AS nPerf,
           (SELECT COUNT_BIG(*) FROM dw.FactResultatSemestre)  AS nRes,
           (SELECT COUNT_BIG(*) FROM dw.FactPrediction)        AS nPred),
agg AS (
    SELECT r.ResultatKey, r.IDInscription, r.NbModulesAttendus, r.SommeNotesPonderees, r.SommeCoefficients, r.DecisionHistorique,
           r.CibleEligible, r.IsHistorique,
           (SELECT COUNT(*) FROM dw.FactPerformanceModule f WHERE f.IDInscription = r.IDInscription) AS nMod,
           (SELECT SUM(f.NoteFinaleModule * f.Coefficient) FROM dw.FactPerformanceModule f
             WHERE f.IDInscription = r.IDInscription) AS num,
           (SELECT SUM(f.Coefficient) FROM dw.FactPerformanceModule f
             WHERE f.IDInscription = r.IDInscription AND f.NoteFinaleModule IS NOT NULL) AS den,
           (SELECT COUNT(*) FROM dw.FactPerformanceModule f
             WHERE f.IDInscription = r.IDInscription AND f.NoteFinaleModule IS NULL) AS nNull
    FROM dw.FactResultatSemestre r),
chk AS (
    SELECT N'QC01' AS ControlCode, N'Inscriptions de FactPerformanceModule absentes de FactResultatSemestre' AS ControlName,
           CONVERT(decimal(18,4), 0) AS Expected,
           CONVERT(decimal(18,4), (SELECT COUNT(DISTINCT f.IDInscription) FROM dw.FactPerformanceModule f
                                   WHERE NOT EXISTS (SELECT 1 FROM dw.FactResultatSemestre r WHERE r.IDInscription = f.IDInscription))) AS Actual,
           0 AS NeedsPerf, 1 AS NeedsRes
    UNION ALL SELECT N'QC02', N'Inscriptions dont le nombre de lignes de performance differe de NbModulesAttendus', 0,
           (SELECT COUNT(*) FROM agg WHERE nMod <> NbModulesAttendus), 1, 1
    UNION ALL SELECT N'QC03', N'Moyenne: somme ponderee recalculee different de SommeNotesPonderees (cibles eligibles)', 0,
           (SELECT COUNT(*) FROM agg WHERE CibleEligible = 1 AND (ABS(num - SommeNotesPonderees) > 0.000001 OR den <> SommeCoefficients)), 1, 1
    UNION ALL SELECT N'QC04', N'Decision incoherente avec le seuil 12 (comparaison exacte)', 0,
           (SELECT COUNT(*) FROM agg WHERE CibleEligible = 1
              AND ((DecisionHistorique = N'Admis' AND num < 12 * den) OR (DecisionHistorique = N'Non admis' AND num >= 12 * den))), 1, 1
    UNION ALL SELECT N'QC05', N'Cible eligible alors qu''une note finale de module est NULL', 0,
           (SELECT COUNT(*) FROM agg WHERE CibleEligible = 1 AND nNull > 0), 1, 1
    UNION ALL SELECT N'QC06', N'Resultat historique non eligible alors que toutes les notes finales sont presentes', 0,
           (SELECT COUNT(*) FROM agg WHERE IsHistorique = 1 AND CibleEligible = 0 AND nNull = 0 AND nMod > 0), 1, 1
    UNION ALL SELECT N'QC07', N'Periode en cours avec decision, moyenne ou note d''examen', 0,
           (SELECT COUNT(*) FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey = r.PeriodeKey
             WHERE p.Statut = N'En_cours' AND (r.DecisionHistorique IS NOT NULL OR r.MoyenneSemestre IS NOT NULL OR r.IsHistorique = 1))
         + (SELECT COUNT(*) FROM dw.FactPerformanceModule f JOIN dw.DimPeriode p ON p.PeriodeKey = f.PeriodeKey
             WHERE p.Statut = N'En_cours' AND (f.NoteExamen IS NOT NULL OR f.NoteFinaleModule IS NOT NULL)), 1, 1
    UNION ALL SELECT N'QC08', N'IsHistorique incoherent avec le statut de periode', 0,
           (SELECT COUNT(*) FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey = r.PeriodeKey
             WHERE r.IsHistorique <> p.IsCloturee), 1, 1
    UNION ALL SELECT N'QC09', N'Coefficient de fait different du coefficient du module', 0,
           (SELECT COUNT(*) FROM dw.FactPerformanceModule f JOIN dw.DimModule m ON m.ModuleKey = f.ModuleKey
             WHERE f.Coefficient <> m.Coefficient), 1, 0
    UNION ALL SELECT N'QC10', N'Module hors filiere/semestre de l''inscription (plan d''etudes)', 0,
           (SELECT COUNT(*) FROM dw.FactPerformanceModule f
              JOIN dw.DimModule m ON m.ModuleKey = f.ModuleKey
              JOIN dw.DimFiliere fi ON fi.FiliereKey = f.FiliereKey
              JOIN dw.DimPeriode p ON p.PeriodeKey = f.PeriodeKey
             WHERE m.CodeFiliere <> fi.CodeFiliere OR m.CodeSemestre <> p.CodeSemestre), 1, 0
    UNION ALL SELECT N'QC11', N'Predictions sur une inscription absente de FactResultatSemestre', 0,
           (SELECT COUNT(*) FROM dw.FactPrediction x WHERE NOT EXISTS (SELECT 1 FROM dw.FactResultatSemestre r WHERE r.IDInscription = x.IDInscription)), 0, 1
    UNION ALL SELECT N'QC12', N'Predictions sur une periode cloturee (seule la periode en cours est predite)', 0,
           (SELECT COUNT(*) FROM dw.FactPrediction x JOIN dw.DimPeriode p ON p.PeriodeKey = x.PeriodeKey WHERE p.Statut <> N'En_cours'), 0, 0
    UNION ALL SELECT N'QC13', N'Lignes de rejet de lot inexistant ou lot SUCCESS sans controle', 0,
           (SELECT COUNT(*) FROM etl.BatchExecution b WHERE b.Status = N'SUCCESS'
              AND NOT EXISTS (SELECT 1 FROM etl.QualityControl q WHERE q.BatchID = b.BatchID)), 0, 0)
SELECT c.ControlCode, c.ControlName, c.Expected, c.Actual,
       CASE WHEN c.ControlCode = N'QC13' THEN CASE WHEN c.Actual = c.Expected THEN N'PASS' ELSE N'WARN' END
            WHEN (c.ControlCode IN (N'QC11', N'QC12') AND n.nPred = 0)
                 OR (c.ControlCode NOT IN (N'QC11', N'QC12') AND n.nPerf = 0 AND n.nRes = 0) THEN N'SKIPPED_EMPTY'
            WHEN c.Actual = c.Expected THEN N'PASS' ELSE N'FAIL' END AS Status
FROM chk c CROSS JOIN n
ORDER BY c.ControlCode;
GO

