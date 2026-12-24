# CampusPulse · Data mining F et G

Le programme entraîne et évalue des modèles à l’échelle d’une inscription étudiant-période. Les données sont fictives. Les huit classeurs et les règles de `01_Analyse/audit_sources.py` servent à la simulation locale en mémoire. Les quatre vues ML alimentent le mode SQL Server par des requêtes de lecture.

## Exécuter dans PowerShell Windows

Depuis la racine du projet avec l’environnement `.venv` existant :

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\06_DataMining\run_ml.ps1 -Mode local
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\06_DataMining\run_ml.ps1 -Mode sql
& .\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider --confcutdir=tests/datamining tests/datamining
```

Le mode SQL utilise le pilote ODBC 18, l’authentification Windows intégrée et `tcp:localhost,1433` sur `CampusPulseDW`. L’option `-Server` permet de changer l’instance. Le certificat est considéré comme fiable pour le serveur local. Lancer ce mode après le chargement complet et validé des dimensions et faits, sur un DW stable pendant les quatre lectures. Le contrôle de parité compare par inscription les identifiants de rapprochement, les entrées du modèle, l’éligibilité et les cibles. Il écrit `results/sql/rapprochement_dw_local.csv` et son bilan JSON. Un écart arrête l’exécution avant la sélection et la production de nouvelles prédictions.

## Protocole et résultats

- S1→S2 puis S1–S2→S3 pour sélectionner les modèles. Le macro-F1 moyen guide le choix de la famille de classification. La MAE moyenne guide celui de la famille de régression. Les hyperparamètres sont fixés dans `src/modeling.py` et la graine vaut 2026.
- S4 sert de test final après verrouillage des deux choix. Les modèles retenus sont réajustés sur S1–S4 pour produire les prévisions S5. L’ajustement du prétraitement est répété au sein de chaque entraînement.
- `rapport_evaluation.md` décrit l’exécution locale provisoire. `results/<mode>/` contient le rapport du mode, les comparatifs, les métriques par classe, les matrices et l’analyse des erreurs. `figures/<mode>/` contient les PNG à 300 dpi et la page de restitution S5 en PDF.
- `models/<mode>/` contient deux pipelines joblib ajustés sur S1–S4. Les versions des bibliothèques, les empreintes des sources et du code et la clé d’exécution figurent dans `results/<mode>/resultats.json`. Charger uniquement ces modèles de confiance, avec des versions compatibles.
- Le notebook permet de consulter les tableaux et les graphiques et de relancer le mode local.

## CSV livré à Pentaho

Utiliser `predictions/sql/predictions_s5.csv` après exécution SQL réussie. Le fichier homonyme dans `predictions/local/` est provisoire. Dans chaque mode, vérifier que `PredictionRunID` concorde avec celui de `resultats.json` pour l’exécution utilisée. CSV UTF-8, séparateur virgule, point décimal et six décimales pour les mesures. Il contient 240 lignes et les colonnes suivantes :

| Colonnes | Interprétation ou mappage |
|---|---|
| `IDInscription`, `PredictionRunID` | Identifiant métier S5 et clé d’exécution commune à toutes les lignes. |
| `ModelName`, `ModelVersion` | Paire classifieur/régresseur et version du pipeline. |
| `DatePrediction` | UTC, format `yyyy-MM-dd HH:mm:ss`, compatible `datetime2(0)`. |
| `ClassePredite`, `ProbabiliteAdmis` | Classe sklearn et probabilité brute du modèle pour Admis. |
| `ScoreConfiance` | Probabilité brute de la classe prédite, soit `ProbabiliteAdmis` pour Admis et son complément pour Non admis. Elle peut être non calibrée. |
| `MoyennePredite`, `IsPredit` | Régression bornée de 0 à 20, et indicateur constant à 1. |

Pentaho résout `EtudiantKey`, `FiliereKey` et `PeriodeKey` à partir de l’inscription ouverte S5 et attribue `LoadBatchID` au chargement PREDICTIONS. SQL Server fournit `PredictionKey` et `LoadedAt`. La classe et la moyenne proviennent de modèles distincts. Les prévisions servent à la restitution académique et ne constituent pas des décisions individuelles.
