-- Exécuter dans CampusPulseDW après le pilote et après son rejeu.
SELECT b.BatchID, b.Status, b.SourceSetHash, l.FileSHA256, l.RowsRead,
       COUNT(f.SourceRowNumber) AS LignesStaging,
       COUNT(DISTINCT NULLIF(TRIM(f.CodeFiliere), N'')) AS CodesDistincts
FROM etl.BatchExecution AS b
LEFT JOIN etl.SourceFileLog AS l ON l.BatchID = b.BatchID AND l.SourceName = N'Filieres'
LEFT JOIN stg.Filieres AS f ON f.BatchID = b.BatchID
WHERE b.JobName = N'P3.1_TR_01_STG_Filieres'
GROUP BY b.BatchID, b.Status, b.SourceSetHash, l.FileSHA256, l.RowsRead
ORDER BY b.BatchID;
