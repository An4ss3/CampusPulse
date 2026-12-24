# ETL_CONTRACT - Pentaho PDI vers CampusPulseDW

Contrat d'entree pour la generation des `.ktr` et du `.kjb`. Les regles sont celles de `01_Analyse/regles_qualite.md`
(code `RuleCode` identique dans `etl.RejectLog`). Les effectifs viennent de la simulation en memoire (`audit_summary.json`);
Pentaho doit les retrouver exactement. Tout ecart est un defaut de transformation ou de simulation, a investiguer.

Regles absolues: le DW est alimente **uniquement** par Pentaho. Aucun fichier nettoye issu de Python ne sert de source.
Aucun mot de passe dans les `.ktr`/`.kjb` versionnes: utiliser une connexion JDBC avec variables (`${DB_USER}`, `${DB_PASSWORD}`) ou
l'authentification integree, definies hors depot (voir 02_SQL_Server/README.md et la procedure ETL a venir).

## 1. Connexion et parametres

| Parametre | Valeur |
|---|---|
| Base | `CampusPulseDW` sur `localhost:1433` (SQL Server 2025) |
| JDBC | `jdbc:sqlserver://localhost:1433;databaseName=CampusPulseDW;encrypt=true;trustServerCertificate=true` |
| Jar | `mssql-jdbc-13.6.0.jre11.jar` dans le `lib` de PDI (verifier la compatibilite Java de la version PDI) |
| `${SRC_DIR}` | dossier `00_sources` |
| `${BATCH_ID}` | `etl.BatchExecution.BatchID` du lot courant, passe aux transformations |

## 2. Mapping Excel -> staging

Chaque classeur: 1 feuille, entetes en ligne 1. Lecture de **toutes les colonnes en String** (aucun typage a la lecture), sans
suppression des lignes vides partielles, avec `SourceRowNumber` = numero de ligne Excel (entete = 1, donc premiere donnee = 2).
Les nombres doivent etre ecrits avec le point decimal et sans zeros parasites (`13.2`, `8`, jamais `13,2` ni `13.200000001`).
`ABS`, valeurs vides et textes sont conserves tels quels. Colonnes techniques de chaque table staging: `BatchID`, `SourceRowNumber`, `SourceFile`, `LoadedAt`.

| Fichier / feuille | Table staging | Colonnes (toutes `nvarchar(255) NULL`) | Lignes attendues |
|---|---|---|---|
| 01_Filieres / Filieres | stg.Filieres | CodeFiliere, NomFiliere, Departement | 4 |
| 02_Etudiants / Etudiants | stg.Etudiants | CodeEtudiant, LibelleEtudiant, CodeFiliere, Ville, TypeBac, DateEntree | 240 |
| 03_Modules / Modules | stg.Modules | CodeModule, LibelleModule, CodeFiliere, CodeSemestre, Coefficient, Credits | 80 |
| 04_Periodes / Periodes | stg.Periodes | CodePeriode, AnneeUniversitaire, CodeSemestre, DateDebut, DateFin, Statut | 5 |
| 05_Inscriptions / Inscriptions | stg.Inscriptions | IDInscription, CodeEtudiant, CodePeriode, DateInscription, StatutInscription | 1206 |
| 06_Notes_CC_TP / Notes_CC_TP | stg.Notes_CC_TP | IDNote, IDInscription, CodeModule, NoteCC, NoteTP, DateSaisie | 4805 |
| 07_Assiduite / Assiduite | stg.Assiduite | IDAssiduite, IDInscription, CodeModule, NbSeances, NbAbsences, DateMAJ | 4803 |
| 08_Examens_Finaux / Examens | stg.Examens_Finaux | IDExamen, IDInscription, CodeModule, NoteExamen, DateExamen | 3842 |

Le staging contient les doublons exacts (rejetes ensuite). Controle: `RowsRead` de `etl.SourceFileLog` = lignes du staging du lot.
Le nom de la feuille de 08 est `Examens` (pas `Examens_Finaux`).

## 3. Mapping staging -> DW et conversions de types

Convention de conversion: String -> trim -> si vide, NULL. Nombres: `BigNumber` avec symbole decimal `.` et locale `en_US` (jamais la locale du poste).
Dates: format `yyyy-MM-dd`. Un echec de conversion declenche la regle indiquee, jamais un arret du job.

| Cible DW | Colonne DW | Source staging | Conversion / regle |
|---|---|---|---|
| dw.DimFiliere | CodeFiliere, NomFiliere, Departement | stg.Filieres | trim |
| dw.DimEtudiant | CodeEtudiant, LibelleEtudiant, CodeFiliere, Ville, TypeBac | stg.Etudiants | trim |
| | DateEntree | DateEntree | `date`; invalide -> NULL + `DATE_INVALIDE` |
| dw.DimModule | CodeModule, LibelleModule, CodeFiliere, CodeSemestre | stg.Modules | trim |
| | Coefficient | Coefficient | `tinyint` entier > 0, sinon rejet `COEFFICIENT_INVALIDE` |
| | Credits | Credits | `tinyint` entier > 0, sinon NULL + `CREDITS_INVALIDES` |
| dw.DimPeriode | CodePeriode, AnneeUniversitaire, CodeSemestre, Statut | stg.Periodes | trim; statut dans {Cloturee, En_cours} |
| | DateDebut, DateFin | idem | `date` obligatoire, DateDebut <= DateFin |
| dw.FactResultatSemestre | IDInscription | stg.Inscriptions.IDInscription | cle metier |
| | EtudiantKey, PeriodeKey | lookups (voir 6) | |
| | FiliereKey | via CodeFiliere de l'etudiant | lookup DimFiliere |
| dw.FactPerformanceModule | IDInscription, ModuleKey, EtudiantKey, FiliereKey, PeriodeKey | inscription x module attendu | voir 5 |
| | IDNote / IDAssiduite / IDExamen | stg correspondants | NULL si ligne source absente |
| | NoteCC, NoteTP, NoteExamen | `decimal(5,2)` | voir 4, regles de notes |
| | NbSeances, NbAbsences | `smallint` | voir 4, regles d'assiduite |
| | Coefficient, Credits | DimModule | copies |
| | NoteFinaleModule | calcule | `0.30*CC + 0.20*TP + 0.50*Exam` en BigNumber, aucun arrondi |
| | QualiteCC/TP/Examen/Assiduite | calcule | codes de la section 4 |
| dw.FactPrediction | tous | fichier de predictions (etape ML) | transformation distincte, hors de cette phase |

Colonnes calculees par SQL Server, **a ne pas inserer**: `DimModule.NumeroSemestre`, `DimPeriode.NumeroSemestre/IsCloturee/PeriodeOrdre`, `FactPerformanceModule.TauxAbsence`.
Colonnes d'audit a renseigner: `LoadBatchID` (= `${BATCH_ID}`); `LoadedAt` a defaut.

## 4. Regles de nettoyage (ordre d'application par source)

1. Trim des textes (`ESPACES_PARASITES`, correction). Vide -> NULL.
2. Champ obligatoire NULL -> rejet `CHAMP_OBLIGATOIRE_NULL`.
3. Doublon exact (toutes colonnes) -> rejet de la 2e occurrence et suivantes (`DUP_EXACT`), 1re conservee (plus petit `SourceRowNumber`).
4. Doublon de cle metier (`DUP_KEY`) puis de cle naturelle (`DUP_KEY_NATURELLE`: etudiant x periode; inscription x module) -> rejet.
5. References: voir section 6. Rejets `REF_*`, `MODULE_NON_ATTENDU`, `EXAMEN_SEMESTRE_EN_COURS` (examen sur periode `En_cours`).
6. Mesures:

| Mesure | Valeur brute | Resultat DW | Qualite | RuleCode / action |
|---|---|---|---|---|
| NoteCC, NoteTP, NoteExamen | nombre dans [0;20] | valeur | `OK` | aucune |
| idem | vide | NULL | `MANQUANT` | `NOTE_MANQUANTE`, indicateur |
| idem | `ABS` (insensible a la casse) | NULL, jamais 0 | `ABS` | `NOTE_ABS`, mise a NULL |
| idem | autre texte | NULL | `NON_NUMERIQUE` | `NOTE_NON_NUMERIQUE` |
| idem | nombre < 0 ou > 20 | NULL, pas d'ecretage | `HORS_BAREME` | `NOTE_HORS_BAREME` |
| NoteExamen, periode en cours | (aucune ligne attendue) | NULL | `NON_APPLICABLE` | aucune |
| toute note | ligne source absente | NULL | `LIGNE_ABSENTE` | `LIGNE_ATTENDUE_ABSENTE` |
| NbSeances | entier > 0 | valeur | | aucune |
| NbSeances | autre | NULL | `SEANCES_INVALIDE` | `SEANCES_INVALIDE` |
| NbAbsences | entier dans [0;NbSeances] | valeur | `OK` | aucune |
| NbAbsences | vide | NULL | `ABSENCES_MANQUANTES` | indicateur |
| NbAbsences | < 0 | NULL | `ABSENCES_NEGATIVES` | mise a NULL |
| NbAbsences | non entier | NULL | `ABSENCES_NON_ENTIERES` | mise a NULL |
| NbAbsences | > NbSeances | NULL (NbSeances conserve) | `ABSENCES_SUP_SEANCES` | mise a NULL |

   `QualiteAssiduite`: `OK` si NbSeances et NbAbsences valides; sinon le code du premier probleme (SEANCES avant ABSENCES); `LIGNE_ABSENTE` si aucune ligne.
7. Dates (`DateSaisie`, `DateMAJ`, `DateExamen`, `DateInscription`): invalide -> NULL + `DATE_INVALIDE`; hors `[DateDebut;DateFin]` de la periode ->
   `DATE_HORS_PERIODE` (indicateur); inscription avant `DateEntree` -> `DATE_AVANT_ENTREE` (indicateur, ligne conservee).
8. `Imputation`: interdite dans l'ETL.

### Calculs (periodes cloturees uniquement)

- `NoteFinaleModule` = `0.30*NoteCC + 0.20*NoteTP + 0.50*NoteExamen` si les trois notes sont non NULL, sinon NULL. Aucun arrondi.
- Par inscription cloturee: `NbModulesAttendus` = nombre de modules du plan (filiere de l'etudiant, semestre de la periode);
  `NbModulesNoteFinale` = modules avec `NoteFinaleModule` non NULL; `CoefficientTotalAttendu` = somme des coefficients attendus.
- `CibleEligible = 1` si periode cloturee, `NbModulesAttendus > 0` et `NbModulesNoteFinale = NbModulesAttendus`. Alors
  `SommeNotesPonderees = SUM(NoteFinaleModule*Coefficient)`, `SommeCoefficients = SUM(Coefficient)`, `MoyenneSemestre = SommeNotesPonderees / SommeCoefficients`
  (division en BigNumber, 8 decimales), `DecisionHistorique = 'Admis'` si `SommeNotesPonderees >= 12 * SommeCoefficients`, sinon `'Non admis'`.
  La comparaison s'effectue sur les sommes exactes (BigNumber), pas sur la moyenne arrondie: la contrainte `CK_FactRes_Cible` la verifie.
- Sinon `CibleEligible = 0` et `SommeNotesPonderees`, `SommeCoefficients`, `MoyenneSemestre`, `DecisionHistorique` sont NULL (et regle `CIBLE_NON_CALCULABLE` journalisee, action `EXCLURE_APPRENTISSAGE`).
- Periode en cours: `IsHistorique = 0`, aucune decision, aucune moyenne, `CibleEligible = 0`.
- Agregats pre-examen (toutes periodes): `MoyenneCC` = `SUM(NoteCC*Coef)/SUM(Coef)` sur les modules ou NoteCC est non NULL (NULL si aucun); idem `MoyenneTP`;
  `TauxAbsence` = `SUM(NbAbsences)/SUM(NbSeances)` sur les modules ou les deux sont non NULL; `NbModulesCC/TP/Examen/Assiduite` = nombre de valeurs non NULL.

## 5. Grain des faits et generation des lignes

- `FactResultatSemestre`: 1 ligne par inscription retenue.
- `FactPerformanceModule`: pour chaque inscription retenue, 1 ligne par module du plan (DimModule ou `CodeFiliere` = filiere de l'etudiant et `CodeSemestre` = semestre de la periode),
  jointe en `LEFT JOIN` aux notes, assiduites et examens **nettoyes et dedoublonnes**. Une source absente donne des mesures NULL et la qualite `LIGNE_ABSENTE`.
- Les lignes source dont le module n'est pas au plan sont rejetees (`MODULE_NON_ATTENDU`).

## 6. Cles, lookups et references

| Cle metier | Cle substitut | Lookup | Echec |
|---|---|---|---|
| CodeFiliere | FiliereKey | DimFiliere.CodeFiliere | Etudiant rejete (`REF_FILIERE_INCONNUE`) |
| CodeEtudiant | EtudiantKey | DimEtudiant.CodeEtudiant | Inscription rejetee (`REF_ETUDIANT_INCONNU`) |
| CodeModule | ModuleKey | DimModule.CodeModule | Ligne rejetee (`REF_MODULE_INCONNU`) |
| CodePeriode | PeriodeKey | DimPeriode.CodePeriode | Inscription rejetee (`REF_PERIODE_INCONNUE`) |
| IDInscription | (degenere) | inscriptions retenues du lot | Mesure rejetee (`REF_INSCRIPTION_INCONNUE` ou `REF_INSCRIPTION_REJETEE` si l'inscription a ete rejetee) |

Les lookups se font sur des dimensions deja chargees (ordre section 7). Surrogate keys: `IDENTITY` generees par SQL Server; Pentaho n'insere jamais les cles.
Dimensions: upsert (Insert/Update ou Combination lookup) sur la cle metier UNIQUE (SCD type 1).

## 7. Ordre de chargement (job maitre)

1. Controle de rejeu (section 9) et creation du lot (`etl.BatchExecution`, statut `RUNNING`), journal des fichiers (`etl.SourceFileLog`: SHA-256 et lignes).
2. Staging des 8 sources (8 transformations independantes, rejouables seules).
3. Referentiels: `DimFiliere`, `DimPeriode`, puis `DimEtudiant` et `DimModule` (dependent de DimFiliere/Periodes pour la validation).
4. Transactionnel: inscriptions retenues, `FactPerformanceModule`, puis `FactResultatSemestre`.
5. Rejets et indicateurs ecrits dans `etl.RejectLog` au fil des transformations.
6. Controles de reconciliation (section 10) dans `etl.QualityControl`, puis `08_quality_checks.sql`.
7. Cloture: `SUCCESS` si tous les controles critiques passent, sinon `FAILED` (avec message).
`FactPrediction` est alimentee par une transformation separee, apres l'etape ML.

## 8. Gestion des rejets

Une ligne par evenement dans `etl.RejectLog`: `BatchID`, `SourceName` (nom de source, ou `DW` pour les constats derives), `SourceFile`, `SourceRowNumber`
(NULL pour un constat derive), `BusinessKey` (cle metier de la source; `IDInscription|CodeModule` pour une ligne attendue absente; `IDInscription` pour `CIBLE_NON_CALCULABLE`),
`ColumnName` (`*` pour une ligne entiere), `RawValue` (valeur brute, ou la ligne dupliquee de reference), `RuleCode`, `Action` (valeurs de `CK_RejectLog_Action`), `Description`.
Les actions autres que le rejet de ligne (mise a NULL, indicateur) sont journalisees aussi: le journal doit permettre de reconstruire chaque valeur modifiee.
Registre de reference: `01_Analyse/registre_anomalies.csv` (cle d'egalite: Source, RuleCode, BusinessKey, Column, ExcelRow).

## 9. Rejeu et anti double chargement

- `SourceSetHash` = SHA-256 de la concatenation ordonnee des 8 hashes de fichiers. Si un lot `SUCCESS` du meme `(BatchType, SourceSetHash)` existe, le job s'arrete sans rien charger
  (index unique filtre `UX_BatchExec_SuccessSourceSet`).
- Lot `FAILED` ou `RUNNING` abandonne: relance par un **nouveau** lot; les lignes staging et `RejectLog` de l'ancien lot ne sont pas reutilisees (staging indexe par `BatchID`).
- Les chargements DW sont des upserts sur des cles UNIQUE (`UQ_*`, `UX_FactPerf_ID*`): une relance ne cree aucun doublon, meme si le lot precedent a ete interrompu.
- Interdit: `TRUNCATE`/`DROP` des tables DW. Un nettoyage de staging se fait par `DELETE ... WHERE BatchID = <lot echoue>`.
- Fichiers sources: jamais modifies; leur hash est enregistre pour detecter un changement.

### Lot staging autonome P3.2

`Run-Staging.ps1` charge les huit classeurs dans un même lot, indépendant du pilote P3.1. `TR_00_STG_Lot_Complet.ktr` associe le nom `P3.2_STAGING_COMPLET` au lot et calcule le SHA-256 de la concaténation ASCII des huit hashes minuscules, dans l'ordre 01 à 08. L'empreinte canonique figure dans `BatchExecution.Message`. Le `SourceSetHash` du staging est le SHA-256 de `CampusPulse/STAGING/v1:` suivi de l'empreinte canonique en ASCII. Le futur job DW conserve ainsi sa propre clé de rejeu.

Un succès correspond aux huit écritures confirmées par Pan, aux effectifs du lot, à la traçabilité des lignes et aux contrôles d'anomalies des sources auditées. Le lot réussi journalise les huit hashes dans `etl.SourceFileLog`. Un rejeu des mêmes fichiers revérifie les contrôles sans charger. Une relance après échec ouvre un nouveau lot. Les traitements en aval doivent recevoir explicitement le `BatchID` du staging sélectionné et filtrer toutes leurs lectures sur cet identifiant.

Depuis la racine du projet, lancer `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Run-Staging.ps1`. Les journaux Pan se trouvent dans `03_Pentaho_ETL/logs`. Pour vérifier un lot dans SQL Server, utiliser `03_Pentaho_ETL/verification_staging.sql` avec son `BatchID`.

## 10. Effectifs attendus apres nettoyage (simulation)

| Cible | Effectif attendu | Detail |
|---|---|---|
| stg.Filieres / Etudiants / Modules / Periodes | 4 / 240 / 80 / 5 | = lignes brutes |
| stg.Inscriptions / Notes_CC_TP / Assiduite / Examens_Finaux | 1206 / 4805 / 4803 / 3842 | = lignes brutes |
| dw.DimFiliere | 4 | aucun rejet |
| dw.DimEtudiant | 240 | aucun rejet |
| dw.DimModule | 80 | aucun rejet |
| dw.DimPeriode | 5 | 4 cloturees, 1 en cours |
| Inscriptions retenues | 1200 | 1206 - 4 doublons exacts - 2 etudiants inconnus (S5) |
| dw.FactResultatSemestre | 1200 | 240 par periode; 960 historiques, 240 S5 |
| Notes retenues | 4800 | 4805 - 4 doublons - 1 inscription rejetee |
| Assiduites retenues | 4800 | 4803 - 3 doublons |
| Examens retenus | 3840 | 3842 - 2 doublons; aucun examen S5 dans les sources |
| dw.FactPerformanceModule | 4800 | 1200 inscriptions x 4 modules; 960 lignes S5 |
| dw.FactPrediction | 0 | etape ML |
| FactResultatSemestre.CibleEligible = 1 | 935 | Admis 358, Non admis 577 |
| Historiques non calculables | 25 | S1 11, S2 4, S3 6, S4 4 |
| Notes finales non NULL | 3815 | sur 3840 lignes historiques |
| QualiteCC: OK / MANQUANT / HORS_BAREME | 4788 / 9 / 3 | |
| QualiteTP: OK / ABS / HORS_BAREME | 4792 / 6 / 2 | |
| QualiteExamen: OK / ABS / HORS_BAREME / MANQUANT / NON_APPLICABLE | 3833 / 3 / 2 / 2 / 960 | |
| QualiteAssiduite: OK / ABSENCES_MANQUANTES / ABSENCES_SUP_SEANCES / ABSENCES_NEGATIVES | 4791 / 3 / 4 / 2 | |
| etl.RejectLog (lot complet) | 103 | voir ci-dessous |

Detail `etl.RejectLog` attendu (103): `DUP_EXACT` 13 (Inscriptions 4, Notes 4, Assiduite 3, Examens 2); `REF_ETUDIANT_INCONNU` 2; `REF_INSCRIPTION_REJETEE` 1;
`NOTE_MANQUANTE` 11 (CC 9, Examen 2); `NOTE_ABS` 9 (TP 6, Examen 3); `NOTE_HORS_BAREME` 7 (CC 3, TP 2, Examen 2); `ABSENCES_MANQUANTES` 3;
`ABSENCES_SUP_SEANCES` 4; `ABSENCES_NEGATIVES` 2; `DATE_AVANT_ENTREE` 26; `CIBLE_NON_CALCULABLE` 25.

Ces chiffres sont indicatifs de la version actuelle des sources. La reference executable reste `python 01_Analyse/audit_sources.py` (relire `audit_summary.json`).
Ils restent a confirmer par l'execution reelle de Pentaho: colonne `ValeurPentahoReelle` de `audit_qualite.xlsx`, feuille `Avant_Apres`, volontairement vide.

## 11. Controles de reconciliation (etl.QualityControl)

| Code | Controle | Attendu |
|---|---|---|
| RC01 | lignes staging par source = `RowsRead` du fichier | egalite |
| RC02 | lignes staging = retenues + rejetees (par source) | egalite |
| RC03 | `COUNT(dw.Dim*)` = effectifs section 10 | egalite |
| RC04 | `COUNT(FactResultatSemestre)` = inscriptions retenues; `COUNT(FactPerformanceModule)` = SUM(NbModulesAttendus) | egalite |
| RC05 | recalcul independant (SQL) de `SommeNotesPonderees` et de la decision | 0 ecart |
| RC06 | aucune decision/moyenne/note d'examen sur la periode en cours | 0 ligne |
| RC07 | lignes `RejectLog` = anomalies attendues par regle | egalite |
| RC08 | rejeu du meme lot: aucun doublon, effectifs inchanges | egalite |
Complete par `02_SQL_Server/08_quality_checks.sql` (QC01 a QC13).
