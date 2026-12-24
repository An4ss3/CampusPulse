# Mesures DAX

Les mesures explicites suivent les filtres des dimensions. Les dossiers distinguent les inscriptions, les décisions et notes observées, l’assiduité et les scores prévisionnels.

Les comptes d’inscriptions et de prédictions des cartes affichent zéro lorsque leur population est vide. Un taux ou une moyenne sans dénominateur ou valeur disponible reste vide. Le calcul du taux d’absentéisme pondère chaque observation par son nombre de séances éligibles.

## Résultats semestriels

| Mesure | Dossier | Définition métier et expression |
| --- | --- | --- |
| Nombre distinct d’étudiants | Inscriptions | Étudiants ayant au moins une inscription dans le contexte courant.<br>`COALESCE(DISTINCTCOUNT('Résultats semestriels'[EtudiantKey]), 0)` |
| Nombre d’inscriptions | Inscriptions | Une ligne par inscription.<br>`COALESCE(COUNTROWS('Résultats semestriels'), 0)` |
| Inscriptions historiques | Inscriptions | Inscriptions des périodes historiques.<br>`CALCULATE(COUNTROWS('Résultats semestriels'), KEEPFILTERS('Résultats semestriels'[Historique] = TRUE()))` |
| Résultats calculables | Décisions historiques | Inscriptions historiques dont la décision est calculable.<br>`CALCULATE(COUNTROWS('Résultats semestriels'), KEEPFILTERS('Résultats semestriels'[Historique] = TRUE()), KEEPFILTERS('Résultats semestriels'[Calculable] = TRUE()))` |
| Résultats non calculables | Décisions historiques | Inscriptions historiques sans décision calculable.<br>`CALCULATE(COUNTROWS('Résultats semestriels'), KEEPFILTERS('Résultats semestriels'[Historique] = TRUE()), KEEPFILTERS('Résultats semestriels'[Calculable] = FALSE()))` |
| Nombre d’admis | Décisions historiques | Inscriptions historiques calculables ayant la décision « Admis ».<br>`CALCULATE(COUNTROWS('Résultats semestriels'), KEEPFILTERS('Résultats semestriels'[Historique] = TRUE()), KEEPFILTERS('Résultats semestriels'[Calculable] = TRUE()), KEEPFILTERS('Résultats semestriels'[Décision historique] = "Admis"))` |
| Taux de réussite historique | Décisions historiques | Part des résultats historiques calculables dans le contexte courant.<br>`DIVIDE(COALESCE([Nombre d’admis], 0), [Résultats calculables])` |
| Nombre de non admis | Décisions historiques | Inscriptions historiques calculables ayant la décision « Non admis ».<br>`CALCULATE(COUNTROWS('Résultats semestriels'), KEEPFILTERS('Résultats semestriels'[Historique] = TRUE()), KEEPFILTERS('Résultats semestriels'[Calculable] = TRUE()), KEEPFILTERS('Résultats semestriels'[Décision historique] = "Non admis"))` |
| Taux d’échec historique | Décisions historiques | Part des résultats historiques calculables dans le contexte courant.<br>`DIVIDE(COALESCE([Nombre de non admis], 0), [Résultats calculables])` |
| Décisions et statuts historiques | Décisions historiques | Effectif par statut de décision observée, y compris les historiques non calculables.<br>`CALCULATE(COUNTROWS('Résultats semestriels'), KEEPFILTERS('Résultats semestriels'[Historique] = TRUE()))` |
| Moyenne générale semestrielle | Notes historiques | Moyenne des moyennes semestrielles calculables, à poids égal par inscription.<br>`CALCULATE(AVERAGE('Résultats semestriels'[Moyenne semestrielle]), KEEPFILTERS('Résultats semestriels'[Historique] = TRUE()), KEEPFILTERS('Résultats semestriels'[Calculable] = TRUE()))` |

## Performance module

| Mesure | Dossier | Définition métier et expression |
| --- | --- | --- |
| Moyenne CC | Notes observées | Moyenne des valeurs disponibles, à poids égal par observation inscription-module.<br>`AVERAGE('Performance module'[Note CC])` |
| Moyenne TP | Notes observées | Moyenne des valeurs disponibles, à poids égal par observation inscription-module.<br>`AVERAGE('Performance module'[Note TP])` |
| Moyenne examen | Notes observées | Moyenne des valeurs disponibles, à poids égal par observation inscription-module.<br>`AVERAGE('Performance module'[Note examen])` |
| Moyenne finale module | Notes observées | Moyenne des valeurs disponibles, à poids égal par observation inscription-module.<br>`AVERAGE('Performance module'[Note finale])` |
| Total des absences | Assiduité | Absences additionnées sur les observations d’assiduité valides.<br>`CALCULATE(SUM('Performance module'[Absences]), KEEPFILTERS('Performance module'[Qualité assiduité] = "OK"))` |
| Total des séances éligibles | Assiduité | Séances additionnées sur le même périmètre valide que les absences.<br>`CALCULATE(SUM('Performance module'[Séances]), KEEPFILTERS('Performance module'[Qualité assiduité] = "OK"))` |
| Taux d’absentéisme | Assiduité | Rapport des sommes des absences et des séances éligibles.<br>`DIVIDE([Total des absences], [Total des séances éligibles])` |
| Absentéisme sur notes finales | Assiduité | Absentéisme mesuré sur les observations où la note finale et l’assiduité sont disponibles.<br>`DIVIDE(CALCULATE(SUM('Performance module'[Absences]), KEEPFILTERS('Performance module'[Qualité assiduité] = "OK"), KEEPFILTERS(NOT ISBLANK('Performance module'[Note finale]))), CALCULATE(SUM('Performance module'[Séances]), KEEPFILTERS('Performance module'[Qualité assiduité] = "OK"), KEEPFILTERS(NOT ISBLANK('Performance module'[Note finale]))))` |
| Note finale sur assiduité valide | Assiduité | Moyenne finale sur les mêmes observations que l’axe d’absentéisme du nuage.<br>`CALCULATE(AVERAGE('Performance module'[Note finale]), KEEPFILTERS('Performance module'[Qualité assiduité] = "OK"), KEEPFILTERS(NOT ISBLANK('Performance module'[Note finale])))` |
| Nombre de modules | Volumétrie | Modules distincts ayant des observations dans le contexte courant.<br>`DISTINCTCOUNT('Performance module'[ModuleKey])` |
| Observations inscription-module | Volumétrie | Une ligne par couple inscription et module.<br>`COUNTROWS('Performance module')` |

## Prévisions

| Mesure | Dossier | Définition métier et expression |
| --- | --- | --- |
| Nombre de prédictions courantes | Effectifs | Prédictions courantes, une par inscription conformément à la vue SQL.<br>`COALESCE(COUNTROWS('Prévisions'), 0)` |
| Admis prédits | Effectifs | Prédictions courantes ayant la classe « Admis ».<br>`CALCULATE([Nombre de prédictions courantes], KEEPFILTERS('Prévisions'[Classe prédite] = "Admis"))` |
| Non admis prédits | Effectifs | Prédictions courantes ayant la classe « Non admis ».<br>`CALCULATE([Nombre de prédictions courantes], KEEPFILTERS('Prévisions'[Classe prédite] = "Non admis"))` |
| Taux de réussite prévisionnel | Scores | Part prédite dans la classe Admis.<br>`DIVIDE([Admis prédits], [Nombre de prédictions courantes])` |
| Moyenne finale prédite | Scores | Moyenne des estimations disponibles, à poids égal par inscription.<br>`AVERAGE('Prévisions'[Moyenne estimée])` |
| Estimations numériques | Scores | Nombre d’estimations non vides dans la tranche affichée.<br>`COUNT('Prévisions'[Moyenne estimée])` |
