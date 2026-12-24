-- Rapprochement en lecture seule avec les mesures de CampusPulse.pbip.
SET NOCOUNT ON;

-- Contrôles de volume du jeu académique de référence.
WITH Mesures AS (
    SELECT COUNT(DISTINCT EtudiantKey) AS Etudiants, COUNT(*) AS Inscriptions,
           COUNT(CASE WHEN IsHistorique = 1 THEN 1 END) AS Historiques,
           COUNT(CASE WHEN IsHistorique = 1 AND CibleEligible = 1 THEN 1 END) AS Calculables,
           COUNT(CASE WHEN IsHistorique = 1 AND CibleEligible = 0 THEN 1 END) AS NonCalculables,
           COUNT(CASE WHEN IsHistorique = 1 AND CibleEligible = 1 AND DecisionHistorique = N'Admis' THEN 1 END) AS Admis,
           COUNT(CASE WHEN IsHistorique = 1 AND CibleEligible = 1 AND DecisionHistorique = N'Non admis' THEN 1 END) AS NonAdmis,
           COUNT(CASE WHEN p.CodePeriode = N'P2627S5' THEN 1 END) AS InscriptionsS5
    FROM dw.FactResultatSemestre AS r
    JOIN dw.DimPeriode AS p ON p.PeriodeKey = r.PeriodeKey
), Observations AS (
    SELECT COUNT(*) AS ObservationsModule
    FROM dw.FactPerformanceModule
)
SELECT k.Indicateur, k.Attendu, k.Observe,
       CASE WHEN k.Attendu = k.Observe THEN 'PASS' ELSE 'FAIL' END AS Statut
INTO #Rapprochement
FROM Mesures AS r CROSS JOIN Observations AS o
CROSS APPLY (VALUES
    (N'Étudiants distincts inscrits', 240, r.Etudiants),
    (N'Inscriptions', 1200, r.Inscriptions),
    (N'Inscriptions historiques', 960, r.Historiques),
    (N'Résultats calculables', 935, r.Calculables),
    (N'Résultats historiques non calculables', 25, r.NonCalculables),
    (N'Admis historiques', 358, r.Admis),
    (N'Non admis historiques', 577, r.NonAdmis),
    (N'Observations inscription-module', 4800, o.ObservationsModule),
    (N'Inscriptions S5', 240, r.InscriptionsS5)
) AS k(Indicateur, Attendu, Observe);

SELECT Indicateur, Attendu, Observe, Statut FROM #Rapprochement;

-- Les NULL restent exclus de la moyenne. Le total rapporte des effectifs.
SELECT p.AnneeUniversitaire, p.CodeSemestre, fi.NomFiliere,
       COUNT(DISTINCT r.EtudiantKey) AS Etudiants, COUNT(*) AS Inscriptions,
       COUNT(CASE WHEN r.IsHistorique = 1 THEN 1 END) AS Historiques,
       COUNT(CASE WHEN r.IsHistorique = 1 AND r.CibleEligible = 1 THEN 1 END) AS Calculables,
       COUNT(CASE WHEN r.IsHistorique = 1 AND r.CibleEligible = 0 THEN 1 END) AS NonCalculables,
       COUNT(CASE WHEN r.IsHistorique = 1 AND r.CibleEligible = 1 AND r.DecisionHistorique = N'Admis' THEN 1 END) AS Admis,
       COUNT(CASE WHEN r.IsHistorique = 1 AND r.CibleEligible = 1 AND r.DecisionHistorique = N'Non admis' THEN 1 END) AS NonAdmis,
       1.0 * COUNT(CASE WHEN r.IsHistorique = 1 AND r.CibleEligible = 1 AND r.DecisionHistorique = N'Admis' THEN 1 END)
           / NULLIF(COUNT(CASE WHEN r.IsHistorique = 1 AND r.CibleEligible = 1 THEN 1 END), 0) AS TauxReussite,
       1.0 * COUNT(CASE WHEN r.IsHistorique = 1 AND r.CibleEligible = 1 AND r.DecisionHistorique = N'Non admis' THEN 1 END)
           / NULLIF(COUNT(CASE WHEN r.IsHistorique = 1 AND r.CibleEligible = 1 THEN 1 END), 0) AS TauxEchec,
       AVG(CASE WHEN r.IsHistorique = 1 AND r.CibleEligible = 1 THEN r.MoyenneSemestre END) AS MoyenneSemestre
FROM dw.FactResultatSemestre AS r
JOIN dw.DimPeriode AS p ON p.PeriodeKey = r.PeriodeKey
JOIN dw.DimFiliere AS fi ON fi.FiliereKey = r.FiliereKey
GROUP BY GROUPING SETS ((), (p.AnneeUniversitaire, p.CodeSemestre), (fi.NomFiliere),
                        (p.AnneeUniversitaire, p.CodeSemestre, fi.NomFiliere))
ORDER BY p.AnneeUniversitaire, p.CodeSemestre, fi.NomFiliere;

-- La vue expose les observations module et leurs qualifications ETL.
SELECT p.AnneeUniversitaire, p.CodeSemestre, p.NomFiliere, p.CodeModule,
       COUNT(*) AS ObservationsModule, COUNT(DISTINCT p.CodeModule) AS NombreModules,
       AVG(p.NoteCC) AS MoyenneCC, AVG(p.NoteTP) AS MoyenneTP,
       AVG(p.NoteExamen) AS MoyenneExamen, AVG(p.NoteFinaleModule) AS MoyenneFinaleModule,
       SUM(CASE WHEN p.QualiteAssiduite = 'OK' THEN CONVERT(bigint, p.NbAbsences) END) AS TotalAbsences,
       SUM(CASE WHEN p.QualiteAssiduite = 'OK' THEN CONVERT(bigint, p.NbSeances) END) AS SeancesEligibles,
       1.0 * SUM(CASE WHEN p.QualiteAssiduite = 'OK' THEN CONVERT(bigint, p.NbAbsences) END)
           / NULLIF(SUM(CASE WHEN p.QualiteAssiduite = 'OK' THEN CONVERT(bigint, p.NbSeances) END), 0) AS TauxAbsenteisme,
       1.0 * SUM(CASE WHEN p.QualiteAssiduite = 'OK' AND p.NoteFinaleModule IS NOT NULL
                      THEN CONVERT(bigint, p.NbAbsences) END)
           / NULLIF(SUM(CASE WHEN p.QualiteAssiduite = 'OK' AND p.NoteFinaleModule IS NOT NULL
                            THEN CONVERT(bigint, p.NbSeances) END), 0) AS AbsenteismeNotesFinales,
       AVG(CASE WHEN p.QualiteAssiduite = 'OK' THEN p.NoteFinaleModule END) AS NoteFinaleAssiduiteValide
FROM dw.vw_PerformanceModule AS p
GROUP BY GROUPING SETS ((), (p.NomFiliere), (p.AnneeUniversitaire, p.CodeSemestre, p.NomFiliere, p.CodeModule))
ORDER BY p.AnneeUniversitaire, p.CodeSemestre, p.NomFiliere, p.CodeModule;

-- La population S5 est conforme au filtre de page, même sans prédiction chargée.
SELECT NomFiliere, COUNT(*) AS PredictionsCourantes,
       COUNT(CASE WHEN ClassePredite = N'Admis' THEN 1 END) AS AdmisPredits,
       COUNT(CASE WHEN ClassePredite = N'Non admis' THEN 1 END) AS NonAdmisPredits,
       1.0 * COUNT(CASE WHEN ClassePredite = N'Admis' THEN 1 END) / NULLIF(COUNT(*), 0) AS TauxReussitePrevisionnel,
       AVG(MoyennePredite) AS MoyenneFinalePredite, COUNT(MoyennePredite) AS EstimationsNumeriques
FROM dw.vw_Predictions_Courantes
WHERE CodePeriode = N'P2627S5'
GROUP BY GROUPING SETS ((), (NomFiliere))
ORDER BY NomFiliere;

WITH Distribution AS (
    SELECT NomFiliere,
           CASE WHEN MoyennePredite = 20 THEN 9 ELSE CONVERT(int, FLOOR(MoyennePredite / 2)) END AS Tranche
    FROM dw.vw_Predictions_Courantes
    WHERE CodePeriode = N'P2627S5' AND MoyennePredite IS NOT NULL
)
SELECT NomFiliere, CONCAT(N'[', 2 * Tranche, N' ; ', 2 * Tranche + 2,
                          CASE WHEN Tranche = 9 THEN N']' ELSE N'[' END) AS Intervalle,
       COUNT(*) AS EstimationsNumeriques
FROM Distribution
GROUP BY GROUPING SETS ((Tranche), (NomFiliere, Tranche))
ORDER BY NomFiliere, Tranche;

SELECT COUNT(*) AS InscriptionsS5,
       COUNT(p.PredictionKey) AS InscriptionsS5AvecPredictionCourante,
       COUNT(*) - COUNT(p.PredictionKey) AS CouvertureS5Restante
FROM dw.FactResultatSemestre AS r
JOIN dw.DimPeriode AS d ON d.PeriodeKey = r.PeriodeKey
LEFT JOIN dw.vw_Predictions_Courantes AS p ON p.IDInscription = r.IDInscription AND p.CodePeriode = N'P2627S5'
WHERE d.CodePeriode = N'P2627S5';

IF EXISTS (SELECT IDInscription FROM dw.vw_Predictions_Courantes GROUP BY IDInscription HAVING COUNT(*) > 1)
    THROW 51000, 'Plusieurs predictions courantes pour une inscription.', 1;

IF EXISTS (SELECT 1 FROM #Rapprochement WHERE Statut = 'FAIL')
    THROW 51001, 'Ecart avec les volumes de reference CampusPulse.', 1;

DROP TABLE #Rapprochement;
