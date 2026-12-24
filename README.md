# CampusPulse

**End-to-end Business Intelligence and Machine Learning platform for academic performance analytics and prediction, built with Pentaho, SQL Server, Power BI and Python.**

## Project Overview

CampusPulse turns eight fragmented Excel workbooks of a fictional institution into a governed analytics platform and a predictive layer.

- **Integrate**: a native Pentaho Data Integration pipeline (33 transformations, 4 jobs) loads a staging zone, applies documented data-quality rules, populates a SQL Server star/constellation data warehouse and logs every rejected or modified value.
- **Analyse**: a Power BI semantic model (PBIP/TMDL) and two Pentaho Report Designer reports read the warehouse, never the Excel files.
- **Predict**: Python (scikit-learn) trains on closed semesters S1 to S4 with a temporal protocol and forecasts the running semester S5. Predictions are written back to the warehouse by a Pentaho transformation, never by a script.
- **Prove**: independent recomputation of grades, weighted averages and the pass threshold, replay and failure-recovery tests, and a negative test that rejects a corrupted prediction export.

> **All data is fictional.** The eight source workbooks and the individual-level prediction file are **not distributed** in this repository (see [Installation & Reproducibility](#installation--reproducibility)).

## Dashboard Preview

Real Power BI report pages exported from the semantic model connected to the warehouse. Dashboard labels are in French.

![Academic overview dashboard](docs/images/dashboard_01_academic_overview.png)
*Academic overview: 240 distinct students, 1,200 enrollments, 38.3 % historical pass rate, 11.21 / 20 average.*

![Modules and attendance dashboard](docs/images/dashboard_02_modules_attendance.png)
*Modules and attendance: average CC, TP and exam grades per module, absenteeism by program and against final grade.*

![S5 predictions dashboard](docs/images/dashboard_03_s5_predictions.png)
*S5 forecasts: 240 predictions, 124 predicted admitted and 116 predicted not admitted. The summary table at the bottom lists admitted, not admitted, estimated pass rate and estimated average per program (total 124 / 116 / 51.7 % / 11.69).*

Pentaho Report Designer outputs exported from the warehouse: [R01 academic performance](docs/reports/R01_Performance_Academique.pdf) and [R02 modules and attendance](docs/reports/R02_Modules_Assiduite.pdf).

## Key Results

| Area | Result |
|---|---|
| Sources | 8 workbooks, 14,985 raw rows loaded into staging (batch 4) |
| Warehouse | 4 dimensions (4, 240, 80 and 5 rows), `FactPerformanceModule` 4,800 rows, `FactResultatSemestre` 1,200 rows, `FactPrediction` 240 rows |
| Data quality | 103 events in `etl.RejectLog`, of which 16 rows rejected; no value silently corrected |
| Historical pass rate (S1 to S4, observed) | 358 admitted of 935 computable decisions = **38.3 %**; 25 enrollments without computable target |
| Classification (Random Forest, test S4) | macro-F1 **0.943**, accuracy 0.945, ROC-AUC 0.984; 135 of 142 not-admitted students detected |
| Regression (Ridge, test S4) | MAE **0.422** / 20, RMSE 0.540, R2 **0.965** |
| S5 forecast (not observed) | 124 admitted and 116 not admitted predicted for 240 enrollments |
| Controls | 55 independent ETL checks, 22 integration checks, 16 reporting checks, all passing; replay skips all three load stages |

Observed history and forecasts are kept in separate facts and are never mixed in a KPI.

## End-to-End Architecture

```mermaid
flowchart LR
    X["8 Excel workbooks<br/>14,985 rows"] --> PDI
    subgraph PDI["Pentaho Data Integration 9.4"]
        direction TB
        S["Staging<br/>TR_01 to TR_08"] --> Q["Cleaning and reject log<br/>TR_21 to TR_28"]
        Q --> D["Dimensions<br/>TR_31 to TR_34"]
        D --> F["Facts<br/>TR_40, TR_41"]
    end
    PDI -->|JDBC| DB[("SQL Server<br/>CampusPulseDW<br/>stg, dw, etl")]
    DB --> PBI["Power BI<br/>semantic model"]
    DB --> PRD["Pentaho Report Designer<br/>R01, R02 PDF"]
    DB -->|"vw_ML views"| PY["Python and scikit-learn<br/>temporal validation"]
    PY --> CSV["predictions CSV<br/>240 rows"]
    CSV --> INT["Pentaho JB_20<br/>validate and load"]
    INT -->|"dw.FactPrediction"| DB
```

Orchestration: `Run-CampusPulse.ps1` starts the Kitchen job `JB_99_CampusPulse_Complete`, which runs prerequisites, the ETL job `JB_00`, warehouse checks, the Python pipeline in SQL mode, a CSV check, the integration job `JB_20` and the final validation.

![Architecture overview](docs/images/architecture_overview.png)

## Technology Stack

| Layer | Technology |
|---|---|
| Data warehouse | SQL Server 2025 (17.0.1000.7), T-SQL DDL, 9 read views, Windows authentication |
| ETL | Pentaho Data Integration 9.4.0.0-343 (Spoon, Pan, Kitchen), OpenJDK 11, Microsoft JDBC 13.6 |
| Business intelligence | Power BI Desktop 2.160 (PBIP, TMDL, PBIR), DAX; Pentaho Report Designer 9.4 |
| Machine learning | Python 3.13.9, scikit-learn 1.10.0, pandas 3.1.2, numpy 2.5.5, matplotlib 3.11.2, pyodbc 5.5.0 (ODBC Driver 18) |
| Automation | PowerShell launchers, generator scripts (Python) for the `.ktr` and `.kjb` files, pytest |

## Data Quality & ETL

**Staging.** Each of the eight workbooks is read as text by a dedicated transformation, with the Excel row number, source file and batch id kept on every row. Raw values (including `ABS` markers, blanks and duplicates) stay in `stg.*`.

**Cleaning rules** (catalogued in [`01_Analyse/regles_qualite.md`](01_Analyse/regles_qualite.md), applied by `TR_21` to `TR_28`):

- trimming, mandatory fields, exact duplicates, business-key and natural-key duplicates;
- referential checks (unknown students, rejected parent enrollment with cascade, module outside the study plan);
- grades: blank, `ABS`, non-numeric and out-of-range values become `NULL` with a quality code; **`ABS` is never converted to 0** and nothing is clipped or imputed;
- attendance: negative absences and absences above the number of sessions are set to `NULL`;
- dates: invalid or out-of-period dates and enrollments before the student entry date are flagged and kept.

Every decision is traced in `etl.RejectLog` with batch, source file, Excel row, business key, column, raw value, rule, action and reason.

| Rule | Events |
|---|---:|
| DUP_EXACT (exact duplicates) | 13 |
| REF_ETUDIANT_INCONNU and REF_INSCRIPTION_REJETEE | 2 and 1 |
| NOTE_MANQUANTE, NOTE_ABS, NOTE_HORS_BAREME | 11, 9 and 7 |
| ABSENCES_MANQUANTES, ABSENCES_SUP_SEANCES, ABSENCES_NEGATIVES | 3, 4 and 2 |
| DATE_AVANT_ENTREE (flag only) | 26 |
| CIBLE_NON_CALCULABLE (target excluded from learning) | 25 |
| **Total** | **103** |

From 1,206 raw enrollments, 4 exact duplicates and 2 unknown students are rejected, leaving 1,200. Notes drop from 4,805 to 4,800 rows (4 duplicates and 1 note whose enrollment was rejected), attendance from 4,803 to 4,800 and exams from 3,842 to 3,840.

**Job design.**

```mermaid
flowchart TD
    A["JB_99 prerequisites"] --> B["JB_10 staging<br/>SHA-256 of the 8 sources"]
    B --> C{"Staging batch<br/>already SUCCESS?"}
    C -- yes --> E
    C -- no --> D["Load TR_01 to TR_08<br/>close batch"]
    D --> E["Open DW batch<br/>TR_10"]
    E --> G{"DW batch<br/>already SUCCESS?"}
    G -- yes --> H["Verify only<br/>SKIPPED"]
    G -- no --> I["Pre-checks TR_20"]
    I --> J["Cleaning TR_21 to TR_28"]
    J --> K["Dimensions TR_31 to TR_34"]
    K --> L["Facts TR_40, TR_41"]
    L --> M["Reconciliation TR_90"]
    M --> N["Close DW batch<br/>SUCCESS or FAILED"]
    J -. error .-> X["Batch FAILED and abort"]
    K -. error .-> X
    L -. error .-> X
```

Native Pentaho components include Microsoft Excel input, Replace in string, Filter rows, Sort rows, Group by, Stream lookup, Database lookup, Merge join, User defined Java expression, Insert / Update, Table input and output, Load file content with Add a checksum, Set variables, Write to log and Abort. Business data reaches the warehouse only through Insert / Update and Table output steps. The batch bookkeeping tables (`etl.BatchExecution`, `etl.SourceFileLog`) are maintained by SQL statements run inside Table input steps; they hold no business rows.

**Idempotence.** Separate SHA-256 replay keys protect staging, warehouse and prediction loads, so a successful staging does not block the first warehouse load, and an unchanged input is never reloaded. After a failed batch a new batch reloads through Insert / Update on UNIQUE keys, which creates no duplicates. This was exercised by a simulated failure after the facts were loaded (batch 8, FAILED), then a clean run (batch 9, SUCCESS) and a replay (SKIPPED, tables identical by row count and checksum).

## Dimensional Modeling

Three facts share conformed dimensions (constellation). Surrogate keys are generated by SQL Server (`IDENTITY`); Pentaho resolves them through lookups.

```mermaid
erDiagram
    DimEtudiant ||--o{ FactPerformanceModule : EtudiantKey
    DimFiliere ||--o{ FactPerformanceModule : FiliereKey
    DimPeriode ||--o{ FactPerformanceModule : PeriodeKey
    DimModule ||--o{ FactPerformanceModule : ModuleKey
    DimEtudiant ||--o{ FactResultatSemestre : EtudiantKey
    DimFiliere ||--o{ FactResultatSemestre : FiliereKey
    DimPeriode ||--o{ FactResultatSemestre : PeriodeKey
    DimEtudiant ||--o{ FactPrediction : EtudiantKey
    DimFiliere ||--o{ FactPrediction : FiliereKey
    DimPeriode ||--o{ FactPrediction : PeriodeKey
    DimEtudiant {
        int EtudiantKey PK
        string CodeEtudiant UK
        string CodeFiliere
        string TypeBac
        date DateEntree
    }
    DimFiliere {
        int FiliereKey PK
        string CodeFiliere UK
        string NomFiliere
        string Departement
    }
    DimPeriode {
        int PeriodeKey PK
        string CodePeriode UK
        string AnneeUniversitaire
        string CodeSemestre
        string Statut
    }
    DimModule {
        int ModuleKey PK
        string CodeModule UK
        string CodeSemestre
        int Coefficient
        int Credits
    }
    FactPerformanceModule {
        bigint PerformanceKey PK
        string IDInscription
        int EtudiantKey FK
        int FiliereKey FK
        int ModuleKey FK
        int PeriodeKey FK
        decimal NoteCC
        decimal NoteTP
        decimal NoteExamen
        decimal NoteFinaleModule
        int NbSeances
        int NbAbsences
    }
    FactResultatSemestre {
        int ResultatKey PK
        string IDInscription UK
        int EtudiantKey FK
        int FiliereKey FK
        int PeriodeKey FK
        bit IsHistorique
        bit CibleEligible
        decimal MoyenneSemestre
        string DecisionHistorique
    }
    FactPrediction {
        bigint PredictionKey PK
        string IDInscription
        int EtudiantKey FK
        int FiliereKey FK
        int PeriodeKey FK
        string PredictionRunID
        string ModelVersion
        string ClassePredite
        decimal ProbabiliteAdmis
        decimal MoyennePredite
    }
```

| Fact | Grain | Idempotence key |
|---|---|---|
| `FactPerformanceModule` | enrollment x module of the study plan | `UQ_FactPerf_Grain` (IDInscription, ModuleKey) |
| `FactResultatSemestre` | one enrollment | `UQ_FactRes_Inscription` (IDInscription) |
| `FactPrediction` | S5 enrollment x model version x run | `UQ_FactPred_Grain` (IDInscription, ModelVersion, PredictionRunID) |

Business rules in the warehouse: final module grade = 0.30 CC + 0.20 TP + 0.50 exam, computed without rounding; semester average = sum(final grade x coefficient) / sum(coefficient); **Admitted if the exact weighted sum is at least 12 times the coefficient sum** (the decision never uses a rounded average); S5 has no exam, final grade or decision. The schema has 19 tables (8 staging, 7 warehouse, 4 ETL metadata), 9 views, 28 foreign keys and 53 CHECK constraints ([DDL](02_SQL_Server)).

![Dimensional model generated from the SQL Server catalog](docs/images/dimensional_model_sqlserver.png)
*Generated from `sys.foreign_keys` (labels in French).*

## Business Intelligence

**Power BI** ([`04_PowerBI`](04_PowerBI)): Import model over seven warehouse tables with 10 relationships, two hierarchies (academic organization: department to program; calendar: year to semester to period), 28 DAX measures ([documented](04_PowerBI/mesures_dax.md)), 3 pages, 44 visuals and 7 slicers. Measures are reconciled against SQL with [`verification_kpi.sql`](04_PowerBI/verification_kpi.sql). The report was refreshed from the warehouse in Power BI Desktop and its 28 measures were evaluated through the Desktop model and compared with read-only SQL aggregates: 28 of 28 measures, 9 of 9 reference values and 3 of 3 slices match (largest difference 7.6e-13). The S5 summary table is a matrix (`pivotTable`) because the flat table visual failed to render in Desktop. A local `.pbix` is saved in the original project but is not published here; open `CampusPulse.pbip` in Power BI Desktop, refresh and save.

Observed results (S1 to S4, computable decisions only; the 25 enrollments without a computable target are excluded from the denominator):

| Semester | Admitted / computable | Pass rate | Average /20 |
|---|---:|---:|---:|
| S1 | 77 / 229 | 33.6 % | 10.88 |
| S2 | 87 / 236 | 36.9 % | 11.13 |
| S3 | 100 / 234 | 42.7 % | 11.38 |
| S4 | 94 / 236 | 39.8 % | 11.46 |

| Program | Admitted / computable | Pass rate | Average /20 |
|---|---:|---:|---:|
| ENER | 108 / 232 | 46.6 % | 11.75 |
| INDUS | 69 / 237 | 29.1 % | 10.73 |
| INFO | 90 / 234 | 38.5 % | 11.06 |
| LOG | 91 / 232 | 39.2 % | 11.32 |

The observed absenteeism rate (absences over sessions, valid pairs only) is 12.3 % over S1 to S4 and 11.1 % in S5.

**Pentaho Report Designer** ([`05_Pentaho_Reporting`](05_Pentaho_Reporting)): two native `.prpt` reports with embedded JDBC queries, parameters, groupings and charts. Their indicators are recomputed independently from the facts and located in the exported PDFs (16 checks).

## Machine Learning & Temporal Validation

- **Unit and target**: one enrollment (student x period). Target `Admis` / `Non admis` from the exact weighted sum; regression target is the semester average. Only the 935 computable closed-semester enrollments are used.
- **Features** (no exam, final grade, average, decision, identifier or semester number): weighted CC and TP averages, min, max and dispersion of CC and TP, absence rate, module count, missing-value counters, program and baccalaureate type. Numeric gaps use median imputation with explicit missing counters; categories use a `Manquant` level; encoders are fitted on training data only.
- **Protocol**: expanding-window selection (train S1, validate S2; train S1 to S2, validate S3) with macro-F1 and MAE; **S4 is the final temporal test, never used for selection**; the retained models are refitted on S1 to S4 for S5. Seed 2026.
- **Data**: 699 development enrollments (S1 to S3), 236 test enrollments (S4), 935 for the final refit, 240 for S5.
- **Consistency check**: the pipeline first compares the warehouse extract with an independent in-memory simulation of the cleaning rules, enrollment by enrollment, and stops on any difference (0 differences on the final run).

| Classifier (test S4) | Accuracy | Balanced accuracy | Macro-F1 | ROC-AUC |
|---|---:|---:|---:|---:|
| DummyClassifier | 0.602 | 0.500 | 0.376 | 0.500 |
| LogisticRegression | 0.924 | 0.922 | 0.921 | 0.983 |
| DecisionTreeClassifier | 0.919 | 0.919 | 0.916 | 0.955 |
| RandomForestClassifier | 0.945 | 0.943 | **0.943** | 0.984 |

| Regressor (test S4) | MAE /20 | RMSE /20 | R2 |
|---|---:|---:|---:|
| DummyRegressor | 2.333 | 2.911 | -0.013 |
| Ridge | 0.422 | 0.540 | 0.965 |
| RandomForestRegressor | 0.485 | 0.616 | 0.955 |

Random Forest per class on S4: not admitted precision 0.957, recall 0.951 (135 of 142); admitted precision 0.926, recall 0.936 (88 of 94). The 13 errors lie close to the threshold: median distance to 12 of 0.20 point, against 2.19 points for correct classifications.

![Confusion matrices on the S4 temporal test](06_DataMining/figures/sql/matrices_confusion_s4.png)

![Permutation importance on S4](06_DataMining/figures/sql/importance_s4.png)

![Ridge regression on S4](06_DataMining/figures/sql/regression_s4.png)

Figure labels are in French. Permutation importance is led by the weighted CC average, then the TP average; correlated features share importance, so the ranking is indicative only. Full tables are in [`06_DataMining/results/sql`](06_DataMining/results/sql) and the evaluation report in [`rapport_evaluation.md`](06_DataMining/results/sql/rapport_evaluation.md).

## Prediction Integration

`predictions_s5.csv` (240 rows: enrollment id, run id, model name and version, prediction date, predicted class, probability of admission, confidence score, predicted average) is loaded by Pentaho ([`07_Integration`](07_Integration)).

```mermaid
flowchart LR
    A["predictions CSV"] --> B["TR_31<br/>SHA-256 of the export"]
    B --> C["TR_32<br/>open PREDICTIONS batch"]
    C --> D{"same export<br/>already loaded?"}
    D -- yes --> E["TR_33 read-only checks<br/>SKIPPED"]
    D -- no --> F["TR_30<br/>validate every row"]
    F --> G{"all-or-nothing gate"}
    G -- pass --> H["Insert / Update<br/>dw.FactPrediction"]
    G -- fail --> I["Reject log and abort<br/>nothing loaded"]
    H --> J["TR_33<br/>PR01 to PR15"]
    J --> K["Close batch<br/>SUCCESS"]
```

`TR_30` checks mandatory fields, identifiers, duplicates, membership of the open S5 period, run id and date formats, allowed classes, probabilities in [0, 1], the definition of the confidence score (probability of the predicted class), consistency between class and probability, and averages in [0, 20]. The export is loaded only if no row is rejected, 240 rows match the 240 S5 enrollments, a single run id is present and the header is exact. The lookup resolves surrogate keys; the load keeps different model versions side by side and the view `dw.vw_Predictions_Courantes` selects the latest prediction per enrollment deterministically.

Forecast for S5 (not observed): 124 admitted and 116 not admitted, average predicted grade 11.69 / 20, 3 enrollments where the class and the predicted average fall on opposite sides of 12.

| Program | Predictions | Predicted admitted | Predicted not admitted | Mean predicted /20 |
|---|---:|---:|---:|---:|
| ENER | 60 | 38 | 22 | 12.27 |
| INDUS | 60 | 26 | 34 | 11.22 |
| INFO | 60 | 28 | 32 | 11.44 |
| LOG | 60 | 32 | 28 | 11.83 |

The class comes from the Random Forest and the average from Ridge, two separate models; the confidence score is a raw, uncalibrated probability.

## Testing & Reliability

| Suite | Scope | Result on the author's run |
|---|---|---|
| `tests/` (pytest) | audit rules, SQL schema, data-mining pipeline and leakage test | 57 passed, 1 skipped |
| `03_Pentaho_ETL/validation/run_validation.py` | independent recomputation of final grades, weighted sums, threshold 12, S5 isolation, reject log vs. audit register, orphan and duplicate checks, replay | 55 PASS, 0 FAIL |
| `etl.QualityControl` (written by Pentaho) | staging, reconciliation (RC01 to RC08) and prediction controls (PR01 to PR15) | all PASS |
| `07_Integration/validation` | CSV against warehouse row by row, versions, views, history unchanged, replay | 22 PASS, 0 FAIL |
| `05_Pentaho_Reporting/validation/verify_real_reports.py` | report indicators vs. SQL and PDF text | 16 PASS, 0 FAIL |
| Negative test | corrupted export (6 broken rules) | refused as a whole, 6 rejects logged, `FactPrediction` unchanged |

These results come from runs on the original, non-distributed data. Tests that read the source workbooks (`tests/test_audit_real_data.py` and parts of `tests/datamining/test_pipeline.py`) need the files in `00_sources/`.

## Installation & Reproducibility

**Requirements (Windows):** SQL Server (Windows authentication, `localhost:1433`) and `sqlcmd`; Python 3.13; ODBC Driver 18 for SQL Server; Pentaho Data Integration 9.4 and Report Designer 9.4 with JDK 11; Microsoft JDBC driver 13.6 (`mssql-jdbc-13.6.0.jre11.jar` and `auth/x64/mssql-jdbc_auth-13.6.0.x64.dll`); Power BI Desktop 2.160 for the report.

**Configuration.** The launchers default to `%USERPROFILE%\Downloads\Pentaho` and `%USERPROFILE%\Downloads\sqljdbc_13.6.0.0_enu\sqljdbc_13.6\enu`. Override them with environment variables:

```powershell
$env:CAMPUSPULSE_PENTAHO_ROOT = "D:\tools\Pentaho"      # contains data-integration, report-designer, jdk-11...
$env:CAMPUSPULSE_JAVA_HOME    = "D:\tools\Pentaho\jdk-11.0.33.1+1"   # optional
$env:CAMPUSPULSE_JDBC_ROOT    = "D:\tools\sqljdbc_13.6\enu"
```

**Source data.** The eight workbooks are not distributed. To run the pipeline, place workbooks with the same names, sheets and columns in `00_sources/` (see [`00_sources/README.md`](00_sources/README.md) and the mappings in [`docs/ETL_CONTRACT.md`](docs/ETL_CONTRACT.md)).

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell -NoProfile -ExecutionPolicy Bypass -File .\02_SQL_Server\run_ddl.ps1      # empty schema
powershell -NoProfile -ExecutionPolicy Bypass -File .\Test-JDBC.ps1                    # JDBC check
powershell -NoProfile -ExecutionPolicy Bypass -File .\Run-CampusPulse.ps1              # full chain
```

Useful variants:

```powershell
.\Run-CampusPulse.ps1 -MLMode retrain                       # force a new model run (new prediction version)
.\Run-ETL.ps1                                               # ETL job only
.\06_DataMining\run_ml.ps1 -Mode sql                        # ML pipeline only
.\05_Pentaho_Reporting\Run-Reports.ps1                      # export the two PDF reports
.\.venv\Scripts\python.exe -m pytest -q tests               # tests
```

A second run of `Run-CampusPulse.ps1` reloads nothing and does not retrain (`ML_MODE=auto`). For Power BI, open `04_PowerBI/CampusPulse.pbip`, set the `ServeurSQL` and `BaseSQL` parameters if needed, and refresh with Windows authentication. Step-by-step details: [`03_Pentaho_ETL/validation/GUIDE_EXECUTION_ETL.md`](03_Pentaho_ETL/validation/GUIDE_EXECUTION_ETL.md) and [`07_Integration/README.md`](07_Integration/README.md).

## Project Structure

```text
CampusPulse/
|-- 00_sources/               expected location of the 8 workbooks (not distributed)
|-- 01_Analyse/               audit script and data-quality rules
|-- 02_SQL_Server/            DDL (empty tables), views, checks, run_ddl.ps1
|-- 03_Pentaho_ETL/
|   |-- transformations/      29 .ktr: pilot, staging, cleaning, dimensions, facts, controls
|   |-- jobs/                 JB_00 (master ETL), JB_10 (staging)
|   |-- tools/                generators and helpers for the Pentaho files
|   `-- validation/           independent checks, ETL validation and execution guide
|-- 04_PowerBI/               PBIP project, TMDL semantic model, PBIR report, DAX, OLAP notes
|-- 05_Pentaho_Reporting/     R01 and R02 (.prpt), SQL, Java sources, validation
|-- 06_DataMining/            src/ pipeline, notebook, results and figures (SQL mode)
|-- 07_Integration/           TR_30 to TR_33, JB_20, JB_99, validation, final metrics
|-- docs/                     ETL contract, dashboard previews, diagrams, report PDFs
|-- tests/                    pytest suite
`-- Run-*.ps1, Run-*.bat      launchers (Pentaho, ETL, full chain)
```

## Limitations

- **Fictional data.** No conclusion applies to a real institution, and predictions must not drive individual decisions.
- **Generalization.** All 236 students in the S4 test also appear in S1 to S3, so the test measures generalization to a later period, not to a new cohort. A single test semester is used.
- **Calibration.** The confidence score is an uncalibrated probability; the class and the predicted average come from different models and can disagree near 12/20.
- **Explanation.** Permutation importance is computed on correlated features and must be read with caution; groups by program or baccalaureate type are too small for fairness conclusions.
- **Excluded targets.** 25 closed-semester enrollments have no computable target and are excluded without imputation.
- **No ground truth for S5.** The forecasts cannot be evaluated until exam results exist.
- **Environment.** The stack targets Windows with Windows authentication and a local SQL Server; paths default to a Downloads layout and are configurable through environment variables. Technical documents under `docs/` and in the module folders are in French.
- **Power BI.** The repository contains the PBIP source, not the saved `.pbix`. The report must be refreshed against a local `CampusPulseDW` before it shows data.

## Author

**Anasse Harki**, academic Business Intelligence and Data Mining project (ENSA Fès, 2026-2027). GitHub: [An4ss3](https://github.com/An4ss3).
