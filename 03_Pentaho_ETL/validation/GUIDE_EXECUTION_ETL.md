# GUIDE_EXECUTION_ETL - Chaîne Pentaho CampusPulse

## Commande

Depuis la racine du projet, dans PowerShell Windows :

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Run-ETL.ps1
```

`Run-ETL.ps1` lance le job maître natif `03_Pentaho_ETL/jobs/JB_00_CampusPulse_ETL.kjb` avec Kitchen (`Run-Kitchen.bat`), écrit le journal
`03_Pentaho_ETL/logs/ETL-<horodatage>.log`, puis exécute la suite de contrôles `03_Pentaho_ETL/validation/run_validation.py`
(lecture seule). Code retour 0 = chargement (ou rejeu) et contrôles réussis.

| Option | Effet |
|---|---|
| `-SimulateFailure` | Incident volontaire après le chargement des faits : le lot DW passe en FAILED (test de reprise). |
| `-SkipValidation` | N'exécute que le job Kitchen. |
| `-SourceDirectory <dossier>` | Autre dossier des 8 classeurs (défaut `00_sources`). |

Exécution directe sans le lanceur PowerShell :
`Run-Kitchen.bat /file:"<projet>\03_Pentaho_ETL\jobs\JB_00_CampusPulse_ETL.kjb" /level:Basic /param:SRC_DIR=<projet>\00_sources /param:WORK_DIR=<projet>\03_Pentaho_ETL\work`.

`Run-Kitchen.bat` a été corrigé : l'appel à `Kitchen.bat` échouait (`'Spoon.bat' is not recognized`). Il lance désormais la classe
`org.pentaho.di.kitchen.Kitchen` comme `Run-Pan.bat` lance Pan (même Java 11, même JAR et même DLL JDBC). L'original est conservé dans
`03_Pentaho_ETL/tools/Run-Kitchen.bat.orig`.

## Enchaînement du job maître

1. Initialisation : journal, création du dossier de travail `03_Pentaho_ETL/work`.
2. Staging (`JB_10_STAGING.kjb`) : SHA-256 natif des 8 sources (`TR_09`), ouverture ou vérification du lot P3.2 (`TR_00`), résolution du lot (`TR_09B`).
   Lot SUCCESS existant pour les mêmes empreintes : aucun chargement. Sinon : `TR_01`..`TR_08`, recalcul des empreintes, clôture.
3. Lot DW (`TR_10_DW_Lot`, ACTION=INIT) : clé de rejeu propre au DW. Lot DW SUCCESS existant : vérification en lecture seule (`TR_90`, CTRL_MODE=VERIFY), puis fin.
4. Contrôles préalables (`TR_20`) : lot staging complet SUCCESS, 8 sources, 14 985 lignes, pilote exclu.
5. Nettoyage (`TR_21`..`TR_28`) : règles de l'audit, rejets et indicateurs dans `etl.RejectLog`, lignes retenues dans des fichiers de travail Pentaho (`lot_<DW>_*.ser`).
6. Dimensions (`TR_31`..`TR_34`) : Insert/Update sur les clés métier UNIQUE.
7. Faits (`TR_40`, `TR_41`) : grain inscription x module puis inscription ; lookups des clés substituts ; Insert/Update.
8. Réconciliation (`TR_90`, RC01..RC08) dans `etl.QualityControl`, puis clôture (`TR_10`, ACTION=COMPLETE) : SUCCESS seulement si tous les contrôles sont PASS.
9. Erreur à n'importe quelle étape : lot DW en FAILED (`TR_10`, ACTION=FAILED) et arrêt du job.

## Rejeu et reprise

- Staging et DW ont des clés de rejeu distinctes (`CampusPulse/STAGING/v1:` et `CampusPulse/DW/v1:` + empreinte canonique des 8 sources).
  Un staging déjà réussi n'empêche donc pas le premier chargement du DW.
- Relance après échec : nouveau lot DW ; les dimensions et les faits sont mis à jour par Insert/Update (aucun doublon, `LoadBatchID` = nouveau lot).
- Toute modification d'une source change l'empreinte : nouveau lot staging, puis nouveau lot DW.

## Contrôle manuel

- Staging : `03_Pentaho_ETL/verification_staging.sql` (dernier lot P3.2 SUCCESS par défaut).
- DW : `SELECT * FROM etl.QualityControl WHERE BatchID = <lot DW>` et `03_Pentaho_ETL/validation/ETL_VALIDATION.md`.

## Régénération des fichiers Pentaho

Les `.ktr`/`.kjb` du DW sont produits par `03_Pentaho_ETL/tools/generate_dw_etl.py` (codes de règles importés de `01_Analyse/audit_sources.py`).
`03_Pentaho_ETL/tools/patch_staging_numbers.py` ajoute aux transformations de staging 03, 06, 07 et 08 l'étape native de normalisation
des entiers lus par POI (`16.0` -> `16`). `03_Pentaho_ETL/tools/Invoke-PanStep.ps1` exécute une transformation isolée avec Pan.
