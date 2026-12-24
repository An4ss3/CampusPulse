-- Lecture au grain inscription × module pour recalcul indépendant dans Java.
SELECT r.IDInscription, p.AnneeUniversitaire, p.CodeSemestre, f.CodeFiliere,
       m.CodeModule, p.Statut, r.NoteCC, r.NoteTP, r.NoteExamen, r.NoteFinaleModule,
       r.NbSeances, r.NbAbsences, r.QualiteAssiduite
FROM dw.FactPerformanceModule r
JOIN dw.DimPeriode p ON p.PeriodeKey = r.PeriodeKey
JOIN dw.DimFiliere f ON f.FiliereKey = r.FiliereKey
JOIN dw.DimModule m ON m.ModuleKey = r.ModuleKey
