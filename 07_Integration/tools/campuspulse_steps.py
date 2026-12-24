"""Etapes Python de la chaine complete JB_99 (lecture seule sur le DW).

  prereq     : prerequis (sources, Python, ODBC, JDBC, Pentaho, connexion SQL Server).
  ml         : pipeline ML existant en mode SQL (06_DataMining/run_ml.ps1). --mode auto|retrain|reuse.
  check-csv  : controle independant de l'export definitif avant reintegration Pentaho.

Aucune ecriture en base : le chargement de dw.FactPrediction est fait uniquement par Pentaho (JB_20).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

def _cp_path(var: str, *default_parts: str) -> Path:
    """Chemin configurable par variable d'environnement, avec la valeur locale du poste de developpement par defaut."""
    import os
    value = os.environ.get(var)
    return Path(value) if value else Path.home().joinpath("Downloads", *default_parts)


PENTAHO_ROOT = _cp_path("CAMPUSPULSE_PENTAHO_ROOT", "Pentaho")
JAVA_HOME = Path(__import__("os").environ.get("CAMPUSPULSE_JAVA_HOME") or PENTAHO_ROOT / "jdk-11.0.33.1+1")
JDBC_ROOT = _cp_path("CAMPUSPULSE_JDBC_ROOT", "sqljdbc_13.6.0.0_enu", "sqljdbc_13.6", "enu")

ROOT = Path(__file__).resolve().parents[2]
ML = ROOT / "06_DataMining"
CSV = ML / "predictions" / "sql" / "predictions_s5.csv"
RESULTS = ML / "results" / "sql" / "resultats.json"
OUT = ROOT / "07_Integration" / "validation"
SERVER = "tcp:localhost,1433"
COLS = ["IDInscription", "PredictionRunID", "ModelName", "ModelVersion", "DatePrediction", "ClassePredite",
        "ProbabiliteAdmis", "ScoreConfiance", "MoyennePredite", "IsPredit"]
sys.path.insert(0, str(ML / "src"))


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def prereq() -> int:
    import pyodbc
    summary = json.loads((ROOT / "01_Analyse" / "audit_summary.json").read_text(encoding="utf-8"))
    checks = {}
    for s in summary["sources"]:
        p = ROOT / "00_sources" / s["Fichier"]
        checks[f"source {s['Fichier']}"] = p.exists() and sha(p) == s["SHA256"]
    jdbc = JDBC_ROOT
    checks["JDBC jar"] = (jdbc / "jars" / "mssql-jdbc-13.6.0.jre11.jar").exists()
    checks["JDBC DLL x64"] = (jdbc / "auth" / "x64" / "mssql-jdbc_auth-13.6.0.x64.dll").exists()
    checks["Pentaho PDI"] = (PENTAHO_ROOT / "data-integration" / "lib").exists()
    checks["ODBC Driver 18"] = "ODBC Driver 18 for SQL Server" in pyodbc.drivers()
    checks["pipeline ML"] = (ML / "run_ml.ps1").exists() and (ML / "src" / "run.py").exists()
    try:
        cn = pyodbc.connect("DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost,1433;DATABASE=CampusPulseDW;"
                            "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes", timeout=10)
        checks["SQL Server CampusPulseDW"] = cn.cursor().execute("SELECT DB_NAME()").fetchone()[0] == "CampusPulseDW"
        cn.close()
    except pyodbc.Error:
        checks["SQL Server CampusPulseDW"] = False
    for k, v in checks.items():
        print(f"PREREQ {'OK ' if v else 'KO '} {k}")
    return 0 if all(checks.values()) else 1


def current_extract_hashes():
    from data import sql_inputs
    return sql_inputs(SERVER)[3]["extract_sha256"]


def export_consistent() -> tuple[bool, str]:
    if not (CSV.exists() and RESULTS.exists()):
        return False, "aucun export SQL"
    res = json.loads(RESULTS.read_text(encoding="utf-8"))
    with CSV.open(encoding="utf-8") as fh:
        next(fh)
        run_ids = {line.split(",")[1] for line in fh if line.strip()}
    if res.get("mode") != "sql" or not (res.get("rapprochement") or {}).get("conforme") or run_ids != {res["run_id"]}:
        return False, "export SQL incomplet ou RunID incoherent"
    if res["provenance"]["extract_sha256"] != current_extract_hashes():
        return False, "le DW a change depuis l'export"
    return True, f"export {res['run_id']} coherent avec le DW actuel"


def ml(mode: str) -> int:
    if mode in ("auto", "reuse"):
        ok, why = export_consistent()
        print(f"ML {mode}: {why}")
        if ok:
            print("ML: reutilisation de l'export existant, aucun reentrainement.")
            return 0
        if mode == "reuse":
            return 1
    cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ML / "run_ml.ps1"), "-Mode", "sql"]
    print("ML: execution du pipeline existant en mode SQL")
    return subprocess.run(cmd, cwd=ROOT).returncode


def check_csv() -> int:
    import joblib
    import numpy as np
    import pandas as pd
    from data import ID, build_dataset, sql_inputs
    from modeling import model_input, p_admis, predict_average, temporal_partitions

    res = json.loads(RESULTS.read_text(encoding="utf-8"))
    raw = CSV.read_text(encoding="utf-8")
    df = pd.read_csv(CSV, dtype=str, keep_default_na=False)
    extracted = sql_inputs(SERVER)
    data = build_dataset(*extracted[:3])
    s5 = temporal_partitions(data)[3]
    x = model_input(s5)
    clf = joblib.load(ML / "models" / "sql" / "classification.joblib")
    reg = joblib.load(ML / "models" / "sql" / "regression.joblib")
    ref = pd.DataFrame({ID: s5[ID].to_numpy(), "cls": clf.predict(x), "p": p_admis(clf, x), "m": predict_average(reg, x)})
    m = df.merge(ref, on=ID, how="outer", indicator=True)
    p = pd.to_numeric(df["ProbabiliteAdmis"], errors="coerce")
    sc = pd.to_numeric(df["ScoreConfiance"], errors="coerce")
    mo = pd.to_numeric(df["MoyennePredite"], errors="coerce")
    exp_score = np.where(df["ClassePredite"].eq("Admis"), p, 1 - p)
    both = m[m["_merge"].eq("both")]
    checks = {
        "en_tete_exact": raw.split("\n", 1)[0] == ",".join(COLS),
        "240_lignes": len(df) == 240,
        "ids_uniques": df[ID].is_unique,
        "ids_s5_du_dw": set(df[ID]) == set(s5[ID]) and len(m) == 240,
        "un_run_id_egal_resultats_json": set(df["PredictionRunID"]) == {res["run_id"]},
        "mode_sql_rapprochement_conforme": res["mode"] == "sql" and res["rapprochement"]["conforme"] is True,
        "extractions_dw_identiques_a_l_export": res["provenance"]["extract_sha256"] == extracted[3]["extract_sha256"],
        "version_modele": set(df["ModelVersion"]) == {res["model_version"]},
        "classes_autorisees": df["ClassePredite"].isin(["Admis", "Non admis"]).all(),
        "probabilites_0_1": p.notna().all() and p.between(0, 1).all(),
        "scores_0_1": sc.notna().all() and sc.between(0, 1).all(),
        "score_egal_p_classe_predite": bool(np.all(np.abs(sc - exp_score) <= 1.5e-6)),
        "probabilite_egale_predict_proba_admis_du_modele": bool(np.allclose(both["ProbabiliteAdmis"].astype(float), both["p"], atol=5e-7, rtol=0)),
        "classe_egale_predict_du_modele": bool((both["ClassePredite"] == both["cls"]).all()),
        "moyenne_egale_regression_du_modele": bool(np.allclose(both["MoyennePredite"].astype(float), both["m"], atol=5e-7, rtol=0)),
        "moyennes_non_nulles_0_20": mo.notna().all() and mo.between(0, 20).all(),
        "moyennes_bornees_par_ecretage": int(((mo == 0) | (mo == 20)).sum()) == 0,
        "is_predit_1": df["IsPredit"].eq("1").all(),
    }
    checks = {k: bool(v) for k, v in checks.items()}
    out = dict(csv=str(CSV.relative_to(ROOT)), csv_sha256=sha(CSV), run_id=res["run_id"], lignes=len(df), checks=checks,
               classes=df["ClassePredite"].value_counts().to_dict(), moyenne_min=float(mo.min()), moyenne_max=float(mo.max()),
               probabilite_min=float(p.min()), probabilite_max=float(p.max()),
               classe_moyenne_discordantes=int(((df["ClassePredite"] == "Admis") != (mo >= 12)).sum()))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "csv_check.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    for k, v in checks.items():
        print(f"CSV {'OK ' if v else 'KO '} {k}")
    return 0 if all(checks.values()) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["prereq", "ml", "check-csv"])
    ap.add_argument("--mode", choices=["auto", "retrain", "reuse"], default="auto")
    a = ap.parse_args()
    return {"prereq": prereq, "check-csv": check_csv}.get(a.step, lambda: ml(a.mode))()


if __name__ == "__main__":
    sys.exit(main())
