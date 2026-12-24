"""Publish French-language tables, plots, and a data-driven evaluation report."""
from __future__ import annotations

import os
from pathlib import Path

# Keep Matplotlib's font cache together with the ML outputs.
os.environ["MPLCONFIGDIR"] = str(Path(__file__).resolve().parents[1] / "results" / ".mpl-cache")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import ConfusionMatrixDisplay

from data import AVERAGE, CLASSES, TARGET


def comparison_tables(metrics, selected):
    cls, reg, class_rows, matrices = [], [], [], []
    for name, row in metrics["classification"].items():
        cls.append({"modele": name, "retenu_avant_S4": name == selected["classification"],
                    **{k: v for k, v in row.items() if k not in {"par_classe", "matrice"}}})
        for label, per_class in row["par_classe"].items():
            class_rows.append({"modele": name, "classe": label, **per_class})
        for i, truth in enumerate(CLASSES):
            for j, pred in enumerate(CLASSES):
                matrices.append({"modele": name, "observe": truth, "predit": pred, "effectif": row["matrice"][i][j]})
    for name, row in metrics["regression"].items():
        reg.append({"modele": name, "retenu_avant_S4": name == selected["regression"], **row})
    return {
        "classification_s4": pd.DataFrame(cls), "regression_s4": pd.DataFrame(reg),
        "metriques_par_classe_s4": pd.DataFrame(class_rows), "matrices_confusion_s4": pd.DataFrame(matrices),
    }


def _save(fig, directory, name, pdf=False):
    fig.savefig(directory / f"{name}.png", dpi=300, bbox_inches="tight")
    if pdf:
        fig.savefig(directory / f"{name}.pdf", bbox_inches="tight")
    plt.close(fig)


def plots(directory, metrics, selected, importance, errors, predictions, mode):
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), layout="constrained")
    for ax, (name, values) in zip(axes.flat, metrics["classification"].items()):
        ConfusionMatrixDisplay(np.asarray(values["matrice"]), display_labels=CLASSES).plot(
            ax=ax, cmap="Blues", colorbar=False
        )
        ax.set(title=name, xlabel="Classe prédite", ylabel="Classe observée")
    fig.suptitle("Matrices de confusion · test temporel S4")
    _save(fig, directory, "matrices_confusion_s4")

    fig, axes = plt.subplots(1, 2, figsize=(11, 5.2), layout="constrained")
    for task, ax, xlabel in [
        ("classification", axes[0], "Baisse du macro-F1"), ("regression", axes[1], "Hausse de la MAE (points)")
    ]:
        part = importance[importance["tache"].eq(task)].nlargest(10, "importance").sort_values("importance")
        ax.barh(part["variable"], part["importance"], xerr=part["ecart_type"], color="#427993", capsize=2)
        ax.axvline(0, lw=0.8, color="black")
        ax.set(xlabel=xlabel, title=selected[task])
    fig.suptitle("Importance par permutation sur S4 · 15 répétitions")
    _save(fig, directory, "importance_s4")

    fig, ax = plt.subplots(figsize=(6, 5.5), layout="constrained")
    ax.scatter(errors[AVERAGE], errors["MoyennePredite"], s=16, alpha=0.55, color="#34677a")
    ax.plot([0, 20], [0, 20], color="#a54531", linestyle="--", label="Prédiction égale à l’observation")
    ax.set(xlim=(0, 20), ylim=(0, 20), xlabel="Moyenne observée /20", ylabel="Moyenne prédite /20",
           title=f"Régression S4 · {selected['regression']}")
    ax.legend(loc="upper left", fontsize=8)
    _save(fig, directory, "regression_s4")

    fig = plt.figure(figsize=(10, 6.3), layout="constrained")
    grid = fig.add_gridspec(2, 2, height_ratios=[4, 1])
    ax = fig.add_subplot(grid[0, 0])
    counts = predictions["ClassePredite"].value_counts().reindex(CLASSES, fill_value=0)
    bars = ax.bar(counts.index, counts, color=["#a34d40", "#327889"])
    ax.bar_label(bars, padding=3)
    ax.set(ylabel="Inscriptions", title="Classe prédite", ylim=(0, max(counts) * 1.15))
    ax = fig.add_subplot(grid[0, 1])
    ax.hist(predictions["MoyennePredite"], bins=np.arange(0, 21), color="#327889")
    ax.axvline(12, ls="--", color="#a34d40", label="Seuil métier de 12/20")
    ax.set(xlabel="Moyenne prédite /20", ylabel="Inscriptions", title="Distribution des moyennes")
    ax.legend(fontsize=8)
    ax = fig.add_subplot(grid[1, :])
    ax.axis("off")
    ax.text(0, 1, "Données fictives. La classe et la moyenne proviennent de modèles séparés.\n"
            "Les probabilités de classe ne sont pas calibrées. Ces estimations ne justifient pas de décision individuelle.",
            va="top", fontsize=10)
    source = "simulation locale provisoire" if mode == "local" else "extraction du DW"
    fig.suptitle(f"Prévisions S5 · {len(predictions)} inscriptions · {source}")
    _save(fig, directory, "previsions_s5", pdf=True)


def _fmt(value, digits=3):
    return f"{value:.{digits}f}".replace(".", ",") if pd.notna(value) else "n.d."


def report(summary, tables, importance, group_metrics, errors):
    selected, sizes, metrics = (summary[key] for key in ("selection", "effectifs", "test_s4"))
    mode = "Simulation Excel provisoire" if summary["mode"] == "local" else "Extraction DW avec rapprochement local"
    c = metrics["classification"][selected["classification"]]
    r = metrics["regression"][selected["regression"]]
    matrix = c["matrice"]
    periods = "\n".join(
        f"| S{k} | {v['inscriptions']} | {v['eligibles']} | {v['non_admis']} | {v['admis']} |"
        for k, v in sizes["semestres"].items()
    )
    classifier_lines = "\n".join(
        f"| {v.modele} | {_fmt(v.accuracy)} | {_fmt(v.macro_f1)} | {_fmt(v.balanced_accuracy)} | {_fmt(v.roc_auc)} |"
        for v in tables["classification_s4"].itertuples()
    )
    regression_lines = "\n".join(
        f"| {v.modele} | {_fmt(v.mae)} | {_fmt(v.rmse)} | {_fmt(v.r2)} |"
        for v in tables["regression_s4"].itertuples()
    )
    cls_lines = "\n".join(
        f"| {label} | {row['effectif']} | {_fmt(row['precision'])} | {_fmt(row['rappel'])} | {_fmt(row['f1'])} |"
        for label, row in c["par_classe"].items()
    )
    group_lines = "\n".join(
        f"| {g.groupe} | {g.effectif} | {g.non_admis} | {_fmt(g.rappel_non_admis)} | {_fmt(g.mae)} |"
        for g in group_metrics[group_metrics["axe"].eq("CodeFiliere")].itertuples()
    )
    top = importance[importance["tache"].eq("classification")].nlargest(4, "importance")
    top_text = ", ".join(f"`{x.variable}` ({_fmt(x.importance)})" for x in top.itertuples())
    drift = summary["cc_manquants_inscriptions"]
    observed_non_admis = c["par_classe"]["Non admis"]["effectif"]
    pred = summary["previsions"]
    baseline = metrics["regression"]["DummyRegressor"]["mae"]
    wrong = errors[errors[TARGET].ne(errors["ClassePredite"])]
    error_note = (
        f"La distance médiane au seuil de 12 vaut {_fmt((wrong[AVERAGE]-12).abs().median(), 2)} point(s) "
        f"pour les {len(wrong)} erreurs, contre "
        f"{_fmt((errors.loc[errors[TARGET].eq(errors['ClassePredite']), AVERAGE]-12).abs().median(), 2)} "
        "pour les classements corrects."
    )
    return f"""# Évaluation prédictive CampusPulse

**{mode}.** Données fictives. Exécution `{summary['run_id']}`.

## Échantillon et protocole

L’unité statistique est une inscription étudiant-période. Le mode local applique en mémoire les règles de l’audit des huit classeurs. Les notes CC et TP sont pondérées sur les coefficients des modules renseignés. Les extrema et l’écart-type population décrivent ces notes observées. Le taux d’absence est le rapport des sommes sur les couples séances/absences valides. Filière et type de bac complètent les mesures et les comptes de données manquantes.

| Semestre | Inscriptions | Cibles éligibles | Non admis | Admis |
|---|---:|---:|---:|---:|
{periods}

Les {sizes['historiques_exclues']} cibles historiques non calculables sont exclues. La décision suit la moyenne pondérée finale (30 % CC, 20 % TP, 50 % examen), avec le seuil de 12/20 appliqué aux sommes exactes. Les notes d’examen, résultats finaux, identifiants et variables de calendrier ne font pas partie des entrées des modèles.

La validation interne entraîne sur S1 et valide sur S2, puis entraîne sur S1–S2 et valide sur S3. Chaque ajustement réapprend l’imputation et l’encodage sur ses seules données d’entraînement. Les modèles linéaires standardisent également les variables numériques. Les choix sont figés sur S1–S3, avec maximisation du macro-F1 moyen et minimisation de la MAE moyenne. S4 ({sizes['test_s4']} inscriptions) reste indépendant de la sélection. Les modèles retenus sont ensuite réentraînés sur les {sizes['historique_eligible']} cibles de S1–S4.

## Classification sur S4

| Modèle | Accuracy | Macro-F1 | Balanced accuracy | ROC-AUC |
|---|---:|---:|---:|---:|
{classifier_lines}

Modèle retenu avant S4 : **{selected['classification']}**. La classe Non admis représente {observed_non_admis}/{sizes['test_s4']} des cas S4. Répondre systématiquement Non admis surestime l’utilité du rappel s’il est lu sans la précision ni le rappel de l’autre classe.

| Classe | Effectif | Précision | Rappel | F1 |
|---|---:|---:|---:|---:|
{cls_lines}

Le modèle identifie {matrix[0][0]}/{observed_non_admis} Non admis. Il prédit Admis pour {matrix[0][1]} Non admis et Non admis pour {matrix[1][0]} Admis. {error_note}

## Régression sur S4

| Modèle | MAE /20 | RMSE /20 | R² |
|---|---:|---:|---:|
{regression_lines}

Le modèle retenu avant S4 est **{selected['regression']}**. Sa MAE atteint {_fmt(r['mae'])} point, contre {_fmt(baseline)} pour la moyenne historique constante. Les estimations sont bornées à [0, 20] avec la même règle en validation et en prévision.

## Interprétation et limites

Les premières variables selon la permutation sur S4 sont {top_text}. Le score mesure la baisse de performance après permutation d’une variable. Les corrélations entre mesures, notamment les moyennes et leurs extrema, peuvent répartir l’importance. Les écarts-types fournis reflètent les répétitions de la permutation, sans constituer un intervalle de généralisation.

| Filière | Effectif S4 | Non admis | Rappel Non admis | MAE |
|---|---:|---:|---:|---:|
{group_lines}

La répartition par filière et type de bac est descriptive. Les petits groupes, les variables pouvant servir de proxy et l’exclusion des inscriptions incomplètes empêchent une conclusion d’équité. Le test mesure la généralisation à une période ultérieure : {sizes['etudiants_s4_deja_vus']} des {sizes['etudiants_s4']} étudiants test figuraient déjà dans le développement. Il ne mesure pas la performance sur une cohorte d’étudiants entièrement nouvelle. Les données fictives et un seul semestre test limitent la validité externe.

## Prévisions S5

Sur {pred['effectif']} inscriptions, {pred['Non admis']} sont prédites Non admis et {pred['Admis']} Admis. Au moins un CC manque pour {drift['S5']} inscriptions S5, contre {drift['S4']} en S4 sur les bases complètes. Si la couverture baisse sur un autre instantané S5, les estimations risquent de se dégrader malgré l’imputation et les indicateurs de manquants. Le score est la probabilité brute associée à la classe prédite, avec la calibration comme limite. La moyenne et la classe résultent de deux modèles distincts, dont les décisions autour de 12/20 peuvent diverger.
"""
