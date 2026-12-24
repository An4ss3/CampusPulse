# ETL_VALIDATION - CampusPulse DW

Généré automatiquement par `03_Pentaho_ETL/validation/run_validation.py` le 2026-12-23T22:35:32, à partir de SQL Server et du journal Kitchen `CampusPulse-livraison.log` (statut DW du journal : SKIPPED).

Lot staging utilisé : **4** (P3.2_STAGING_COMPLET). Lot DW validé : **9** (P3.3_DW_COMPLET).
Résultat : **55 contrôles PASS, 0 FAIL, 0 non exécutés**.

## Lots

| BatchID | Job | Statut | Message |
|---|---|---|---|
| 1 | P3.1_TR_01_STG_Filieres | SUCCESS |  |
| 2 | P3.2_STAGING_COMPLET | FAILED | SourceSetSHA256=12aff75b93d9651f6c721df320d8ce28efbf21bedb0490caf46b3ccd6775edc5; staging failed. See Run-Staging log and QualityControl. |
| 3 | P3.2_STAGING_COMPLET | FAILED | SourceSetSHA256=12aff75b93d9651f6c721df320d8ce28efbf21bedb0490caf46b3ccd6775edc5; staging failed. See Run-Staging log and QualityControl. |
| 4 | P3.2_STAGING_COMPLET | SUCCESS | SourceSetSHA256=12aff75b93d9651f6c721df320d8ce28efbf21bedb0490caf46b3ccd6775edc5; staging only |
| 5 | P3.3_DW_COMPLET | FAILED | STAGING_BATCH_ID=4; SourceSetSHA256=12aff75b93d9651f6c721df320d8ce28efbf21bedb0490caf46b3ccd6775edc5; controles=7; echecs=0; ECHEC: lot de developpeme |
| 6 | P3.3_DW_COMPLET | FAILED | STAGING_BATCH_ID=4; SourceSetSHA256=12aff75b93d9651f6c721df320d8ce28efbf21bedb0490caf46b3ccd6775edc5; controles=7; echecs=0; ECHEC: echec d'une etape  |
| 7 | P3.3_DW_COMPLET | FAILED | STAGING_BATCH_ID=4; SourceSetSHA256=12aff75b93d9651f6c721df320d8ce28efbf21bedb0490caf46b3ccd6775edc5; controles=7; echecs=0; ECHEC: echec d'une etape  |
| 8 | P3.3_DW_COMPLET | FAILED | STAGING_BATCH_ID=4; SourceSetSHA256=12aff75b93d9651f6c721df320d8ce28efbf21bedb0490caf46b3ccd6775edc5; controles=7; echecs=0; ECHEC: incident simule (S |
| 9 | P3.3_DW_COMPLET | SUCCESS | STAGING_BATCH_ID=4; SourceSetSHA256=12aff75b93d9651f6c721df320d8ce28efbf21bedb0490caf46b3ccd6775edc5; controles=54; echecs=0; DW charge |
| 10 | P4_INTEGRATION_PREDICTIONS | SUCCESS | CSV_SHA256=f54c5457234f0073b931f9a6687d7baf56d313bfd497553426c12f4c1d66fe7a; FICHIER=predictions_s5.csv; DW_BATCH_ID=9; HISTO_CHECKSUM=1849410373/1643 |
| 11 | P4_INTEGRATION_PREDICTIONS | FAILED | CSV_SHA256=d635e779aa8c9b6535e7e9834613bac81399368b6be117060d66c044d2388473; FICHIER=predictions_s5_corrompu.csv; DW_BATCH_ID=9; HISTO_CHECKSUM=184941 |

## Effectifs

| Table | Lignes |
|---|---|
| stg.Filieres (lot 4) | 4 |
| stg.Etudiants (lot 4) | 240 |
| stg.Modules (lot 4) | 80 |
| stg.Periodes (lot 4) | 5 |
| stg.Inscriptions (lot 4) | 1206 |
| stg.Notes_CC_TP (lot 4) | 4805 |
| stg.Assiduite (lot 4) | 4803 |
| stg.Examens_Finaux (lot 4) | 3842 |
| **staging total** | **14985** |
| dw.DimFiliere | 4 |
| dw.DimEtudiant | 240 |
| dw.DimModule | 80 |
| dw.DimPeriode | 5 |
| dw.FactPerformanceModule | 4800 |
| dw.FactResultatSemestre | 1200 |
| dw.FactPrediction | 240 |

## Résultats par période

| Période | Inscriptions | Historiques | Éligibles | Admis | Non admis |
|---|---|---|---|---|---|
| P2425S1 | 240 | 240 | 229 | 77 | 152 |
| P2425S2 | 240 | 240 | 236 | 87 | 149 |
| P2526S3 | 240 | 240 | 234 | 100 | 134 |
| P2526S4 | 240 | 240 | 236 | 94 | 142 |
| P2627S5 | 240 | 0 | 0 | 0 | 0 |

## Rejets et indicateurs (etl.RejectLog, lot 9 : 103 lignes)

| Source | Règle | Action | Lignes |
|---|---|---|---|
| Assiduite | ABSENCES_MANQUANTES | CONSERVER_AVEC_INDICATEUR | 3 |
| Assiduite | ABSENCES_NEGATIVES | METTRE_A_NULL | 2 |
| Assiduite | ABSENCES_SUP_SEANCES | METTRE_A_NULL | 4 |
| Assiduite | DUP_EXACT | REJETER_LIGNE | 3 |
| DW | CIBLE_NON_CALCULABLE | EXCLURE_APPRENTISSAGE | 25 |
| Examens_Finaux | DUP_EXACT | REJETER_LIGNE | 2 |
| Examens_Finaux | NOTE_ABS | METTRE_A_NULL | 3 |
| Examens_Finaux | NOTE_HORS_BAREME | METTRE_A_NULL | 2 |
| Examens_Finaux | NOTE_MANQUANTE | CONSERVER_AVEC_INDICATEUR | 2 |
| Inscriptions | DATE_AVANT_ENTREE | CONSERVER_AVEC_INDICATEUR | 26 |
| Inscriptions | DUP_EXACT | REJETER_LIGNE | 4 |
| Inscriptions | REF_ETUDIANT_INCONNU | REJETER_LIGNE | 2 |
| Notes_CC_TP | DUP_EXACT | REJETER_LIGNE | 4 |
| Notes_CC_TP | NOTE_ABS | METTRE_A_NULL | 6 |
| Notes_CC_TP | NOTE_HORS_BAREME | METTRE_A_NULL | 5 |
| Notes_CC_TP | NOTE_MANQUANTE | CONSERVER_AVEC_INDICATEUR | 9 |
| Notes_CC_TP | REF_INSCRIPTION_REJETEE | REJETER_LIGNE_CASCADE | 1 |

## Contrôles automatiques

| Code | Famille | Contrôle | Attendu | Réel | Statut |
|---|---|---|---|---|---|
| T01 | Sources | Presence des huit sources Excel | 8 | 8 | PASS |
| T02 | Sources | Sources inchangees (SHA-256 = audit = SourceFileLog du lot staging) | 8 | 8 | PASS |
| T03_Filieres | Volumetrie | stg.Filieres lot 4 | 4 | 4 | PASS |
| T03_Etudiants | Volumetrie | stg.Etudiants lot 4 | 240 | 240 | PASS |
| T03_Modules | Volumetrie | stg.Modules lot 4 | 80 | 80 | PASS |
| T03_Periodes | Volumetrie | stg.Periodes lot 4 | 5 | 5 | PASS |
| T03_Inscriptions | Volumetrie | stg.Inscriptions lot 4 | 1206 | 1206 | PASS |
| T03_Notes_CC_TP | Volumetrie | stg.Notes_CC_TP lot 4 | 4805 | 4805 | PASS |
| T03_Assiduite | Volumetrie | stg.Assiduite lot 4 | 4803 | 4803 | PASS |
| T03_Examens_Finaux | Volumetrie | stg.Examens_Finaux lot 4 | 3842 | 3842 | PASS |
| T03_TOTAL | Volumetrie | Total staging lot 4 | 14985 | 14985 | PASS |
| T04_ABS | Volumetrie | Valeurs ABS conservees en staging | 9 | 9 | PASS |
| T04_VIDES | Volumetrie | Cellules de mesure vides conservees en staging | 14 | 14 | PASS |
| T05_dw.DimFiliere | Volumetrie | Effectif dw.DimFiliere | 4 | 4 | PASS |
| T05_dw.DimEtudiant | Volumetrie | Effectif dw.DimEtudiant | 240 | 240 | PASS |
| T05_dw.DimModule | Volumetrie | Effectif dw.DimModule | 80 | 80 | PASS |
| T05_dw.DimPeriode | Volumetrie | Effectif dw.DimPeriode | 5 | 5 | PASS |
| T05_dw.FactPerformanceModule | Volumetrie | Effectif dw.FactPerformanceModule | 4800 | 4800 | PASS |
| T05_dw.FactResultatSemestre | Volumetrie | Effectif dw.FactResultatSemestre | 1200 | 1200 | PASS |
| T05_dw.FactPrediction | Volumetrie | Lignes dw.FactPrediction chargees par le lot DW | 0 | 0 | PASS |
| T06 | Integrite | Faits orphelins (cle substitut sans dimension) | 0 | 0 | PASS |
| T07 | Integrite | Performances sans resultat semestriel | 0 | 0 | PASS |
| T08 | Integrite | Coherence filiere/periode/etudiant entre les deux faits | 0 | 0 | PASS |
| T09 | Integrite | Module hors plan d'etudes (filiere x semestre) | 0 | 0 | PASS |
| T10 | Unicite | Doublons de cles metier (4 dimensions, 2 faits, IDNote) | 0 | 0 | PASS |
| T11 | Mesures | Notes hors [0;20] dans le DW | 0 | 0 | PASS |
| T12 | Mesures | ABS convertis en 0 (qualite ABS avec note non NULL) | 0 | 0 | PASS |
| T13 | Mesures | Absences incoherentes (negatives ou > seances) | 0 | 0 | PASS |
| T14 | Mesures | Repartition des codes qualite = contrat (section 10) | voir CONTROLES_DW.csv | idem | PASS |
| T15 | Calculs | NoteFinaleModule = 0.30 CC + 0.20 TP + 0.50 Examen (exact) | 0 | 0 | PASS |
| T16 | Calculs | Eligibilite de la cible recalculee | 0 | 0 | PASS |
| T17 | Calculs | SUM(NoteFinale x Coef) et SUM(Coef) recalcules (exact) | 0 | 0 | PASS |
| T18 | Calculs | MoyenneSemestre = somme ponderee / somme des coefficients | 0 | 0 | PASS |
| T19 | Calculs | Seuil 12 : Admis ssi somme ponderee >= 12 x somme coef (sans arrondi) | 0 | 0 | PASS |
| T19b | Calculs | Aucune decision fondee sur une moyenne arrondie (cas 11.995..11.9999) | 0 | 0 | PASS |
| T20 | S5 | Aucun resultat final, moyenne ou note d'examen pour S5 | 0 | 0 | PASS |
| T21 | S5 | Inscriptions S5 disponibles dans FactResultatSemestre | 240 | 240 | PASS |
| T22 | S5 | Inscriptions S5 avec variables explicatives (MoyenneCC non NULL) | 240 | 240 | PASS |
| T23 | Calculs | Resultats historiques eligibles / admis / non admis / non calculables | 935/358/577/25 | 935/358/577/25 | PASS |
| T24 | Vues ML | Aucune colonne cible dans les vues de variables explicatives | 0 | 0 | PASS |
| T25 | Vues ML | Volumes vues ML (features hist./cibles hist./S5/modules pre-examen) | 960/960/240/4800 | 960/960/240/4800 | PASS |
| T26 | Vues ML | Cibles eligibles exposees = 935 ; S5 absent des cibles | 935/0 | 935/0 | PASS |
| T27 | Audit | etl.RejectLog du lot DW = registre d'anomalies de l'audit (source, regle, cle, colonne, ligne, action) | 103 | 103 | PASS |
| T28 | Audit | Valeurs brutes tracees = valeurs brutes de l'audit | 0 | 0 | PASS |
| T29 | Audit | Resultats par inscription = simulation de l'audit (decision, somme, eligibilite, MoyenneCC, TauxAbsence) | 0 | 0 | PASS |
| T30 | Audit | Controles Pentaho etl.QualityControl du lot 9 tous PASS | 54 | 54 | PASS |
| T31 | Lots | Faits et dimensions charges par le lot DW SUCCESS | 0 | 0 | PASS |
| T32 | Lots | Pilote P3.1 (BatchID=1) preserve : SUCCESS, 4 lignes, jamais lu par le DW | SUCCESS/4/1 | SUCCESS/4/1 | PASS |
| T33 | Lots | Chaque rejet trace une ligne du lot staging 4 (aucune ligne d'un autre lot) | 0 | 0 | PASS |
| T34 | Lots | Un seul lot staging et un seul lot DW SUCCESS pour ces sources | 1/1 | 1/1 | PASS |
| T35 | Lots | Aucun lot reste RUNNING | 0 | 0 | PASS |
| T36 | Rejeu | Rejeu complet : staging SKIPPED, DW SKIPPED, aucun nouveau lot, tables DW identiques (lignes et checksums) | True | True | PASS |
| T37 | Rejeu | Reprise apres incident : lot FAILED avec donnees deja chargees, puis nouveau lot SUCCESS sans doublon | True | True | PASS |
| T38 | Pentaho | Transformations et jobs XML valides | 0 | 0 | PASS |
| T39 | Pentaho | Aucune etape 'Execute SQL script' (chargements par etapes natives) | 0 | 0 | PASS |

## Contrôles Pentaho (etl.QualityControl, lot 9)

| Code | Attendu | Réel | Statut |
|---|---|---|---|
| PRE01_STG_SUCCESS | 1 | 1 | PASS |
| PRE02_DW_RUNNING | 1 | 1 | PASS |
| PRE03_SOURCES_8 | 8 | 8 | PASS |
| PRE04_STG_ROWS | 14985 | 14985 | PASS |
| PRE05_ROWSREAD | 14985 | 14985 | PASS |
| PRE06_STG_QC_FAIL | 0 | 0 | PASS |
| PRE07_PILOTE_EXCLU | 0 | 0 | PASS |
| RC01_ROWSREAD | 14985 | 14985 | PASS |
| RC02_Assiduite | 4803 | 4803 | PASS |
| RC02_Assiduite_RETENUES | 4800 | 4800 | PASS |
| RC02_Etudiants | 240 | 240 | PASS |
| RC02_Examens_Finaux | 3842 | 3842 | PASS |
| RC02_Examens_Finaux_RETENUES | 3840 | 3840 | PASS |
| RC02_Filieres | 4 | 4 | PASS |
| RC02_Inscriptions | 1206 | 1206 | PASS |
| RC02_Inscriptions_RETENUES | 1200 | 1200 | PASS |
| RC02_Modules | 80 | 80 | PASS |
| RC02_Notes_CC_TP | 4805 | 4805 | PASS |
| RC02_Notes_CC_TP_RETENUES | 4800 | 4800 | PASS |
| RC02_Periodes | 5 | 5 | PASS |
| RC03_DimEtudiant | 240 | 240 | PASS |
| RC03_DimFiliere | 4 | 4 | PASS |
| RC03_DimModule | 80 | 80 | PASS |
| RC03_DimPeriode | 5 | 5 | PASS |
| RC04_FactPerf | 4800 | 4800 | PASS |
| RC04_FactPerf_4800 | 4800 | 4800 | PASS |
| RC04_FactResultat | 1200 | 1200 | PASS |
| RC04_LotFaits | 0 | 0 | PASS |
| RC05_DECISION | 0 | 0 | PASS |
| RC05_NOTEFINALE | 0 | 0 | PASS |
| RC05_SOMME | 0 | 0 | PASS |
| RC06_ADMIS | 358 | 358 | PASS |
| RC06_ELIGIBLES | 935 | 935 | PASS |
| RC06_HIST_960 | 960 | 960 | PASS |
| RC06_NON_ADMIS | 577 | 577 | PASS |
| RC06_NOTES_FINALES | 3815 | 3815 | PASS |
| RC06_S5 | 0 | 0 | PASS |
| RC06_S5_240 | 240 | 240 | PASS |
| RC07_ABSENCES_MANQUANTES | 3 | 3 | PASS |
| RC07_ABSENCES_NEGATIVES | 2 | 2 | PASS |
| RC07_ABSENCES_SUP_SEANCES | 4 | 4 | PASS |
| RC07_CIBLE_NON_CALCULABLE | 25 | 25 | PASS |
| RC07_DATE_AVANT_ENTREE | 26 | 26 | PASS |
| RC07_DUP_EXACT | 13 | 13 | PASS |
| RC07_NOTE_ABS | 9 | 9 | PASS |
| RC07_NOTE_HORS_BAREME | 7 | 7 | PASS |
| RC07_NOTE_MANQUANTE | 11 | 11 | PASS |
| RC07_REF_ETUDIANT_INCONNU | 2 | 2 | PASS |
| RC07_REF_INSCRIPTION_REJETEE | 1 | 1 | PASS |
| RC07_TOTAL | 103 | 103 | PASS |
| RC08_DOUBLON_PERF | 0 | 0 | PASS |
| RC08_DOUBLON_RES | 0 | 0 | PASS |
| RC08_ORPHELINS | 0 | 0 | PASS |
| RC08_PREDICTION_VIDE | 0 | 0 | PASS |

## Écarts et justification

- Inscriptions : 1206 lignes staging = 1200 retenues + 4 doublons exacts + 2 étudiants inconnus (codes absents du référentiel, inscriptions S5). Les 240 inscriptions S5 restent disponibles car les deux rejetées sont des lignes en surplus.
- Notes : 4805 = 4800 + 4 doublons exacts + 1 note rattachée à une inscription rejetée (REF_INSCRIPTION_REJETEE, rejet en cascade).
- Assiduité : 4803 = 4800 + 3 doublons exacts. Examens : 3842 = 3840 + 2 doublons exacts ; aucun examen S5.
- 25 inscriptions historiques sans moyenne : au moins une note finale de module manquante (note vide, ABS ou hors barème). Aucune imputation : CibleEligible = 0, décision NULL (CIBLE_NON_CALCULABLE).
- Aucun effectif n'a été forcé : toutes les valeurs ci-dessus sont lues dans SQL Server après exécution Pentaho.
