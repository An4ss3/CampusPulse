# Analyse OLAP · CampusPulse

## Modèle et propagation des filtres

Chaque flèche représente une relation active 1-à-plusieurs. Le filtre part de la dimension.

~~~mermaid
flowchart LR
    E[Étudiants] --> R[Résultats semestriels]
    E --> O[Performance module]
    E --> P[Prévisions]
    F[Filières] --> R
    F --> O
    F --> P
    T[Périodes] --> R
    T --> O
    T --> P
    M[Modules] --> O
~~~

| Fait | Grain | Périmètre |
| --- | --- | --- |
| Résultats semestriels | Une ligne par inscription | S1 à S5 pour les inscriptions et périodes historiques pour les décisions |
| Performance module | Une ligne par inscription et module du plan | Notes disponibles et assiduité observée |
| Prévisions | Une ligne courante par inscription prédite | S5 dans le rapport, classe et estimation numérique issues du chargement ML |

Le calendrier universitaire suit **Année universitaire → Semestre → Période**. L’organisation académique suit **Département → Filière**. Dans la matrice de la première page, utiliser les boutons de développement sur les lignes et les commandes de drill du visuel sur les colonnes pour naviguer dans ces niveaux. Les sous-totaux recalculent chaque taux à partir de ses effectifs.

## Vue d’ensemble académique

Les résultats ETL de référence indiquent 358 admis parmi 935 décisions calculables, soit **38,29 %**. Parmi les 960 inscriptions historiques, 25 sont sans décision calculable. S1 concentre 11 de ces 25 inscriptions. La répartition des statuts conserve cette catégorie et permet de vérifier le périmètre de la réussite.

| Semestre | Calculables | Admis | Non admis | Réussite |
| --- | ---: | ---: | ---: | ---: |
| S1 | 229 | 77 | 152 | 33,62 % |
| S2 | 236 | 87 | 149 | 36,86 % |
| S3 | 234 | 100 | 134 | 42,74 % |
| S4 | 236 | 94 | 142 | 39,83 % |

La réussite augmente de **9,12 points** entre S1 et S3, puis recule de **2,91 points** en S4. La comparaison par filière et la matrice permettent de repérer les groupes qui contribuent à ces écarts en consultant à la fois le taux et le nombre de décisions calculables. S5 ajoute 240 inscriptions au total des inscriptions. Les décisions historiques restent limitées aux périodes clôturées. [Résultats de validation ETL](../03_Pentaho_ETL/validation/ETL_VALIDATION.md)

## Modules et assiduité

L’ETL confirme 4 800 observations inscription-module et 3 815 notes finales calculées. Les notes CC et TP varient selon les observations disponibles. Une note finale dépend des trois notes valides, pondérées par le DW à 30 %, 20 % et 50 % respectivement. Les moyennes affichées au niveau des modules donnent un poids égal à chaque observation disponible.

Le taux d’absentéisme divise les absences cumulées par les séances cumulées sur les observations valides. L’ETL a relevé neuf observations d’assiduité invalides dans le jeu de référence. Le nuage compare les modules sur le sous-ensemble où l’assiduité et la note finale sont toutes deux disponibles. La position des points permet d’identifier des associations à examiner par filière et semestre. Le dessin du nuage reste à vérifier après actualisation dans Desktop. [Contrat ETL](../docs/ETL_CONTRACT.md) · [Résultats de validation ETL](../03_Pentaho_ETL/validation/ETL_VALIDATION.md)

## Prévisions S5

Le résultat de l’exécution ML sur la source SQL annonce 240 prévisions, dont 124 classées Admis et 116 Non admis, soit **51,67 %** d’Admis prédits pour cette exécution. Le chargement peut évoluer. Le rapport lit la version courante de chaque inscription dans l’entrepôt à l’actualisation. Le graphique des classes permet de comparer leurs volumes par filière. La distribution compte les moyennes estimées présentes par tranche de deux points. Elle inclut 20 dans la dernière tranche.

La classe et la moyenne estimée proviennent de deux modèles. La moyenne estimée représente une valeur attendue sur 20. Les scores de probabilité de classement sont non calibrés. Les prévisions concernent des données fictives et des résultats non observés. [Résultats ML sur la source SQL](../06_DataMining/results/sql/resultats.json)
