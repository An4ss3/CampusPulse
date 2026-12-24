# Modele dimensionnel CampusPulseDW

Diagramme: `diagramme_dw.mmd` (Mermaid `erDiagram`, a visualiser dans VS Code ou mermaid.live).

## Choix: constellation simple

Trois faits de grains differents partagent des dimensions conformes. Une etoile unique est impossible: les grains
(inscription x module, inscription, inscription x modele x execution) ne se melangent pas sans double comptage.

| Fait | Grain | Contenu | Role |
|---|---|---|---|
| `dw.FactPerformanceModule` | inscription x module attendu | NoteCC, NoteTP, NoteExamen, NoteFinaleModule, NbSeances, NbAbsences, TauxAbsence (colonne calculee), coefficient applicable, indicateurs de qualite | Observe |
| `dw.FactResultatSemestre` | inscription (etudiant x periode) | SommeNotesPonderees, SommeCoefficients, MoyenneSemestre, DecisionHistorique, CibleEligible, agregats pre-examen (MoyenneCC, MoyenneTP, TauxAbsence), compteurs de completude | Observe |
| `dw.FactPrediction` | inscription x version de modele x execution | ClassePredite, ProbabiliteAdmis, ScoreConfiance, MoyennePredite, DatePrediction | Predit (jamais melange aux observes) |

| Dimension | Cle metier (UNIQUE) | Attributs / hierarchie |
|---|---|---|
| `dw.DimEtudiant` | CodeEtudiant | Ville, TypeBac, DateEntree |
| `dw.DimFiliere` | CodeFiliere | Departement > Filiere |
| `dw.DimModule` | CodeModule | Semestre > Module, Coefficient, Credits |
| `dw.DimPeriode` | CodePeriode | Annee universitaire > Semestre > Periode, Statut, PeriodeOrdre |

Dimensions degenerees: `IDInscription` (dans les trois faits).

## Decisions et justifications

1. **Pas de relation entre dimensions.** `CodeFiliere` n'est qu'un attribut texte dans DimEtudiant et DimModule.
   Chaque fait porte directement `FiliereKey`. Power BI n'aura qu'un seul chemin de filtrage Fait -> Dimension.
2. **Pas de DimInscription.** L'inscription porte uniquement des identifiants (degeneres) et des statuts: une dimension n'apporterait rien.
3. **Pas de membre "inconnu".** Aucune ligne technique inseree. Toute reference introuvable est rejetee par Pentaho et tracee dans `etl.RejectLog`.
4. **Fait cree pour chaque module attendu**, meme sans ligne source (qualite `LIGNE_ABSENTE`). Le grain est ainsi stable et les moyennes ne dependent pas de lignes manquantes.
5. **Valeurs invalides = NULL + code qualite** (`OK`, `MANQUANT`, `ABS`, `NON_NUMERIQUE`, `HORS_BAREME`, `LIGNE_ABSENTE`, `NON_APPLICABLE`). Un CHECK impose la coherence note/qualite.
6. **Moyenne non calculable => NULL.** `CibleEligible = 0`. Pas d'imputation, pas de moyenne partielle comme cible.
7. **Decision exacte.** La decision se verifie sur `SommeNotesPonderees >= 12 * SommeCoefficients` (CHECK), jamais sur une moyenne arrondie.
8. **Aucune decision pour les periodes en cours.** CHECK: `IsHistorique = 0` impose `CibleEligible = 0` et toutes les cibles NULL.
9. **Cles substituts** `int IDENTITY` pour les dimensions et faits de resultat, `bigint` pour les faits de volume potentiel.
10. **Colonnes calculees persistantes**: `NumeroSemestre`, `IsCloturee`, `PeriodeOrdre`, `TauxAbsence`.

## Contraintes qui garantissent les regles

- `NoteFinaleModule` = 0.30*CC + 0.20*TP + 0.50*Exam a 1e-6 pres, NULL si l'une des trois notes est NULL (`CK_FactPerf_NoteFinale`).
- Notes dans [0;20], `NbAbsences` dans [0; NbSeances], `NbSeances` > 0.
- Grain: `UQ_FactPerf_Grain (IDInscription, ModuleKey)`, `UQ_FactRes_Inscription`, `UX_FactRes_EtudiantPeriode`, `UQ_FactPred_Grain`.
- Idempotence ETL: `UX_FactPerf_IDNote/IDAssiduite/IDExamen` (index uniques filtres), `UX_BatchExec_SuccessSourceSet` (pas de 2e lot SUCCESS pour le meme jeu de fichiers).
- Chaque table staging/dw reference `etl.BatchExecution` (tracabilite du lot).

## Vues de lecture (schema `dw`)

| Vue | Usage |
|---|---|
| `vw_PerformanceModule` | Analyse des performances par module |
| `vw_ResultatSemestre` | Resultats semestriels observes, avec `StatutResultat` |
| `vw_Assiduite` | Analyse de l'assiduite |
| `vw_ML_Historique_Features` | Variables disponibles avant examen, periodes cloturees |
| `vw_ML_Historique_Cibles` | Cibles historiques (`Cible_*`), a joindre par `IDInscription`; filtrer `Cible_Eligible = 1` |
| `vw_ML_Modules_PreExamen` | Variables module (CC, TP, assiduite), sans examen ni note finale |
| `vw_ML_S5_Features` | Memes colonnes que l'historique, periode en cours, aucune cible |
| `vw_Predictions`, `vw_Predictions_Courantes` | Predictions seules (`TypeValeur = 'PREDIT'`) |

## Limites connues

- `PeriodeOrdre` et le test temporel dependent des 4 periodes cloturees uniquement.
- `NumeroSemestre` est une variable ML possible, mais S5 est hors de la plage d'apprentissage S1-S4: a traiter avec prudence en phase ML.
- Les scripts sont des scripts de creation (rejouables), pas de migration. Toute evolution ulterieure demandera un script ALTER dedie.

