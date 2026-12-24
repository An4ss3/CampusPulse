# CampusPulse · Partie E

## Exporter les deux PDF

Exécuter cette commande depuis la racine du projet, dans PowerShell Windows avec le compte qui accède à CampusPulseDW.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\05_Pentaho_Reporting\Run-Reports.ps1
```

Le lanceur utilise Java 11 et les bibliothèques de Report Designer 9.4 déjà installés. Il teste la connexion Windows intégrée à `localhost:1433`, exécute les requêtes intégrées aux rapports, compare chaque ligne aux contrôles et publie les deux PDF dans le même sous-dossier horodaté d’`exports/`. Le code de sortie est `0` en cas de succès et `1` en cas d’échec. Le détail est conservé dans `logs/`. L’exécution sans filtre exige des faits disponibles dans chacun des deux rapports.

Les trois filtres sont facultatifs. Le joker `*` sélectionne toutes les valeurs. On peut, par exemple, ajouter `-Semestre S5` à la commande. `-Annee` attend le libellé du DW et `-Filiere` attend le code de la filière. Les listes de Report Designer sont alimentées par les dimensions. Les trois filtres sont combinés.

## Modifier les rapports

Lancer `Start-ReportDesigner.bat` depuis la racine et ouvrir le `.prpt` voulu. Dans Report Designer, les bandes, champs, paramètres, graphiques et sources JDBC sont éditables. Le lanceur de bureau charge le pilote Microsoft JDBC 13.6 JRE 11 et sa DLL d’authentification x64.

| Rapport | Calcul des indicateurs |
| --- | --- |
| `R01_Performance_Academique.prpt` | Inscrits distincts au grain inscription. Le taux, la moyenne, le minimum et le maximum portent sur les décisions historiques calculables. S5 contribue aux inscrits. Les synthèses sont recalculées au grain de l’inscription. |
| `R02_Modules_Assiduite.prpt` | Effectifs distincts à chaque niveau, moyennes sur les notes disponibles et totaux de séances valides. La base du taux n’inclut que les séances appariées à des absences valides. Le taux rapporte les absences valides à cette base. S5 conserve CC, TP et assiduité. Les moyennes d’examen et finales de S5 restent vides. |

R02 affiche en rouge les moyennes finales inférieures à 12/20 et les taux d’absentéisme d’au moins 20 %. Le seuil d’absence est un choix de présentation défini dans `sql/R02.sql`. Les chiffres affichés dans les PDF sont arrondis pour la lecture.

## Reconstruire et valider

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\05_Pentaho_Reporting\Run-Reports.ps1 -Mode Build
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\05_Pentaho_Reporting\Run-Reports.ps1 -Mode Validate
```

`Build` régénère les deux rapports avec le sérialiseur natif `BundleWriter`. Cette commande remplace les `.prpt`. Pour conserver des modifications faites dans Report Designer, enregistrer une copie avant de régénérer ou reporter les changements dans `src/` et `sql/`. Si le SQL principal ou les listes de paramètres changent, mettre également à jour les sources et les contrôles associés.

`Validate` recharge les projets livrés et exécute leurs requêtes JDBC avec le moteur Pentaho sur un jeu synthétique HSQLDB en mémoire. `validation/` reçoit les PDF temporaires dont les noms contiennent `TEST`. Les requêtes `sql/Controle-*.sql` lisent les faits et les dimensions au grain d’origine pour permettre un recalcul indépendant des indicateurs. Les résultats sont consignés dans [le compte rendu de validation](validation/README.md).

L'export sur les données réelles exige une session Windows qui accède à CampusPulseDW en authentification intégrée (commande ci-dessus).
