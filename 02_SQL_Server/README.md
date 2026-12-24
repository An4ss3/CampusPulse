# 02_SQL_Server - DDL CampusPulseDW

Base `CampusPulseDW` sur `localhost` (authentification Windows, aucun mot de passe stocke).
Les tables restent **vides** apres le DDL: le chargement est reserve a Pentaho.

## Execution

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File 02_SQL_Server\run_ddl.ps1
```

Options: `-Server <instance>`, `-ChecksOnly` (scripts 08 et 09), `-AllowData` (apres chargement Pentaho: ne plus exiger des tables vides).

Le script s'arrete a la premiere erreur (`sqlcmd -b`). Il est rejouable: la base et les objets existants sont inspectes ou conserves,
rien n'est supprime (`DROP DATABASE`, `TRUNCATE`, `DROP TABLE` absents).

## Fichiers

| Fichier | Role |
|---|---|
| 01_create_database.sql | Cree la base si absente, sinon l'inspecte |
| 02_create_schemas.sql | Schemas `stg`, `dw`, `etl` |
| 03_create_staging.sql | 8 tables staging (colonnes brutes `nvarchar(255)`) |
| 04_create_dimensions.sql | 4 dimensions |
| 05_create_facts.sql | 3 faits |
| 06_create_etl_metadata.sql | `etl.*` et FK vers `etl.BatchExecution` |
| 07_create_views.sql | 9 vues de lecture |
| 08_quality_checks.sql | Controles de rapprochement (lecture seule, a lancer apres Pentaho) |
| 09_validation_schema.sql | Validation par les catalogues SQL Server |
| modele_dimensionnel.md, diagramme_dw.mmd | Conception |

Voir aussi `docs/ETL_CONTRACT.md` pour les mappings que Pentaho doit appliquer.
