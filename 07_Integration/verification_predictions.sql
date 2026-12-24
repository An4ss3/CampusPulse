-- CampusPulseDW - Verification de la reintegration des predictions S5 (lecture seule).
-- sqlcmd -S localhost -E -C -d CampusPulseDW -i 07_Integration\verification_predictions.sql
SET NOCOUNT ON;

-- Lots PREDICTIONS (cle de rejeu = SHA-256 de l'export, voir Message)
SELECT BatchID, Status, StartedAt, EndedAt, Message
FROM etl.BatchExecution WHERE BatchType = N'PREDICTIONS' ORDER BY BatchID;

-- Versions chargees
SELECT PredictionRunID, ModelName, ModelVersion, MIN(DatePrediction) AS DatePrediction, LoadBatchID, COUNT(*) AS Lignes
FROM dw.FactPrediction GROUP BY PredictionRunID, ModelName, ModelVersion, LoadBatchID ORDER BY MIN(DatePrediction);

-- Controles (0 attendu sauf mention)
SELECT 'Inscriptions S5 (240)' AS Controle, COUNT(*) AS Valeur
FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey = r.PeriodeKey WHERE p.Statut = N'En_cours'
UNION ALL SELECT 'Predictions courantes (240)', COUNT(*) FROM dw.vw_Predictions_Courantes
UNION ALL SELECT 'Inscriptions avec plusieurs predictions courantes', COUNT(*) - COUNT(DISTINCT IDInscription) FROM dw.vw_Predictions_Courantes
UNION ALL SELECT 'Inscriptions historiques predites', COUNT(*) FROM dw.FactPrediction x JOIN dw.DimPeriode p ON p.PeriodeKey = x.PeriodeKey WHERE p.IsCloturee = 1
UNION ALL SELECT 'Predictions orphelines', COUNT(*) FROM dw.FactPrediction x
    WHERE NOT EXISTS (SELECT 1 FROM dw.FactResultatSemestre r WHERE r.IDInscription = x.IDInscription
                      AND r.EtudiantKey = x.EtudiantKey AND r.FiliereKey = x.FiliereKey AND r.PeriodeKey = x.PeriodeKey)
UNION ALL SELECT 'Classes invalides', COUNT(*) FROM dw.FactPrediction WHERE ClassePredite NOT IN (N'Admis', N'Non admis')
UNION ALL SELECT 'Probabilites / scores invalides', COUNT(*) FROM dw.FactPrediction
    WHERE ProbabiliteAdmis NOT BETWEEN 0 AND 1 OR ScoreConfiance NOT BETWEEN 0 AND 1
       OR ABS(ScoreConfiance - CASE WHEN ClassePredite = N'Admis' THEN ProbabiliteAdmis ELSE 1 - ProbabiliteAdmis END) > 0.0000015
UNION ALL SELECT 'Moyennes predites NULL ou hors [0;20]', COUNT(*) FROM dw.FactPrediction WHERE MoyennePredite IS NULL OR MoyennePredite NOT BETWEEN 0 AND 20
UNION ALL SELECT 'Doublons de grain', COUNT(*) - COUNT(DISTINCT CONCAT(IDInscription, '|', ModelVersion, '|', PredictionRunID)) FROM dw.FactPrediction
UNION ALL SELECT 'Ecart vw_Predictions / FactPrediction', (SELECT COUNT(*) FROM dw.vw_Predictions) - (SELECT COUNT(*) FROM dw.FactPrediction);

-- Repartition des predictions courantes par filiere
SELECT CodeFiliere, COUNT(*) AS Predictions,
       SUM(CASE WHEN ClassePredite = N'Admis' THEN 1 ELSE 0 END) AS PreditsAdmis,
       SUM(CASE WHEN ClassePredite = N'Non admis' THEN 1 ELSE 0 END) AS PreditsNonAdmis,
       CAST(AVG(MoyennePredite) AS decimal(9,4)) AS MoyennePredite
FROM dw.vw_Predictions_Courantes GROUP BY CodeFiliere ORDER BY CodeFiliere;

-- Controles Pentaho du dernier lot PREDICTIONS SUCCESS
SELECT q.ControlCode, q.ExpectedValue, q.ActualValue, q.Status
FROM etl.QualityControl q
WHERE q.BatchID = (SELECT MAX(BatchID) FROM etl.BatchExecution WHERE BatchType = N'PREDICTIONS' AND Status = N'SUCCESS')
ORDER BY q.ControlCode;
