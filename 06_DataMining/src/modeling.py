"""Model candidates, temporal selection, evaluation, and S5 predictions."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score,
                             mean_absolute_error, precision_recall_fscore_support, r2_score,
                             roc_auc_score, root_mean_squared_error)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

from data import AVERAGE, CATEGORICAL, CLASSES, ELIGIBLE, FEATURES, ID, NUMERIC, PERIOD, STUDENT, TARGET

SEED = 2026
MODEL_VERSION = "1.0.0"


def model_input(frame):
    """Explicit whitelist. Tracking keys and targets never enter sklearn."""
    return frame.loc[:, FEATURES]


def prepare_model(estimator, scale=False):
    numerical = [("imputation", SimpleImputer(strategy="median", keep_empty_features=True))]
    if scale:
        numerical.append(("scale", StandardScaler()))
    processors = ColumnTransformer([
        ("numerique", Pipeline(numerical), NUMERIC),
        ("categoriel", Pipeline([
            ("imputation", SimpleImputer(strategy="constant", fill_value="Manquant")),
            ("one_hot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]), CATEGORICAL),
    ])
    return Pipeline([("preparation", processors), ("estimateur", estimator)])


def candidates(task):
    if task == "classification":
        return {
            "DummyClassifier": prepare_model(DummyClassifier(strategy="most_frequent")),
            "LogisticRegression": prepare_model(LogisticRegression(class_weight="balanced", max_iter=1000,
                                                                   random_state=SEED), scale=True),
            "DecisionTreeClassifier": prepare_model(DecisionTreeClassifier(
                max_depth=4, min_samples_leaf=15, class_weight="balanced", random_state=SEED)),
            "RandomForestClassifier": prepare_model(RandomForestClassifier(
                n_estimators=200, max_depth=6, min_samples_leaf=8, class_weight="balanced",
                random_state=SEED, n_jobs=1)),
        }
    if task == "regression":
        return {
            "DummyRegressor": prepare_model(DummyRegressor(strategy="mean")),
            "Ridge": prepare_model(Ridge(alpha=10.0), scale=True),
            "RandomForestRegressor": prepare_model(RandomForestRegressor(
                n_estimators=200, max_depth=7, min_samples_leaf=8, random_state=SEED, n_jobs=1)),
        }
    raise ValueError(f"Tâche inconnue: {task}.")


def temporal_partitions(data):
    eligible = data.loc[data[ELIGIBLE].eq(1) & data[PERIOD].between(1, 4)].copy()
    if eligible[[TARGET, AVERAGE]].isna().any().any() or set(eligible[PERIOD]) != {1, 2, 3, 4}:
        raise ValueError("Les quatre semestres historiques doivent avoir des cibles exploitables.")
    dev = eligible[eligible[PERIOD].le(3)]
    test = eligible[eligible[PERIOD].eq(4)]
    s5 = data[data[PERIOD].eq(5)].copy()
    if len(s5) != 240 or s5[[TARGET, AVERAGE, ELIGIBLE]].notna().any().any():
        raise ValueError("Le jeu S5 doit contenir 240 inscriptions distinctes et aucune cible.")
    return dev, test, eligible, s5


def temporal_folds(dev):
    if set(dev[PERIOD]) != {1, 2, 3}:
        raise ValueError("La sélection doit recevoir exclusivement S1–S3.")
    return [(dev[dev[PERIOD].lt(end)], dev[dev[PERIOD].eq(end)]) for end in (2, 3)]


def p_admis(model, x):
    columns = list(model.classes_)
    return model.predict_proba(x)[:, columns.index("Admis")] if "Admis" in columns else np.zeros(len(x))


def classification_metrics(y, pred, proba):
    precision, recall, f1, support = precision_recall_fscore_support(
        y, pred, labels=CLASSES, average=None, zero_division=0
    )
    return {
        "accuracy": accuracy_score(y, pred),
        "balanced_accuracy": balanced_accuracy_score(y, pred),
        "macro_f1": f1_score(y, pred, labels=CLASSES, average="macro", zero_division=0),
        "roc_auc": roc_auc_score(y.eq("Admis"), proba) if y.nunique() == 2 else None,
        "par_classe": {label: {"precision": p, "rappel": r, "f1": f, "effectif": int(n)}
                       for label, p, r, f, n in zip(CLASSES, precision, recall, f1, support)},
        "matrice": confusion_matrix(y, pred, labels=CLASSES).tolist(),
    }


def predict_average(model, x):
    """Apply the same contractual [0, 20] bound at validation and inference."""
    return np.clip(model.predict(x), 0, 20)


def regression_metrics(y, pred):
    return {"mae": mean_absolute_error(y, pred), "rmse": root_mean_squared_error(y, pred), "r2": r2_score(y, pred)}


def select_models(dev):
    """Freeze both choices using expanding validation only, with ordered tie-breaks."""
    ranking, results = {}, []
    for task, target, metric, higher in [("classification", TARGET, "macro_f1", True),
                                         ("regression", AVERAGE, "mae", False)]:
        scores = {}
        for name, model in candidates(task).items():
            fold_scores = []
            for train, val in temporal_folds(dev):
                model.fit(model_input(train), train[target])
                x_val = model_input(val)
                if task == "classification":
                    score = f1_score(val[target], model.predict(x_val), labels=CLASSES,
                                     average="macro", zero_division=0)
                else:
                    score = mean_absolute_error(val[target], predict_average(model, x_val))
                end = int(val[PERIOD].iloc[0])
                results.append({"tache": task, "modele": name, "validation": f"S{end}", "n_train": len(train),
                                "n_validation": len(val), "metrique": metric, "score": score})
                fold_scores.append(score)
            scores[name] = float(np.mean(fold_scores))
            results.append({"tache": task, "modele": name, "validation": "Moyenne", "metrique": metric,
                            "score": scores[name]})
        ranking[task] = (max if higher else min)(scores, key=scores.get)
    return ranking, pd.DataFrame(results)


def assess_models(dev, test, selected):
    """Evaluate the frozen selection and the predefined comparators once on S4."""
    x_dev, x_test = model_input(dev), model_input(test)
    metrics, heldout_models = {}, {}
    for task, target in [("classification", TARGET), ("regression", AVERAGE)]:
        metrics[task] = {}
        for name, model in candidates(task).items():
            model.fit(x_dev, dev[target])
            if task == "classification":
                measures = classification_metrics(test[target], model.predict(x_test), p_admis(model, x_test))
            else:
                measures = regression_metrics(test[target], predict_average(model, x_test))
            metrics[task][name] = measures
            if name == selected[task]:
                heldout_models[task] = model
    return metrics, heldout_models


def _macro_f1(estimator, x, y):
    return f1_score(y, estimator.predict(x), labels=CLASSES, average="macro", zero_division=0)


def _negative_mae(estimator, x, y):
    return -mean_absolute_error(y, predict_average(estimator, x))


def importance_s4(models, test):
    rows = []
    for task, target, scorer in [("classification", TARGET, _macro_f1), ("regression", AVERAGE, _negative_mae)]:
        imp = permutation_importance(models[task], model_input(test), test[target], scoring=scorer,
                                     n_repeats=15, random_state=SEED, n_jobs=1)
        rows.extend({"tache": task, "variable": col, "importance": mean, "ecart_type": sd}
                    for col, mean, sd in zip(FEATURES, imp.importances_mean, imp.importances_std))
    return pd.DataFrame(rows)


def error_analysis(test, dev, models):
    errors = test[[ID, STUDENT, "CodeFiliere", "TypeBac", TARGET, AVERAGE]].copy()
    x = model_input(test)
    errors["ClassePredite"] = models["classification"].predict(x)
    errors["ProbabiliteAdmis"] = p_admis(models["classification"], x)
    errors["MoyennePredite"] = predict_average(models["regression"], x)
    errors["ErreurSignee"] = errors["MoyennePredite"] - errors[AVERAGE]
    errors["ErreurAbsolue"] = errors["ErreurSignee"].abs()
    errors["EtudiantVuEnDeveloppement"] = errors[STUDENT].isin(dev[STUDENT])
    groups = []
    for col in ["CodeFiliere", "TypeBac", "EtudiantVuEnDeveloppement"]:
        for value, part in errors.groupby(col, dropna=False):
            na = part[part[TARGET].eq("Non admis")]
            groups.append({
                "axe": col, "groupe": str(value), "effectif": len(part), "non_admis": len(na),
                "rappel_non_admis": na["ClassePredite"].eq("Non admis").mean() if len(na) else np.nan,
                "accuracy": part[TARGET].eq(part["ClassePredite"]).mean(), "mae": part["ErreurAbsolue"].mean(),
            })
    return errors.drop(columns=STUDENT), pd.DataFrame(groups)


def refit_models(history, selected):
    models = {}
    for task, target in [("classification", TARGET), ("regression", AVERAGE)]:
        models[task] = candidates(task)[selected[task]].fit(model_input(history), history[target])
    return models


def prediction_frame(models, s5, selected):
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:12]
    x = model_input(s5)
    classes = models["classification"].predict(x)
    admis = p_admis(models["classification"], x)
    return pd.DataFrame({
        ID: s5[ID].to_numpy(), "PredictionRunID": run_id,
        "ModelName": f"{selected['classification']}+{selected['regression']}",
        "ModelVersion": MODEL_VERSION, "DatePrediction": now.strftime("%Y-%m-%d %H:%M:%S"),
        "ClassePredite": classes, "ProbabiliteAdmis": admis,
        "ScoreConfiance": np.where(classes == "Admis", admis, 1 - admis),
        "MoyennePredite": predict_average(models["regression"], x), "IsPredit": 1,
    })
