"""Entry point for the CampusPulse local and DW prediction pipelines."""
from __future__ import annotations

import argparse
from importlib.metadata import version
import json
from pathlib import Path
import platform

import joblib
from threadpoolctl import threadpool_limits

from data import ELIGIBLE, PERIOD, STUDENT, TARGET, build_dataset, compare_datasets, local_inputs, sha256, sql_inputs
from modeling import (MODEL_VERSION, SEED, assess_models, error_analysis, importance_s4, prediction_frame,
                      refit_models, select_models, temporal_partitions)
from reporting import comparison_tables, plots, report

HOME = Path(__file__).resolve().parents[1]


def _csv(frame, dest):
    frame.to_csv(dest, index=False, encoding="utf-8", float_format="%.6f", lineterminator="\n")


def run(mode, server):
    dirs = {key: HOME / key / mode for key in ["results", "predictions", "models", "figures"]}
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)
    results = dirs["results"]
    local = local_inputs()
    local_data = build_dataset(*local[:3])
    reconciliation = None
    if mode == "sql":
        extracted = sql_inputs(server)
        data = build_dataset(*extracted[:3])
        diffs = compare_datasets(local_data, data)
        _csv(diffs, results / "rapprochement_dw_local.csv")
        reconciliation = {"conforme": diffs.empty, "ecarts": len(diffs), "source_locale": local[3]}
        (results / "rapprochement_dw_local.json").write_text(
            json.dumps(reconciliation, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if not diffs.empty:
            raise ValueError(f"Rapprochement SQL/local: {len(diffs)} écarts. Voir {results / 'rapprochement_dw_local.csv'}.")
    else:
        extracted, data = local, local_data

    dev, test, history, s5 = temporal_partitions(data)
    with threadpool_limits(limits=1):
        selected, cv = select_models(dev)
        metrics, heldout = assess_models(dev, test, selected)
        importance = importance_s4(heldout, test)
        errors, groups = error_analysis(test, dev, heldout)
        models = refit_models(history, selected)
        predictions = prediction_frame(models, s5, selected)
    run_id = predictions["PredictionRunID"].iloc[0]
    tables = comparison_tables(metrics, selected)
    distributions = {}
    for period, frame in data.groupby(PERIOD):
        counts = frame[TARGET].value_counts()
        distributions[int(period)] = {
            "inscriptions": len(frame), "eligibles": int(frame[ELIGIBLE].eq(1).sum()),
            "admis": int(counts.get("Admis", 0)), "non_admis": int(counts.get("Non admis", 0)),
        }
    summary = {
        "mode": mode, "run_id": run_id, "model_version": MODEL_VERSION, "seed": SEED,
        "date_prediction_utc": predictions["DatePrediction"].iloc[0],
        "env": {"python": platform.python_version(), **{
            name: version(name) for name in ["numpy", "pandas", "scikit-learn", "joblib", "openpyxl",
                                             "matplotlib", "threadpoolctl", "pyodbc"]
        }},
        "code_sha256": {p.name: sha256(p) for p in Path(__file__).parent.glob("*.py")},
        "provenance": extracted[3], "rapprochement": reconciliation, "selection": selected,
        "selection_scores": cv.loc[cv["validation"].eq("Moyenne"),
                                   ["tache", "modele", "metrique", "score"]].to_dict("records"),
        "test_s4": metrics,
        "effectifs": {
            "semestres": distributions, "developpement_s1_s3": len(dev), "test_s4": len(test),
            "historique_eligible": len(history), "historiques_exclues": int(data[PERIOD].lt(5).sum()) - len(history),
            "etudiants_s4": int(test[STUDENT].nunique()),
            "etudiants_s4_deja_vus": len(set(test[STUDENT]) & set(dev[STUDENT])),
        },
        "cc_manquants_inscriptions": {
            f"S{p}": int(d["CCManquants"].gt(0).sum()) for p, d in data.groupby(PERIOD)
        },
        "previsions": {"effectif": len(predictions), **{
            label: int(predictions["ClassePredite"].eq(label).sum()) for label in ["Admis", "Non admis"]
        }},
    }
    tables.update({"validation_temporelle": cv, "importance_permutation_s4": importance,
                   "erreurs_s4": errors, "erreurs_s4_par_groupe": groups})
    for name, frame in tables.items():
        _csv(frame, results / f"{name}.csv")
    for task, model in models.items():
        joblib.dump(model, dirs["models"] / f"{task}.joblib", compress=3)
    _csv(predictions, dirs["predictions"] / "predictions_s5.csv")
    plots(dirs["figures"], metrics, selected, importance, errors, predictions, mode)
    content = report(summary, tables, importance, groups, errors)
    (results / "rapport_evaluation.md").write_text(content, encoding="utf-8")
    if mode == "local":
        (HOME / "rapport_evaluation.md").write_text(content, encoding="utf-8")
    (results / "resultats.json").write_text(json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                                            encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["local", "sql"], default="local")
    parser.add_argument("--server", default="tcp:localhost,1433")
    args = parser.parse_args()
    outcome = run(args.mode, args.server)
    print(f"PASS {args.mode} / {outcome['run_id']} / {outcome['previsions']['effectif']} predictions S5")


if __name__ == "__main__":
    main()
