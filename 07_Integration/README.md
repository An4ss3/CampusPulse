# 07_Integration - Réintégration des prédictions et chaîne complète

## Commande unique

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Run-CampusPulse.ps1              # ML_MODE=auto
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Run-CampusPulse.ps1 -MLMode retrain
```

`Run-CampusPulse.ps1` lance avec Kitchen `JB_99_CampusPulse_Complete.kjb`, puis les deux validations en lecture seule qui lisent
le journal Kitchen : `03_Pentaho_ETL/validation/run_validation.py` (B1) et `validation/run_integration_validation.py`.
Les journaux sont écrits dans `logs/CampusPulse-<tag>.log`.

| ML_MODE | Effet |
|---|---|
| `auto` (défaut) | Ne réentraîne pas si les empreintes des extractions du DW sont identiques à celles de l'export SQL existant. |
| `retrain` | Relance `06_DataMining/run_ml.ps1 -Mode sql`. Le nouveau RunID produit un nouvel export, chargé comme nouvelle version. |
| `reuse` | N'entraîne jamais. L'exécution échoue si l'export existant ne correspond pas au DW. |

## Chaîne JB_99

1. Prérequis : sources (SHA-256 de l'audit), JDBC, PDI, ODBC 18 et connexion SQL Server (`tools/campuspulse_steps.py prereq`).
2. Job ETL B1 `03_Pentaho_ETL/jobs/JB_00_CampusPulse_ETL.kjb`, sans modification. Un rejeu ne recharge rien.
3. Vérification du DW (`run_validation.py`).
4. Pipeline ML existant, mode SQL (`campuspulse_steps.py ml --mode ${ML_MODE}`).
5. Contrôle indépendant du CSV (`campuspulse_steps.py check-csv`). Les probabilités, classes et moyennes sont recalculées avec les modèles `models/sql`.
6. Réintégration `JB_20_Integration_Predictions.kjb`.
7. Validation rapide (`run_integration_validation.py --skip-regression`). La non-régression complète est rejouée ensuite par `Run-CampusPulse.ps1`.
8. Journalisation.

## Réintégration native (JB_20)

| Fichier | Rôle |
|---|---|
| `TR_31_Pred_Empreinte_Export.ktr` | SHA-256 natif de l'export, qui sert de clé de rejeu. |
| `TR_32_Pred_Lot.ktr` | Lot `PREDICTIONS` : INIT, COMPLETE ou FAILED. Il mémorise le lot DW de référence et une empreinte des faits historiques. |
| `TR_30_Load_Predictions.ktr` | Lecture du CSV et validation ligne à ligne. Il résout les clés substituts, refuse tout l'export en cas d'anomalie et alimente `dw.FactPrediction` par Insert/Update. |
| `TR_33_Pred_Controles.ktr` | Contrôles PR01-PR15 dans `etl.QualityControl` (en lecture seule lors d'un rejeu). |

La validation d'une ligne vérifie les champs obligatoires, le format de l'identifiant et les doublons. Elle vérifie aussi que l'inscription existe et appartient à S5 `En_cours`, et que le RunID et la date sont valides. La classe doit valoir `Admis` ou `Non admis`. P(Admis) et le score doivent être dans [0;1], et le score doit égaler P(classe prédite). La classe doit être cohérente avec P(Admis) au seuil de 0,5, et la moyenne doit être dans [0;20].
L'export n'est chargé que si aucune ligne n'est rejetée. Il faut aussi 240 lignes valides, autant que d'inscriptions S5, un RunID unique et un en-tête exact. Les rejets sont écrits dans `etl.RejectLog`.

Exécution seule : `Run-Kitchen.bat /file:<projet>\07_Integration\JB_20_Integration_Predictions.kjb /level:Basic /param:CSV_FILE=<projet>\06_DataMining\predictions\sql\predictions_s5.csv`.

## Rejeu et versions

- Le même export (même SHA-256) déjà en SUCCESS donne un lot SKIPPED : rien n'est chargé et les contrôles sont rejoués.
- Clé UNIQUE (IDInscription, ModelVersion, PredictionRunID) avec Insert/Update : un export relancé après un échec ne crée aucun doublon.
- Un nouvel export crée un nouveau lot. Les anciennes versions sont conservées.
- La prédiction courante est fournie par `dw.vw_Predictions_Courantes`. Pour chaque inscription, elle retient la ligne dont la DatePrediction est la plus récente, puis la PredictionKey la plus élevée.

## Preuves

`INTEGRATION_VALIDATION.md`, `INTEGRATION_RESULTS.json`, `FINAL_BUSINESS_METRICS.json`, `verification_predictions.sql`,
`validation/CONTROLES_INTEGRATION.csv`, `validation/csv_check.json` et `validation/test_export_refuse.json` (test négatif : un export corrompu est refusé en bloc).
Les fichiers Pentaho sont générés par `tools/generate_integration.py`, qui réutilise `03_Pentaho_ETL/tools/kettle_xml.py`.
