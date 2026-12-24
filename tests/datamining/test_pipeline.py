"""Local integration and safeguards for the predictive deliverables."""
import json
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
ML = ROOT / "06_DataMining"
sys.path.insert(0, str(ML / "src"))

from data import (AVERAGE, ELIGIBLE, FEATURES, ID, PERIOD, STUDENT, TARGET, _feature_row,
                  build_dataset, compare_datasets, local_inputs, sha256, sql_inputs)
from modeling import model_input, p_admis, predict_average, temporal_folds, temporal_partitions


@pytest.fixture(scope="module")
def inputs():
    return local_inputs()


@pytest.fixture(scope="module")
def data(inputs):
    return build_dataset(*inputs[:3])


def test_audited_population_and_exact_historical_labels(data, inputs):
    assert data.groupby(PERIOD).size().to_dict() == dict.fromkeys(range(1, 6), 240)
    assert not data.duplicated([STUDENT, "CodePeriode"]).any()
    dev, test, hist, s5 = temporal_partitions(data)
    assert (len(dev), len(test), len(hist), len(s5)) == (699, 236, 935, 240)
    assert hist[TARGET].eq(np.where(hist[AVERAGE].ge(12), "Admis", "Non admis")).all()
    assert data.loc[data[ELIGIBLE].eq(0), [AVERAGE, TARGET]].isna().all().all()
    assert s5[[AVERAGE, TARGET, ELIGIBLE]].isna().all().all()
    assert set(inputs[3]["latest_pre_exam_source_date"]) == set(f"S{p}" for p in range(1, 6))


def test_weighting_spread_and_valid_attendance_pairs():
    modules = pd.DataFrame({"NoteCC": [10.0, 14.0, np.nan], "NoteTP": [np.nan, 0.0, 20.0],
                            "Coefficient": [1, 3, 2], "NbSeances": [10, 20, 5],
                            "NbAbsences": [2, 1, np.nan]})
    features = _feature_row(modules)
    assert features["MoyenneCC"] == pytest.approx(13)
    assert features["MoyenneTP"] == pytest.approx(8)
    assert features["DispersionCC"] == pytest.approx(2)
    assert features["TauxAbsence"] == pytest.approx(3 / 30)
    assert features["CCManquants"] == features["TPManquants"] == features["AssiduiteManquante"] == 1


def test_temporal_folds_and_strict_feature_allowlist(data):
    dev, test, _, s5 = temporal_partitions(data)
    folds = temporal_folds(dev)
    assert [(tr[PERIOD].max(), va[PERIOD].min()) for tr, va in folds] == [(1, 2), (2, 3)]
    assert all(set(tr[ID]).isdisjoint(va[ID]) for tr, va in folds)
    with pytest.raises(ValueError, match="S1"):
        temporal_folds(pd.concat([dev, test, s5]))
    contaminated = data.assign(NoteExamen=20, NoteFinaleModule=20, MoyenneFinale=20, DateSaisie="future")
    assert model_input(contaminated).columns.tolist() == FEATURES
    assert model_input(dev).columns.tolist() == model_input(s5).columns.tolist()
    pd.testing.assert_frame_equal(model_input(contaminated), model_input(data))


def test_target_leak_and_incomplete_dw_are_rejected(inputs):
    base, modules, labels, _ = inputs
    fake = labels.iloc[[0]].copy()
    fake[ID] = base.loc[base[PERIOD].eq(5), ID].iloc[0]
    with pytest.raises(ValueError, match="Cibles historiques"):
        build_dataset(base, modules, pd.concat([labels, fake]))
    with pytest.raises(ValueError, match="DW incomplet"):
        build_dataset(base.iloc[1:], modules, labels)


def test_reconciliation_detects_value_and_key_differences(data):
    assert compare_datasets(data, data.sample(frac=1, random_state=3)).empty
    changed = data.iloc[1:].copy()
    idx = changed.index[0]
    changed.loc[idx, "MoyenneCC"] += 0.01
    diff = compare_datasets(data, changed)
    assert set(diff["Champ"]) == {ID, "MoyenneCC"}
    assert set(diff[ID]) == set(data.loc[:idx, ID])


def test_sql_adapter_uses_read_only_views_and_matches_local(inputs, data, monkeypatch):
    import pyodbc

    base, modules, labels, _ = inputs
    views = {
        "vw_ML_Historique_Features": base[base[PERIOD].lt(5)],
        "vw_ML_S5_Features": base[base[PERIOD].eq(5)],
        "vw_ML_Modules_PreExamen": modules,
        "vw_ML_Historique_Cibles": labels,
    }
    reads = []

    class Connection:
        closed = False

        def cursor(self):
            return self

        def execute(self, statement):
            head, view = statement.split("FROM dw.")
            view = view.strip()
            assert head.startswith("SELECT ") and view in views
            assert "NoteExamen" not in head and "NoteFinaleModule" not in head
            assert "Cible_" not in head or view == "vw_ML_Historique_Cibles"
            self.frame = views[view]
            self.description = [(col,) for col in self.frame.columns]
            reads.append(view)

        def fetchall(self):
            return list(self.frame.itertuples(index=False, name=None))

        def close(self):
            self.closed = True

    connection = Connection()

    def connect(connection_string, **kwargs):
        assert "Trusted_Connection=yes" in connection_string and "Database=CampusPulseDW" in connection_string
        assert "Encrypt=yes" in connection_string and "Password" not in connection_string
        assert kwargs["timeout"] > 0
        return connection

    monkeypatch.setattr(pyodbc, "connect", connect)
    extracted = sql_inputs("tcp:localhost,1433")
    assert connection.closed and set(reads) == set(views)
    assert compare_datasets(data, build_dataset(*extracted[:3])).empty


def test_prediction_contract_and_saved_models(data):
    out = pd.read_csv(ML / "predictions" / "local" / "predictions_s5.csv")
    assert out.columns.tolist() == [
        ID, "PredictionRunID", "ModelName", "ModelVersion", "DatePrediction", "ClassePredite",
        "ProbabiliteAdmis", "ScoreConfiance", "MoyennePredite", "IsPredit",
    ]
    s5 = data[data[PERIOD].eq(5)]
    assert out[ID].tolist() == s5[ID].tolist()
    assert out[["PredictionRunID", "ModelName", "ModelVersion", "DatePrediction"]].nunique().eq(1).all()
    for col, limit in [(ID, 30), ("PredictionRunID", 40), ("ModelName", 100), ("ModelVersion", 50)]:
        assert out[col].str.len().between(1, limit).all()
    pd.to_datetime(out["DatePrediction"], format="%Y-%m-%d %H:%M:%S", errors="raise")
    assert out["IsPredit"].eq(1).all()
    assert out["MoyennePredite"].between(0, 20).all()
    assert out["ProbabiliteAdmis"].between(0, 1).all()
    assert out["ScoreConfiance"].between(0, 1).all()
    assert np.allclose(out["ScoreConfiance"], np.where(out["ClassePredite"].eq("Admis"),
                       out["ProbabiliteAdmis"], 1 - out["ProbabiliteAdmis"]), atol=1e-6, rtol=0)
    cls = joblib.load(ML / "models" / "local" / "classification.joblib")
    reg = joblib.load(ML / "models" / "local" / "regression.joblib")
    x = model_input(s5)
    assert list(cls.feature_names_in_) == list(reg.feature_names_in_) == FEATURES
    assert (cls.predict(x) == out["ClassePredite"]).all()
    assert np.allclose(p_admis(cls, x), out["ProbabiliteAdmis"], atol=5.1e-7, rtol=0)
    assert np.allclose(predict_average(reg, x), out["MoyennePredite"], atol=5.1e-7, rtol=0)
    novel = x.iloc[:2].copy()
    novel.loc[:, "TypeBac"] = ["Type inconnu", np.nan]
    novel.loc[:, "MoyenneCC"] = np.nan
    assert np.isfinite(p_admis(cls, novel)).all()
    assert np.isfinite(predict_average(reg, novel)).all()


def test_report_belongs_to_current_sources_code_and_prediction_run():
    results = ML / "results" / "local"
    summary = json.loads((results / "resultats.json").read_text(encoding="utf-8"))
    predictions = pd.read_csv(ML / "predictions" / "local" / "predictions_s5.csv")
    assert predictions["PredictionRunID"].unique().tolist() == [summary["run_id"]]
    assert summary["provenance"]["workbooks_sha256"] == {
        p.name: sha256(p) for p in (ROOT / "00_sources").glob("*.xlsx")
    }
    assert summary["code_sha256"] == {p.name: sha256(p) for p in (ML / "src").glob("*.py")}
    ranking = pd.read_csv(results / "validation_temporelle.csv").query("validation == 'Moyenne'")
    assert ranking.query("tache == 'classification'").sort_values("score").iloc[-1]["modele"] == summary["selection"]["classification"]
    assert ranking.query("tache == 'regression'").sort_values("score").iloc[0]["modele"] == summary["selection"]["regression"]
    for measures in summary["test_s4"]["classification"].values():
        assert sum(map(sum, measures["matrice"])) == 236
