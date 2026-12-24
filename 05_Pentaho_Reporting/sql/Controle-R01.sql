-- Lecture au grain de l'inscription pour recalcul indépendant dans Java.
SELECT r.IDInscription, p.AnneeUniversitaire, p.CodeSemestre, f.CodeFiliere,
       r.IsHistorique, r.CibleEligible, r.DecisionHistorique, r.MoyenneSemestre
FROM dw.FactResultatSemestre r
JOIN dw.DimPeriode p ON p.PeriodeKey = r.PeriodeKey
JOIN dw.DimFiliere f ON f.FiliereKey = r.FiliereKey
