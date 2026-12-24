# Validation des rapports

Les deux projets ont été écrits et rechargés avec Pentaho Classic Reporting Engine 9.4.0.0-343 sous Java 11. L’intégrité des archives, les listes de paramètres, les requêtes JDBC intégrées et la syntaxe T-SQL des requêtes de rapport et de contrôle ont été vérifiées. L’analyse T-SQL a utilisé ScriptDom installé avec SSMS.

`Run-Reports.ps1 -Mode Validate` utilise les requêtes des projets et remplace leur connexion par une base HSQLDB en mémoire. Le jeu synthétique couvre notamment une décision manquante, plusieurs modules pour une inscription, des séances sans absences renseignées et des valeurs finales injectées en S5 pour vérifier leur exclusion. Chaque périmètre et chaque indicateur sont rapprochés des résultats recalculés depuis les faits.

| Périmètre synthétique | Lignes R01 vérifiées | Pages R01 | Lignes R02 vérifiées | Pages R02 |
| --- | ---: | ---: | ---: | ---: |
| Tous les filtres ouverts | 19 | 3 | 27 | 6 |
| Année 2022-2023, S1, DATA | 4 | 1 | 5 | 1 |
| S5 | 5 | 1 | 6 | 2 |
| S6 sans faits | 0 | 1 | 0 | 1 |

Les huit rendus ont été produits avec `PdfReportUtil`. Le test automatique a vérifié l’en-tête accentué, la pagination et le tracé des graphiques aux emplacements attendus. Une inspection supplémentaire a contrôlé les dimensions A4, les limites des zones de texte, le rendu des accents et les deux cellules d’alerte du scénario S1 de R02. Les PDF de test sont régénérables dans `validation/`.

L'export sur les données réelles s'exécute avec `Run-Reports.ps1` dans une session Windows qui accède à CampusPulseDW (authentification intégrée).

## Notes d'exécution sur le DW réel

- `java.exe` développe un argument `*` non protégé en noms de fichiers du dossier courant : `Run-Reports.ps1` transmet donc les filtres entre guillemets.
- Le délai de requête des rapports est de 300 s (`ReportDesign.java`, `ReportChecks.java`). Sur un poste disposant de peu de mémoire, SQL Server peut retarder l'octroi de mémoire de R02 (`RESOURCE_SEMAPHORE`, jusqu'à environ 100 s observées).
- `verify_real_reports.py` recalcule les indicateurs depuis les faits avec ses propres requêtes, les compare au SQL des rapports et vérifie leur présence dans le texte des PDF (iText livré avec Report Designer). Il lit le dernier export de `exports/`.
- Résultat de la dernière exécution : 16 contrôles réussis, 0 échec. Les PDF obtenus figurent dans `docs/reports/`.
