# Regles qualite CampusPulse

Fichier genere par `01_Analyse/audit_sources.py` a partir du catalogue `RULES`. Ne pas editer a la main.

## Principes

1. Les fichiers Excel ne sont jamais modifies. Toute correction est appliquee par Pentaho entre staging et DW.
2. Cinq types d'action: **CORRIGER** (deterministe, sans perte), **REJETER_LIGNE** (ligne tracee dans `etl.RejectLog`), **METTRE_A_NULL** (mesure invalide, ligne conservee, valeur brute tracee), **CONSERVER_AVEC_INDICATEUR** (colonne qualite), **EXCLURE_APPRENTISSAGE** (cible non calculable).
3. Imputation: interdite dans le DW. Reservee au pipeline ML (variables explicatives uniquement, jamais les cibles).
4. ABS n'est jamais transforme en 0.
5. La moyenne semestrielle n'est calculee que si tous les modules attendus ont une note finale valide (CC, TP et examen valides). Sinon `MoyenneSemestre` et `DecisionHistorique` restent NULL.
6. Les inscriptions S5 valides sont conservees meme si des variables explicatives manquent. Aucune decision historique n'est attribuee a S5.

## Catalogue des regles

| Code | Severite | Action | Description | Justification | Occurrences (simulation) |
|---|---|---|---|---|---|
| `ESPACES_PARASITES` | Mineure | CORRIGER | Espaces en debut/fin de valeur texte | Correction deterministe (TRIM) sans perte d'information. | 0 |
| `CHAMP_OBLIGATOIRE_NULL` | Majeure | REJETER_LIGNE | Cle ou champ obligatoire vide | Une ligne sans cle ou sans reference ne peut pas etre rattachee. | 0 |
| `ATTRIBUT_MANQUANT` | Mineure | CONSERVER_AVEC_INDICATEUR | Attribut descriptif vide | Conserve; l'attribut reste NULL, aucune valeur inventee. | 0 |
| `DUP_EXACT` | Majeure | REJETER_LIGNE | Doublon exact (toutes colonnes identiques) | On conserve la premiere occurrence, les copies sont rejetees (idempotence). | 13 |
| `DUP_KEY` | Majeure | REJETER_LIGNE | Doublon sur cle metier avec contenu different | Conflit non arbitrable automatiquement: premiere occurrence conservee, suivantes rejetees et tracees. | 0 |
| `DUP_KEY_NATURELLE` | Majeure | REJETER_LIGNE | Doublon sur cle naturelle (ex. etudiant x periode, inscription x module) | Garantit le grain de la table de faits. | 0 |
| `REF_FILIERE_INCONNUE` | Majeure | REJETER_LIGNE | Code filiere absent du referentiel Filieres | Impossible de rattacher a la dimension filiere. | 0 |
| `REF_SEMESTRE_INCONNU` | Majeure | REJETER_LIGNE | Semestre du module absent de Periodes | Module non rattachable a un semestre. | 0 |
| `REF_ETUDIANT_INCONNU` | Majeure | REJETER_LIGNE | Etudiant de l'inscription absent de Etudiants | Pas de lookup possible vers DimEtudiant; rejet pour garder l'integrite referentielle. | 2 |
| `REF_PERIODE_INCONNUE` | Majeure | REJETER_LIGNE | Periode de l'inscription absente de Periodes | Pas de lookup possible vers DimPeriode. | 0 |
| `REF_INSCRIPTION_INCONNUE` | Majeure | REJETER_LIGNE | Inscription absente de Inscriptions | Ligne orpheline. | 0 |
| `REF_INSCRIPTION_REJETEE` | Majeure | REJETER_LIGNE_CASCADE | Inscription parente rejetee par une autre regle | Rejet en cascade: une mesure sans inscription valide ne peut pas etre chargee. | 1 |
| `REF_MODULE_INCONNU` | Majeure | REJETER_LIGNE | Module absent de Modules (ou module rejete) | Pas de lookup possible vers DimModule. | 0 |
| `MODULE_NON_ATTENDU` | Majeure | REJETER_LIGNE | Module hors du plan d'etudes attendu (filiere de l'etudiant, semestre de la periode) | Hors grain attendu inscription x module. | 0 |
| `COEFFICIENT_INVALIDE` | Majeure | REJETER_LIGNE | Coefficient non numerique, non entier ou <= 0 | La moyenne ponderee est incalculable sans coefficient fiable. | 0 |
| `CREDITS_INVALIDES` | Mineure | METTRE_A_NULL | Credits non numeriques ou <= 0 | Les credits n'entrent pas dans la moyenne: mesure mise a NULL, module conserve. | 0 |
| `CODE_MODULE_INCOHERENT` | Mineure | CONSERVER_AVEC_INDICATEUR | Code module incoherent avec filiere/semestre declares | Signalement uniquement; les colonnes declarees font foi. | 0 |
| `PERIODE_DATES_INVALIDES` | Majeure | REJETER_LIGNE | Dates de periode invalides ou DateDebut > DateFin | Periode inutilisable. | 0 |
| `STATUT_PERIODE_INVALIDE` | Majeure | REJETER_LIGNE | Statut de periode hors {Cloturee, En_cours} | Le statut pilote la disponibilite des examens et des cibles. | 0 |
| `PERIODE_INCOHERENTE` | Mineure | CONSERVER_AVEC_INDICATEUR | Code periode/semestre/annee incoherents | Signalement uniquement. | 0 |
| `DATE_INVALIDE` | Mineure | METTRE_A_NULL | Date non interpretable (AAAA-MM-JJ attendu) | Colonne de date mise a NULL, ligne conservee. | 0 |
| `DATE_HORS_PERIODE` | Mineure | CONSERVER_AVEC_INDICATEUR | Date hors de l'intervalle de la periode | Incoherence temporelle signalee, ligne conservee. | 0 |
| `DATE_AVANT_ENTREE` | Mineure | CONSERVER_AVEC_INDICATEUR | Inscription anterieure a la date d'entree de l'etudiant | Incoherence temporelle signalee, ligne conservee. | 26 |
| `STATUT_INSCRIPTION_INVALIDE` | Mineure | CONSERVER_AVEC_INDICATEUR | Statut d'inscription different de 'Inscrit' | Signalement uniquement. | 0 |
| `NOTE_MANQUANTE` | Majeure | CONSERVER_AVEC_INDICATEUR | Note vide | La mesure reste NULL (jamais 0). Le resultat semestriel concerne devient non calculable. | 11 |
| `NOTE_ABS` | Majeure | METTRE_A_NULL | Valeur textuelle ABS dans une note | ABS (absent) n'est pas 0: mesure NULL + qualite 'ABS'. Decision pedagogique a valider. | 9 |
| `NOTE_NON_NUMERIQUE` | Majeure | METTRE_A_NULL | Texte non numerique dans une note (hors ABS) | Mesure NULL, valeur brute tracee. | 0 |
| `NOTE_HORS_BAREME` | Majeure | METTRE_A_NULL | Note numerique hors [0;20] | Valeur impossible: mesure NULL, pas d'ecretage (ne pas inventer une note). | 7 |
| `SEANCES_INVALIDE` | Majeure | METTRE_A_NULL | NbSeances vide, non entier ou <= 0 | Taux d'absence incalculable: NbSeances NULL. | 0 |
| `ABSENCES_MANQUANTES` | Mineure | CONSERVER_AVEC_INDICATEUR | NbAbsences vide | NULL conserve: une absence inconnue n'est pas zero absence. | 3 |
| `ABSENCES_NEGATIVES` | Majeure | METTRE_A_NULL | NbAbsences < 0 | Valeur impossible: NULL. | 2 |
| `ABSENCES_NON_ENTIERES` | Majeure | METTRE_A_NULL | NbAbsences non entier | Valeur impossible: NULL. | 0 |
| `ABSENCES_SUP_SEANCES` | Majeure | METTRE_A_NULL | NbAbsences > NbSeances | Incoherence: NbAbsences NULL, NbSeances conserve. | 4 |
| `EXAMEN_SEMESTRE_EN_COURS` | Majeure | REJETER_LIGNE | Examen final present pour un semestre non cloture | Interdit par le cahier (S5 sans note finale); protege contre la fuite d'information. | 0 |
| `LIGNE_ATTENDUE_ABSENTE` | Majeure | CONSERVER_AVEC_INDICATEUR | Ligne attendue (inscription x module) absente de la source | Ligne de fait creee avec mesures NULL et qualite LIGNE_ABSENTE. | 0 |
| `AUCUN_MODULE_ATTENDU` | Majeure | CONSERVER_AVEC_INDICATEUR | Aucun module au plan d'etudes pour (filiere, semestre) | Inscription conservee, resultat non calculable. | 0 |
| `CIBLE_NON_CALCULABLE` | Majeure | EXCLURE_APPRENTISSAGE | Moyenne semestrielle non calculable de facon fiable (note finale manquante) | Pas d'imputation de la cible: MoyenneSemestre et decision NULL, exclue de l'apprentissage ML. | 25 |

## Formules obligatoires

- `NoteFinaleModule = 0.30*NoteCC + 0.20*NoteTP + 0.50*NoteExamen` (aucun arrondi, periodes cloturees uniquement, les trois notes doivent etre valides).
- `MoyenneSemestre = SUM(NoteFinaleModule*Coefficient) / SUM(Coefficient)`.
- `Admis` si `SommeNotesPonderees >= 12 * SommeCoefficients` (comparaison exacte, equivalent a moyenne >= 12 sans arrondi), sinon `Non admis`.
- Eligibilite de la cible: `CibleEligible = 1` si periode cloturee et tous les modules attendus ont une note finale.

## Decisions a faire valider

1. ABS en TP ou examen: traite comme valeur manquante (NULL) et non comme 0; la moyenne devient non calculable. Alternative pedagogique possible: ABS = 0, non retenue sans accord.
2. Moyenne partielle (modules disponibles seulement): non retenue, cible non fiable.
3. Note hors bareme: NULL, sans ecretage a 20.
4. Doublon exact: premiere occurrence conservee. Doublon sur cle avec contenu different: premiere occurrence conservee et rejets traces.
5. Lignes de fait creees pour chaque inscription x module attendu, meme sans ligne source (mesures NULL, qualite `LIGNE_ABSENTE`).
