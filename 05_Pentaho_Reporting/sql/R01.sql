-- Une ligne source par inscription. Les périmètres sont agrégés séparément.
WITH SourceRapport AS (
    SELECT v.IDInscription, v.AnneeUniversitaire, v.CodeSemestre,
           v.CodeFiliere, v.NomFiliere,
           CASE WHEN v.IsHistorique = 1 AND v.CibleEligible = 1
                     AND v.CodeSemestre <> 'S5' AND v.MoyenneSemestre IS NOT NULL
                THEN v.DecisionHistorique END AS Decision,
           CASE WHEN v.IsHistorique = 1 AND v.CibleEligible = 1
                     AND v.CodeSemestre <> 'S5' AND v.DecisionHistorique IS NOT NULL
                THEN v.MoyenneSemestre END AS Moyenne
    FROM dw.vw_ResultatSemestre v
    CROSS JOIN (VALUES (
        CAST(${ANNEE} AS NVARCHAR(40)), CAST(${SEMESTRE} AS NVARCHAR(40)),
        CAST(${FILIERE} AS NVARCHAR(40))
    )) p(Annee, Semestre, Filiere)
    WHERE (p.Annee = '*' OR v.AnneeUniversitaire = p.Annee)
      AND (p.Semestre = '*' OR v.CodeSemestre = p.Semestre)
      AND (p.Filiere = '*' OR v.CodeFiliere = p.Filiere)
),
Perimetres AS (
    SELECT n.Niveau, IDInscription, Decision, Moyenne,
           CASE WHEN n.Niveau < 3 THEN AnneeUniversitaire END AS AnneeUniversitaire,
           CASE WHEN n.Niveau < 2 THEN CodeSemestre END AS CodeSemestre,
           CASE WHEN n.Niveau = 0 THEN CodeFiliere END AS CodeFiliere,
           CASE WHEN n.Niveau = 0 THEN NomFiliere END AS NomFiliere
    FROM SourceRapport
    CROSS JOIN (VALUES (0), (1), (2), (3)) n(Niveau)
),
Indicateurs AS (
    SELECT Niveau, AnneeUniversitaire, CodeSemestre, CodeFiliere, NomFiliere,
           COUNT(DISTINCT IDInscription) AS Inscrits,
           COUNT(Decision) AS Calculables,
           COUNT(CASE WHEN Decision = 'Admis' THEN 1 END) AS Admis,
           COUNT(CASE WHEN Decision = 'Non admis' THEN 1 END) AS NonAdmis,
           AVG(CAST(Moyenne AS DECIMAL(18,8))) AS MoyenneGenerale,
           MIN(Moyenne) AS MoyenneMin, MAX(Moyenne) AS MoyenneMax
    FROM Perimetres
    GROUP BY Niveau, AnneeUniversitaire, CodeSemestre, CodeFiliere, NomFiliere
)
SELECT Niveau AS "Niveau", AnneeUniversitaire AS "AnneeUniversitaire",
       CodeSemestre AS "CodeSemestre", CodeFiliere AS "CodeFiliere",
       CASE Niveau WHEN 0 THEN NomFiliere
                   WHEN 1 THEN N'Sous-total semestre'
                   WHEN 2 THEN N'Sous-total année'
                   ELSE N'Synthèse générale' END AS "Libelle",
       Inscrits AS "Inscrits", Calculables AS "Calculables", Admis AS "Admis", NonAdmis AS "NonAdmis",
       CAST(Admis AS DECIMAL(18,8)) / NULLIF(Calculables, 0) AS "TauxReussite",
       MoyenneGenerale AS "MoyenneGenerale", MoyenneMin AS "MoyenneMin", MoyenneMax AS "MoyenneMax",
       CASE WHEN Niveau = 0 AND Calculables > 0 THEN CodeFiliere END AS "CategorieGraphique"
FROM Indicateurs
ORDER BY CASE WHEN AnneeUniversitaire IS NULL THEN 1 ELSE 0 END, AnneeUniversitaire,
         CASE WHEN CodeSemestre IS NULL THEN 1 ELSE 0 END, CodeSemestre,
         Niveau, CodeFiliere
