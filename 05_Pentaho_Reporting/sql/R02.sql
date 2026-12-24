-- Les séances valides restent visibles même si les absences sont manquantes.
-- La base du taux ne retient que les couples séances / absences valides.
WITH SourceRapport AS (
    SELECT v.IDInscription, v.AnneeUniversitaire, v.CodeSemestre, v.CodeFiliere,
           v.NomFiliere, v.CodeModule, v.LibelleModule, v.NoteCC, v.NoteTP,
           CASE WHEN v.Statut = 'Cloturee' AND v.CodeSemestre <> 'S5'
                THEN v.NoteExamen END AS NoteExamen,
           CASE WHEN v.Statut = 'Cloturee' AND v.CodeSemestre <> 'S5'
                THEN v.NoteFinaleModule END AS NoteFinale,
           CASE WHEN v.NbSeances > 0 THEN CAST(v.NbSeances AS BIGINT) END AS Seances,
           CASE WHEN v.QualiteAssiduite = 'OK' AND v.NbSeances > 0
                     AND v.NbAbsences BETWEEN 0 AND v.NbSeances
                THEN CAST(v.NbSeances AS BIGINT) END AS SeancesAppariees,
           CASE WHEN v.QualiteAssiduite = 'OK' AND v.NbSeances > 0
                     AND v.NbAbsences BETWEEN 0 AND v.NbSeances
                THEN CAST(v.NbAbsences AS BIGINT) END AS Absences
    FROM dw.vw_PerformanceModule v
    CROSS JOIN (VALUES (
        CAST(${ANNEE} AS NVARCHAR(40)), CAST(${SEMESTRE} AS NVARCHAR(40)),
        CAST(${FILIERE} AS NVARCHAR(40))
    )) p(Annee, Semestre, Filiere)
    WHERE (p.Annee = '*' OR v.AnneeUniversitaire = p.Annee)
      AND (p.Semestre = '*' OR v.CodeSemestre = p.Semestre)
      AND (p.Filiere = '*' OR v.CodeFiliere = p.Filiere)
),
Perimetres AS (
    SELECT n.Niveau, IDInscription, NoteCC, NoteTP, NoteExamen, NoteFinale,
           Seances, SeancesAppariees, Absences,
           CASE WHEN n.Niveau < 3 THEN AnneeUniversitaire END AS AnneeUniversitaire,
           CASE WHEN n.Niveau < 3 THEN CodeSemestre END AS CodeSemestre,
           CASE WHEN n.Niveau < 2 THEN CodeFiliere END AS CodeFiliere,
           CASE WHEN n.Niveau < 2 THEN NomFiliere END AS NomFiliere,
           CASE WHEN n.Niveau = 0 THEN CodeModule END AS CodeModule,
           CASE WHEN n.Niveau = 0 THEN LibelleModule END AS LibelleModule
    FROM SourceRapport
    CROSS JOIN (VALUES (0), (1), (2), (3)) n(Niveau)
),
Indicateurs AS (
    SELECT Niveau, AnneeUniversitaire, CodeSemestre, CodeFiliere, NomFiliere,
           CodeModule, LibelleModule,
           COUNT(DISTINCT IDInscription) AS Effectif,
           AVG(CAST(NoteCC AS DECIMAL(18,8))) AS MoyenneCC,
           AVG(CAST(NoteTP AS DECIMAL(18,8))) AS MoyenneTP,
           AVG(CAST(NoteExamen AS DECIMAL(18,8))) AS MoyenneExamen,
           AVG(CAST(NoteFinale AS DECIMAL(18,8))) AS MoyenneFinale,
           SUM(Seances) AS TotalSeances, SUM(Absences) AS TotalAbsences,
           SUM(SeancesAppariees) AS SeancesTaux,
           CAST(SUM(Absences) AS DECIMAL(24,8)) / NULLIF(SUM(SeancesAppariees), 0) AS TauxAbsenteisme
    FROM Perimetres
    GROUP BY Niveau, AnneeUniversitaire, CodeSemestre, CodeFiliere, NomFiliere,
             CodeModule, LibelleModule
)
SELECT Niveau AS "Niveau", AnneeUniversitaire AS "AnneeUniversitaire",
       CodeSemestre AS "CodeSemestre", CodeFiliere AS "CodeFiliere",
       NomFiliere AS "NomFiliere", CodeModule AS "CodeModule",
       CASE Niveau WHEN 0 THEN LibelleModule
                   WHEN 1 THEN N'Sous-total filière'
                   WHEN 2 THEN N'Sous-total semestre'
                   ELSE N'Total général' END AS "Libelle",
       Effectif AS "Effectif", MoyenneCC AS "MoyenneCC", MoyenneTP AS "MoyenneTP",
       MoyenneExamen AS "MoyenneExamen", MoyenneFinale AS "MoyenneFinale",
       TotalSeances AS "TotalSeances", TotalAbsences AS "TotalAbsences",
       SeancesTaux AS "SeancesTaux", TauxAbsenteisme AS "TauxAbsenteisme",
       CASE WHEN Niveau = 0 AND MoyenneFinale < 12 THEN 1 ELSE 0 END AS "AlerteNote",
       CASE WHEN Niveau = 0 AND TauxAbsenteisme >= 0.20 THEN 1 ELSE 0 END AS "AlerteAbsence",
       CASE WHEN Niveau = 0 AND TauxAbsenteisme IS NOT NULL THEN CodeModule END AS "CategorieGraphique"
FROM Indicateurs
ORDER BY CASE WHEN AnneeUniversitaire IS NULL THEN 1 ELSE 0 END, AnneeUniversitaire,
         CodeSemestre, CASE WHEN CodeFiliere IS NULL THEN 1 ELSE 0 END, CodeFiliere,
         Niveau, CodeModule
