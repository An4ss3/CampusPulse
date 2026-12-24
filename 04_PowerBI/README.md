# CampusPulse · Power BI Desktop

**Pilotage de la performance académique**

Le projet modifiable utilise les formats natifs PBIP, TMDL et PBIR. Le modèle importe les données de SQL Server avec les paramètres « ServeurSQL » et « BaseSQL », initialisés à « localhost,1433 » et « CampusPulseDW ». Il comprend quatre dimensions et trois faits. Le fait Prévisions lit la vue des prédictions courantes et récupère ses clés de dimension dans le fait SQL par clé unique de prédiction.

## Ouvrir, vérifier et enregistrer

1. Ouvrir [CampusPulse.pbip](CampusPulse.pbip) dans Power BI Desktop 2.160.1151.0. Garder ensemble le raccourci, le dossier CampusPulse.Report et le dossier CampusPulse.SemanticModel.
2. Dans **Accueil → Actualiser**, utiliser l’authentification **Windows** pour SQL Server si Desktop demande les identifiants. Les deux paramètres sont modifiables dans **Transformer les données → Gérer les paramètres**.
3. Effacer les sélections de la page **Vue d’ensemble académique**. Vérifier 240 étudiants distincts, 1 200 inscriptions et 38,3 % de réussite historique à l’arrondi du rapport. Exécuter [verification_kpi.sql](verification_kpi.sql) dans SSMS sur CampusPulseDW pour comparer les volumes, taux et moyennes. Vérifier la couverture S5 dans le résultat SQL correspondant. Dans la matrice de la première page, développer puis replier les niveaux d’organisation et de calendrier.
4. Dans **Fichier → Enregistrer sous**, choisir **Fichier Power BI (.pbix)** puis enregistrer **CampusPulse.pbix** dans ce dossier. Pour la remise, capturer aussi la vue **Modèle** de Desktop après ouverture. Le schéma relationnel est documenté dans [analyse_olap.md](analyse_olap.md).

Le rapport ouvre sur trois pages au format 1600 × 900, avec un navigateur natif et des segments par page. Le filtre de la page de prévisions fixe la période au S5 2026–2027 (« P2627S5 »). Une vue de prédictions vide donne un effectif de zéro et des scores agrégés vides.

## Contrôles reproductibles

Depuis la racine CampusPulse, avec Python et le module « jsonschema » disponibles dans l’environnement virtuel du projet.

    powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\04_PowerBI\Validate-PowerBI.ps1

Ajouter « -Sql » pour exécuter aussi le rapprochement via SQL Server en authentification Windows. Le paramètre de stratégie d’exécution concerne uniquement le processus PowerShell de cette commande. Les schémas de validation sont inclus pour permettre les contrôles hors ligne. Si SSMS 22 est installé à un emplacement différent, fournir « -ScriptDomPath » pour activer la vérification syntaxique T-SQL.

Les résultats locaux sont écrits dans [validation/RESULTATS.json](validation/RESULTATS.json). L'ouverture dans Desktop, l'actualisation et l'exécution des mesures DAX se vérifient dans Power BI Desktop (voir `verification_kpi.sql` pour les valeurs SQL de référence).

Le projet peut être édité directement dans Desktop. Pour régénérer la version livrée, exécuter « validation/build_model.py » puis « validation/build_report.py » avec Python. La régénération réécrit les définitions livrées et les remplace donc si elles ont été éditées depuis Desktop.

## Fichiers

| Élément | Contenu |
| --- | --- |
| CampusPulse.SemanticModel | Paramètres M, partitions Import, modèle TMDL et relations |
| CampusPulse.Report | Définition PBIR, trois pages, visuels, thème enregistré |
| [theme/CampusPulse.json](theme/CampusPulse.json) | Thème importable séparément dans Desktop |
| [mesures_dax.md](mesures_dax.md) | Dictionnaire et expressions DAX |
| [analyse_olap.md](analyse_olap.md) | Relations, lecture des tendances et modalités d’exploration |
| [verification_kpi.sql](verification_kpi.sql) | Contrôles de volumes et rapprochement des indicateurs par grain |

Référence de Microsoft pour les formats d’ouverture et de sauvegarde. [Projets Power BI Desktop](https://learn.microsoft.com/fr-fr/power-bi/developer/projects/projects-overview)
