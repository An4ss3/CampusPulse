# 00_sources

The eight fictional Excel workbooks are **not distributed** with this repository. To run the pipeline, place workbooks with the same file names, one sheet each and the same header row here:

| File | Sheet | Columns |
|---|---|---|
| `01_Filieres.xlsx` | Filieres | CodeFiliere, NomFiliere, Departement |
| `02_Etudiants.xlsx` | Etudiants | CodeEtudiant, LibelleEtudiant, CodeFiliere, Ville, TypeBac, DateEntree |
| `03_Modules.xlsx` | Modules | CodeModule, LibelleModule, CodeFiliere, CodeSemestre, Coefficient, Credits |
| `04_Periodes.xlsx` | Periodes | CodePeriode, AnneeUniversitaire, CodeSemestre, DateDebut, DateFin, Statut |
| `05_Inscriptions.xlsx` | Inscriptions | IDInscription, CodeEtudiant, CodePeriode, DateInscription, StatutInscription |
| `06_Notes_CC_TP.xlsx` | Notes_CC_TP | IDNote, IDInscription, CodeModule, NoteCC, NoteTP, DateSaisie |
| `07_Assiduite.xlsx` | Assiduite | IDAssiduite, IDInscription, CodeModule, NbSeances, NbAbsences, DateMAJ |
| `08_Examens_Finaux.xlsx` | Examens | IDExamen, IDInscription, CodeModule, NoteExamen, DateExamen |

Cleaning rules and mappings: `docs/ETL_CONTRACT.md` and `01_Analyse/regles_qualite.md`. The workbooks are only ever read, never modified.
