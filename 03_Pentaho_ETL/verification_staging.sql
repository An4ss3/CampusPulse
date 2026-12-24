-- CampusPulseDW. Renseigner @batch pour contrôler un lot précis.
-- NULL sélectionne le dernier lot complet réussi. Le pilote est exclu.
DECLARE @batch int = NULL;
IF @batch IS NULL
    SELECT @batch=MAX(BatchID) FROM etl.BatchExecution
    WHERE JobName=N'P3.2_STAGING_COMPLET' AND Status=N'SUCCESS';
IF NOT EXISTS (SELECT 1 FROM etl.BatchExecution WHERE BatchID=@batch AND JobName=N'P3.2_STAGING_COMPLET')
    THROW 51013, 'Select a full staging batch.', 1;

SELECT BatchID,Status,SourceSetHash,Message,StartedAt,EndedAt
FROM etl.BatchExecution WHERE BatchID=@batch;

WITH raw (Ord,Actual,FirstRow,LastRow,CorrectFileRows) AS (
        SELECT 1, COUNT(*), MIN(SourceRowNumber), MAX(SourceRowNumber),
               COUNT(CASE WHEN SourceFile = '01_Filieres.xlsx' THEN 1 END)
        FROM stg.Filieres WHERE BatchID=@batch
        UNION ALL
        SELECT 2, COUNT(*), MIN(SourceRowNumber), MAX(SourceRowNumber),
               COUNT(CASE WHEN SourceFile = '02_Etudiants.xlsx' THEN 1 END)
        FROM stg.Etudiants WHERE BatchID=@batch
        UNION ALL
        SELECT 3, COUNT(*), MIN(SourceRowNumber), MAX(SourceRowNumber),
               COUNT(CASE WHEN SourceFile = '03_Modules.xlsx' THEN 1 END)
        FROM stg.Modules WHERE BatchID=@batch
        UNION ALL
        SELECT 4, COUNT(*), MIN(SourceRowNumber), MAX(SourceRowNumber),
               COUNT(CASE WHEN SourceFile = '04_Periodes.xlsx' THEN 1 END)
        FROM stg.Periodes WHERE BatchID=@batch
        UNION ALL
        SELECT 5, COUNT(*), MIN(SourceRowNumber), MAX(SourceRowNumber),
               COUNT(CASE WHEN SourceFile = '05_Inscriptions.xlsx' THEN 1 END)
        FROM stg.Inscriptions WHERE BatchID=@batch
        UNION ALL
        SELECT 6, COUNT(*), MIN(SourceRowNumber), MAX(SourceRowNumber),
               COUNT(CASE WHEN SourceFile = '06_Notes_CC_TP.xlsx' THEN 1 END)
        FROM stg.Notes_CC_TP WHERE BatchID=@batch
        UNION ALL
        SELECT 7, COUNT(*), MIN(SourceRowNumber), MAX(SourceRowNumber),
               COUNT(CASE WHEN SourceFile = '07_Assiduite.xlsx' THEN 1 END)
        FROM stg.Assiduite WHERE BatchID=@batch
        UNION ALL
        SELECT 8, COUNT(*), MIN(SourceRowNumber), MAX(SourceRowNumber),
               COUNT(CASE WHEN SourceFile = '08_Examens_Finaux.xlsx' THEN 1 END)
        FROM stg.Examens_Finaux WHERE BatchID=@batch
), sources AS (
    SELECT * FROM (VALUES
      (1, 'Filieres', '01_Filieres.xlsx', 4),
      (2, 'Etudiants', '02_Etudiants.xlsx', 240),
      (3, 'Modules', '03_Modules.xlsx', 80),
      (4, 'Periodes', '04_Periodes.xlsx', 5),
      (5, 'Inscriptions', '05_Inscriptions.xlsx', 1206),
      (6, 'Notes_CC_TP', '06_Notes_CC_TP.xlsx', 4805),
      (7, 'Assiduite', '07_Assiduite.xlsx', 4803),
      (8, 'Examens_Finaux', '08_Examens_Finaux.xlsx', 3842)
    ) s(Ord,SourceName,FileName,ExpectedRows)
)
SELECT @batch AS BatchID,s.SourceName,s.ExpectedRows,a.Actual,a.FirstRow,a.LastRow,
       l.SourceFile,l.FileSHA256,l.RowsRead,
       CASE WHEN a.Actual=s.ExpectedRows AND a.FirstRow=2 AND a.LastRow=s.ExpectedRows+1
                 AND a.CorrectFileRows=s.ExpectedRows AND l.SourceFile=s.FileName
                 AND l.RowsRead=s.ExpectedRows AND LEN(l.FileSHA256)=64
                 AND l.FileSHA256 COLLATE Latin1_General_100_BIN2 NOT LIKE '%[^0-9a-f]%'
            THEN 'PASS' ELSE 'FAIL' END AS Status
FROM sources s
JOIN raw a ON a.Ord=s.Ord
LEFT JOIN etl.SourceFileLog l ON l.BatchID=@batch AND l.SourceName=s.SourceName
ORDER BY s.Ord;

SELECT @batch AS BatchID, c.Code, c.TargetTable, c.Expected, c.Actual,
       CASE WHEN c.Expected=c.Actual THEN 'PASS' ELSE 'FAIL' END AS ActualStatus,
       q.Status AS RecordedStatus
FROM (VALUES
    ('DUP_Inscriptions', 'stg.Inscriptions', 4, (SELECT COUNT(*)-COUNT(DISTINCT IDInscription) FROM stg.Inscriptions WHERE BatchID=@batch)),
    ('DUP_Notes_CC_TP', 'stg.Notes_CC_TP', 4, (SELECT COUNT(*)-COUNT(DISTINCT IDNote) FROM stg.Notes_CC_TP WHERE BatchID=@batch)),
    ('DUP_Assiduite', 'stg.Assiduite', 3, (SELECT COUNT(*)-COUNT(DISTINCT IDAssiduite) FROM stg.Assiduite WHERE BatchID=@batch)),
    ('DUP_Examens_Finaux', 'stg.Examens_Finaux', 2, (SELECT COUNT(*)-COUNT(DISTINCT IDExamen) FROM stg.Examens_Finaux WHERE BatchID=@batch)),
    ('REF_ETUDIANT_INCONNU', 'stg.Inscriptions', 2, (SELECT COUNT(*) FROM stg.Inscriptions i WHERE i.BatchID=@batch AND NOT EXISTS (SELECT 1 FROM stg.Etudiants e WHERE e.BatchID=@batch AND e.CodeEtudiant=i.CodeEtudiant))),
    ('REF_ETUDIANT_NOTE', 'stg.Notes_CC_TP', 1, (SELECT COUNT(*) FROM stg.Notes_CC_TP n WHERE n.BatchID=@batch AND EXISTS (SELECT 1 FROM stg.Inscriptions i WHERE i.BatchID=@batch AND i.IDInscription=n.IDInscription AND NOT EXISTS (SELECT 1 FROM stg.Etudiants e WHERE e.BatchID=@batch AND e.CodeEtudiant=i.CodeEtudiant)))),
    ('ABS_NoteCC', 'stg.Notes_CC_TP', 0, (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@batch AND NoteCC=N'ABS')),
    ('NULL_NoteCC', 'stg.Notes_CC_TP', 9, (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@batch AND NoteCC IS NULL)),
    ('HORS_BAREME_NoteCC', 'stg.Notes_CC_TP', 3, (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@batch AND (TRY_CONVERT(decimal(18,6),NoteCC)<0 OR TRY_CONVERT(decimal(18,6),NoteCC)>20))),
    ('NON_NUMERIQUE_NoteCC', 'stg.Notes_CC_TP', 0, (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@batch AND NoteCC<>N'ABS' AND TRY_CONVERT(decimal(18,6),NoteCC) IS NULL)),
    ('ABS_NoteTP', 'stg.Notes_CC_TP', 6, (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@batch AND NoteTP=N'ABS')),
    ('NULL_NoteTP', 'stg.Notes_CC_TP', 0, (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@batch AND NoteTP IS NULL)),
    ('HORS_BAREME_NoteTP', 'stg.Notes_CC_TP', 2, (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@batch AND (TRY_CONVERT(decimal(18,6),NoteTP)<0 OR TRY_CONVERT(decimal(18,6),NoteTP)>20))),
    ('NON_NUMERIQUE_NoteTP', 'stg.Notes_CC_TP', 0, (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@batch AND NoteTP<>N'ABS' AND TRY_CONVERT(decimal(18,6),NoteTP) IS NULL)),
    ('ABS_NoteExamen', 'stg.Examens_Finaux', 3, (SELECT COUNT(*) FROM stg.Examens_Finaux WHERE BatchID=@batch AND NoteExamen=N'ABS')),
    ('NULL_NoteExamen', 'stg.Examens_Finaux', 2, (SELECT COUNT(*) FROM stg.Examens_Finaux WHERE BatchID=@batch AND NoteExamen IS NULL)),
    ('HORS_BAREME_NoteExamen', 'stg.Examens_Finaux', 2, (SELECT COUNT(*) FROM stg.Examens_Finaux WHERE BatchID=@batch AND (TRY_CONVERT(decimal(18,6),NoteExamen)<0 OR TRY_CONVERT(decimal(18,6),NoteExamen)>20))),
    ('NON_NUMERIQUE_NoteExamen', 'stg.Examens_Finaux', 0, (SELECT COUNT(*) FROM stg.Examens_Finaux WHERE BatchID=@batch AND NoteExamen<>N'ABS' AND TRY_CONVERT(decimal(18,6),NoteExamen) IS NULL)),
    ('NULL_NbAbsences', 'stg.Assiduite', 3, (SELECT COUNT(*) FROM stg.Assiduite WHERE BatchID=@batch AND NbAbsences IS NULL)),
    ('ABSENCES_NEGATIVES', 'stg.Assiduite', 2, (SELECT COUNT(*) FROM stg.Assiduite WHERE BatchID=@batch AND TRY_CONVERT(int,NbAbsences)<0)),
    ('ABSENCES_SUP_SEANCES', 'stg.Assiduite', 4, (SELECT COUNT(*) FROM stg.Assiduite WHERE BatchID=@batch AND TRY_CONVERT(int,NbAbsences)>TRY_CONVERT(int,NbSeances))),
    ('FORMAT_DateEntree', 'stg.Etudiants', 0, (SELECT COUNT(*) FROM stg.Etudiants WHERE BatchID=@batch AND (TRY_CONVERT(date,DateEntree,23) IS NULL OR DateEntree<>CONVERT(char(10),TRY_CONVERT(date,DateEntree,23),23)))),
    ('FORMAT_DateDebut', 'stg.Periodes', 0, (SELECT COUNT(*) FROM stg.Periodes WHERE BatchID=@batch AND (TRY_CONVERT(date,DateDebut,23) IS NULL OR DateDebut<>CONVERT(char(10),TRY_CONVERT(date,DateDebut,23),23)))),
    ('FORMAT_DateFin', 'stg.Periodes', 0, (SELECT COUNT(*) FROM stg.Periodes WHERE BatchID=@batch AND (TRY_CONVERT(date,DateFin,23) IS NULL OR DateFin<>CONVERT(char(10),TRY_CONVERT(date,DateFin,23),23)))),
    ('FORMAT_DateInscription', 'stg.Inscriptions', 0, (SELECT COUNT(*) FROM stg.Inscriptions WHERE BatchID=@batch AND (TRY_CONVERT(date,DateInscription,23) IS NULL OR DateInscription<>CONVERT(char(10),TRY_CONVERT(date,DateInscription,23),23)))),
    ('FORMAT_DateSaisie', 'stg.Notes_CC_TP', 0, (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@batch AND (TRY_CONVERT(date,DateSaisie,23) IS NULL OR DateSaisie<>CONVERT(char(10),TRY_CONVERT(date,DateSaisie,23),23)))),
    ('FORMAT_DateMAJ', 'stg.Assiduite', 0, (SELECT COUNT(*) FROM stg.Assiduite WHERE BatchID=@batch AND (TRY_CONVERT(date,DateMAJ,23) IS NULL OR DateMAJ<>CONVERT(char(10),TRY_CONVERT(date,DateMAJ,23),23)))),
    ('FORMAT_DateExamen', 'stg.Examens_Finaux', 0, (SELECT COUNT(*) FROM stg.Examens_Finaux WHERE BatchID=@batch AND (TRY_CONVERT(date,DateExamen,23) IS NULL OR DateExamen<>CONVERT(char(10),TRY_CONVERT(date,DateExamen,23),23))))
) c(Code,TargetTable,Expected,Actual)
LEFT JOIN etl.QualityControl q ON q.BatchID=@batch AND q.ControlCode=c.Code
ORDER BY c.Code;

