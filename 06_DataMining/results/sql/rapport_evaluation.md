# Évaluation prédictive CampusPulse

**Extraction DW avec rapprochement local.** Données fictives. Exécution `20261223T193019Z-f398d9d1f314`.

## Échantillon et protocole

L’unité statistique est une inscription étudiant-période. Le mode local applique en mémoire les règles de l’audit des huit classeurs. Les notes CC et TP sont pondérées sur les coefficients des modules renseignés. Les extrema et l’écart-type population décrivent ces notes observées. Le taux d’absence est le rapport des sommes sur les couples séances/absences valides. Filière et type de bac complètent les mesures et les comptes de données manquantes.

| Semestre | Inscriptions | Cibles éligibles | Non admis | Admis |
|---|---:|---:|---:|---:|
| S1 | 240 | 229 | 152 | 77 |
| S2 | 240 | 236 | 149 | 87 |
| S3 | 240 | 234 | 134 | 100 |
| S4 | 240 | 236 | 142 | 94 |
| S5 | 240 | 0 | 0 | 0 |

Les 25 cibles historiques non calculables sont exclues. La décision suit la moyenne pondérée finale (30 % CC, 20 % TP, 50 % examen), avec le seuil de 12/20 appliqué aux sommes exactes. Les notes d’examen, résultats finaux, identifiants et variables de calendrier ne font pas partie des entrées des modèles.

La validation interne entraîne sur S1 et valide sur S2, puis entraîne sur S1–S2 et valide sur S3. Chaque ajustement réapprend l’imputation et l’encodage sur ses seules données d’entraînement. Les modèles linéaires standardisent également les variables numériques. Les choix sont figés sur S1–S3, avec maximisation du macro-F1 moyen et minimisation de la MAE moyenne. S4 (236 inscriptions) reste indépendant de la sélection. Les modèles retenus sont ensuite réentraînés sur les 935 cibles de S1–S4.

## Classification sur S4

| Modèle | Accuracy | Macro-F1 | Balanced accuracy | ROC-AUC |
|---|---:|---:|---:|---:|
| DummyClassifier | 0,602 | 0,376 | 0,500 | 0,500 |
| LogisticRegression | 0,924 | 0,921 | 0,922 | 0,983 |
| DecisionTreeClassifier | 0,919 | 0,916 | 0,919 | 0,955 |
| RandomForestClassifier | 0,945 | 0,943 | 0,943 | 0,984 |

Modèle retenu avant S4 : **RandomForestClassifier**. La classe Non admis représente 142/236 des cas S4. Répondre systématiquement Non admis surestime l’utilité du rappel s’il est lu sans la précision ni le rappel de l’autre classe.

| Classe | Effectif | Précision | Rappel | F1 |
|---|---:|---:|---:|---:|
| Non admis | 142 | 0,957 | 0,951 | 0,954 |
| Admis | 94 | 0,926 | 0,936 | 0,931 |

Le modèle identifie 135/142 Non admis. Il prédit Admis pour 7 Non admis et Non admis pour 6 Admis. La distance médiane au seuil de 12 vaut 0,20 point(s) pour les 13 erreurs, contre 2,19 pour les classements corrects.

## Régression sur S4

| Modèle | MAE /20 | RMSE /20 | R² |
|---|---:|---:|---:|
| DummyRegressor | 2,333 | 2,911 | -0,013 |
| Ridge | 0,422 | 0,540 | 0,965 |
| RandomForestRegressor | 0,485 | 0,616 | 0,955 |

Le modèle retenu avant S4 est **Ridge**. Sa MAE atteint 0,422 point, contre 2,333 pour la moyenne historique constante. Les estimations sont bornées à [0, 20] avec la même règle en validation et en prévision.

## Interprétation et limites

Les premières variables selon la permutation sur S4 sont `MoyenneCC` (0,068), `MoyenneTP` (0,023), `MaxTP` (0,009), `MaxCC` (0,008). Le score mesure la baisse de performance après permutation d’une variable. Les corrélations entre mesures, notamment les moyennes et leurs extrema, peuvent répartir l’importance. Les écarts-types fournis reflètent les répétitions de la permutation, sans constituer un intervalle de généralisation.

| Filière | Effectif S4 | Non admis | Rappel Non admis | MAE |
|---|---:|---:|---:|---:|
| ENER | 60 | 31 | 1,000 | 0,389 |
| INDUS | 59 | 41 | 0,951 | 0,427 |
| INFO | 59 | 38 | 0,895 | 0,394 |
| LOG | 58 | 32 | 0,969 | 0,480 |

La répartition par filière et type de bac est descriptive. Les petits groupes, les variables pouvant servir de proxy et l’exclusion des inscriptions incomplètes empêchent une conclusion d’équité. Le test mesure la généralisation à une période ultérieure : 236 des 236 étudiants test figuraient déjà dans le développement. Il ne mesure pas la performance sur une cohorte d’étudiants entièrement nouvelle. Les données fictives et un seul semestre test limitent la validité externe.

## Prévisions S5

Sur 240 inscriptions, 116 sont prédites Non admis et 124 Admis. Au moins un CC manque pour 1 inscriptions S5, contre 1 en S4 sur les bases complètes. Si la couverture baisse sur un autre instantané S5, les estimations risquent de se dégrader malgré l’imputation et les indicateurs de manquants. Le score est la probabilité brute associée à la classe prédite, avec la calibration comme limite. La moyenne et la classe résultent de deux modèles distincts, dont les décisions autour de 12/20 peuvent diverger.
