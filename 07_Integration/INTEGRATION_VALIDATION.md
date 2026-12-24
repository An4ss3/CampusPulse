# INTEGRATION_VALIDATION - Prédictions S5 dans dw.FactPrediction

Généré par `07_Integration/validation/run_integration_validation.py` le 2026-12-23T22:35:47 (étiquette `livraison`), à partir de SQL Server, de l'export CSV et des sorties du pipeline ML.

- Export : `06_DataMining\predictions\sql\predictions_s5.csv` (SHA-256 `f54c5457234f0073b931f9a6687d7baf56d313bfd497553426c12f4c1d66fe7a`), RunID `20261223T193019Z-f398d9d1f314`, version de modèle `1.0.0`.
- Lot PREDICTIONS chargé : **10** ; statut du lot dans le dernier journal Kitchen : SKIPPED.
- dw.FactPrediction : 240 lignes ; prédictions courantes : 240 ; classes : {'Admis': 124, 'Non admis': 116}.
- Résultat : **22 PASS, 0 FAIL, 0 non exécutés**.

## Lots PREDICTIONS

| BatchID | Statut | Message |
|---|---|---|
| 10 | SUCCESS | CSV_SHA256=f54c5457234f0073b931f9a6687d7baf56d313bfd497553426c12f4c1d66fe7a; FICHIER=predictions_s5.csv; DW_BATCH_ID=9; HISTO_CHECKSUM=1849410373/1643846767; lignes=240; controles=15; echecs=0; predictions chargees |
| 11 | FAILED | CSV_SHA256=d635e779aa8c9b6535e7e9834613bac81399368b6be117060d66c044d2388473; FICHIER=predictions_s5_corrompu.csv; DW_BATCH_ID=9; HISTO_CHECKSUM=1849410373/1643846767; lignes=0; controles=0; echecs=0; ECHEC: echec du char |

## Contrôles automatiques

| Code | Famille | Contrôle | Attendu | Réel | Statut |
|---|---|---|---|---|---|
| I01 | S5 | Inscriptions S5 valides dans le DW (sans resultat final) | 240 | 240 | PASS |
| I02 | Predictions | Predictions courantes | 240 | 240 | PASS |
| I03 | Predictions | Une prediction courante par inscription | 0 | 0 | PASS |
| I04 | Predictions | Inscriptions historiques predites | 0 | 0 | PASS |
| I05 | Predictions | Predictions orphelines (inscription, etudiant, filiere ou periode) | 0 | 0 | PASS |
| I06 | Predictions | Classes invalides | 0 | 0 | PASS |
| I07 | Predictions | Probabilites ou scores invalides (NULL, hors [0;1], score != P(classe)) | 0 | 0 | PASS |
| I08 | Predictions | Moyennes predites NULL ou hors [0;20] | 0 | 0 | PASS |
| I09 | CSV-DW | Correspondance CSV / DW ligne a ligne (240 lignes, toutes colonnes) | 240/0 | 240/0 | PASS |
| I10 | CSV-DW | Classes et versions identiques (CSV, DW, resultats.json) | {'Admis': 124, 'Non admis': 116} 1.0.0 | {'Admis': 124, 'Non admis': 116} [('RandomForestClassifier+Ridge', '1. | PASS |
| I11 | Vues | vw_Predictions = FactPrediction ; vw_Predictions_Courantes = plus recente par inscription ; courantes = export charge | True | True | PASS |
| I12 | Historique | Resultats historiques et dimensions inchanges depuis la validation B1 (checksums) | True | True | PASS |
| I13 | Rejeu | Rejeu du meme export : lot SKIPPED, FactPrediction identique (lignes, checksum), aucun nouveau lot | True | True | PASS |
| I14 | Rejeu | Un seul lot PREDICTIONS SUCCESS pour cet export ; aucun doublon de grain | 1/0 | 1/0 | PASS |
| I15 | Rejeu | Versions legitimes conservees : cle UNIQUE (IDInscription, ModelVersion, PredictionRunID) | ['IDInscription', 'ModelVersion', 'PredictionRunID'] | ['IDInscription', 'ModelVersion', 'PredictionRunID'] | PASS |
| I16 | Pentaho | Controles Pentaho PR01-PR15 du lot 10 tous PASS | 15 | 15 | PASS |
| I17 | Pentaho | Export corrompu refuse en bloc (tout ou rien), rejets traces, aucune ligne chargee | True | True | PASS |
| I18 | ML | Controle independant du CSV (probabilites, classes et moyennes recalculees par les modeles) | True | True | PASS |
| I19 | ML | Rapprochement DW / simulation locale avant entrainement | conforme, 0 ecart | conforme, 0 ecart | PASS |
| I20 | Non-regression | Suite B1 (run_validation.py) sans echec | 0 FAIL | 55 PASS / 0 FAIL / 0 non executes | PASS |
| I21 | Non-regression | Tests pytest du projet (audit, schema SQL, data mining) | 0 failed | 57 passed, 1 skipped in 14.18s | PASS |
| I22 | Rapports | Rapports Pentaho R01/R02 sur le DW reel (05_Pentaho_Reporting\exports\20261223-195233-855) | 0 FAIL | 16 PASS / 0 FAIL | PASS |

## Contrôles Pentaho (etl.QualityControl, lot 10)

| Code | Attendu | Réel | Statut |
|---|---|---|---|
| PR01_LIGNES_LOT | 240 | 240 | PASS |
| PR02_UN_RUN | 1 | 1 | PASS |
| PR03_COURANTES | 240 | 240 | PASS |
| PR04_UNE_PAR_INSCRIPTION | 0 | 0 | PASS |
| PR05_COURANTES_RUN | 240 | 240 | PASS |
| PR06_HISTORIQUE_PREDIT | 0 | 0 | PASS |
| PR07_ORPHELINS | 0 | 0 | PASS |
| PR08_CLASSES | 0 | 0 | PASS |
| PR09_SCORES | 0 | 0 | PASS |
| PR10_SCORE_DEFINITION | 0 | 0 | PASS |
| PR11_MOYENNE | 0 | 0 | PASS |
| PR12_HISTO_INCHANGE | 1 | 1 | PASS |
| PR13_REJETS | 0 | 0 | PASS |
| PR14_DOUBLONS_GRAIN | 0 | 0 | PASS |
| PR15_VUES | 240 | 240 | PASS |

## Machine learning (test S4, DW réel)

Développement S1-S3 : 699 ; test S4 : 236 ; prévisions S5 : 240. Random Forest : macro-F1 0.943, matrice [[135, 7], [6, 88]] (lignes réel Non admis/Admis). Ridge : MAE 0.422, RMSE 0.540, R² 0.965.

## Stratégie de rejeu

- Clé de lot : SHA-256 du fichier exporté (`CampusPulse/PREDICTIONS/v1:`), jamais la date. Même export déjà SUCCESS -> SKIPPED, contrôles rejoués en lecture seule.
- Grain UNIQUE (IDInscription, ModelVersion, PredictionRunID) et Insert/Update : aucun doublon, même après un lot interrompu.
- Nouvel export (nouveau RunID ou nouvelle version) : nouveau lot, lignes conservées à côté des précédentes.
- Prédiction courante : `dw.vw_Predictions_Courantes`, DatePrediction puis PredictionKey les plus récents (déterministe).
- `ML_MODE=auto` ne réentraîne pas si les extractions du DW sont identiques à celles de l'export existant.
