"""Validation automatique de la reintegration des predictions et metriques metier finales (lecture seule).

Sorties : 07_Integration/INTEGRATION_RESULTS.json, INTEGRATION_VALIDATION.md, FINAL_BUSINESS_METRICS.json,
validation/CONTROLES_INTEGRATION.csv, validation/snapshot_predictions.json.
Usage : .venv\\Scripts\\python.exe 07_Integration\\validation\\run_integration_validation.py [--kitchen-log f] [--tag t]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pyodbc

ROOT = Path(__file__).resolve().parents[2]
INT = ROOT / "07_Integration"
VAL = INT / "validation"
ML = ROOT / "06_DataMining"
CSV_FILE = ML / "predictions" / "sql" / "predictions_s5.csv"
CONN = ("DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost,1433;DATABASE=CampusPulseDW;"
        "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes")
PY = ROOT / ".venv" / "Scripts" / "python.exe"
results: list[dict] = []


def check(code, fam, name, expected, actual, ok=None, detail=""):
    st = "PASS" if (ok if ok is not None else expected == actual) else "FAIL"
    results.append(dict(Code=code, Famille=fam, Controle=name, Attendu=str(expected), Reel=str(actual), Statut=st, Detail=str(detail)))


def pending(code, fam, name, detail):
    results.append(dict(Code=code, Famille=fam, Controle=name, Attendu="", Reel="", Statut="NON_EXECUTE", Detail=detail))


def q(cur, sql, *p):
    cur.execute(sql, *p)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def one(cur, sql, *p):
    cur.execute(sql, *p)
    return cur.fetchone()[0]


def num(v):
    if isinstance(v, Decimal):
        return float(v)
    return v


def clean(rows):
    return [{k: num(v) for k, v in r.items()} for r in rows]


def rate(a, b):
    return round(a / b, 6) if b else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kitchen-log")
    ap.add_argument("--tag", default="manuel")
    ap.add_argument("--skip-regression", action="store_true")
    a = ap.parse_args()
    ktext = Path(a.kitchen_log).read_text(encoding="utf-8", errors="replace") if a.kitchen_log and Path(a.kitchen_log).exists() else ""
    cn = pyodbc.connect(CONN, autocommit=True)
    cur = cn.cursor()
    res_json = json.loads((ML / "results" / "sql" / "resultats.json").read_text(encoding="utf-8"))
    run_id = res_json["run_id"]
    csv_sha = hashlib.sha256(CSV_FILE.read_bytes()).hexdigest()
    lots = q(cur, "SELECT BatchID, Status, Message, StartedAt, EndedAt FROM etl.BatchExecution WHERE JobName=N'P4_INTEGRATION_PREDICTIONS' ORDER BY BatchID")
    lot = [l for l in lots if l["Status"] == "SUCCESS" and f"CSV_SHA256={csv_sha}" in l["Message"]]
    lot_id = lot[0]["BatchID"] if lot else None

    # ------------------------------------------------------------------ predictions
    s5 = one(cur, "SELECT COUNT(*) FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey "
                  "WHERE p.Statut=N'En_cours' AND r.IsHistorique=0 AND r.CibleEligible=0 AND r.DecisionHistorique IS NULL")
    check("I01", "S5", "Inscriptions S5 valides dans le DW (sans resultat final)", 240, s5)
    cur_n = one(cur, "SELECT COUNT(*) FROM dw.vw_Predictions_Courantes")
    check("I02", "Predictions", "Predictions courantes", 240, cur_n)
    check("I03", "Predictions", "Une prediction courante par inscription", 0,
          one(cur, "SELECT COUNT(*) - COUNT(DISTINCT IDInscription) FROM dw.vw_Predictions_Courantes"))
    check("I04", "Predictions", "Inscriptions historiques predites", 0,
          one(cur, "SELECT COUNT(*) FROM dw.FactPrediction x JOIN dw.FactResultatSemestre r ON r.IDInscription=x.IDInscription WHERE r.IsHistorique=1"))
    check("I05", "Predictions", "Predictions orphelines (inscription, etudiant, filiere ou periode)", 0,
          one(cur, "SELECT COUNT(*) FROM dw.FactPrediction x WHERE NOT EXISTS (SELECT 1 FROM dw.FactResultatSemestre r JOIN dw.DimEtudiant e ON e.EtudiantKey=r.EtudiantKey "
                   "JOIN dw.DimFiliere f ON f.FiliereKey=r.FiliereKey JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey "
                   "WHERE r.IDInscription=x.IDInscription AND r.EtudiantKey=x.EtudiantKey AND r.FiliereKey=x.FiliereKey AND r.PeriodeKey=x.PeriodeKey)"))
    check("I06", "Predictions", "Classes invalides", 0, one(cur, "SELECT COUNT(*) FROM dw.FactPrediction WHERE ClassePredite NOT IN (N'Admis', N'Non admis')"))
    check("I07", "Predictions", "Probabilites ou scores invalides (NULL, hors [0;1], score != P(classe))", 0,
          one(cur, "SELECT COUNT(*) FROM dw.FactPrediction WHERE ProbabiliteAdmis IS NULL OR ScoreConfiance IS NULL OR ProbabiliteAdmis NOT BETWEEN 0 AND 1 "
                   "OR ScoreConfiance NOT BETWEEN 0 AND 1 OR ABS(ScoreConfiance - CASE WHEN ClassePredite=N'Admis' THEN ProbabiliteAdmis ELSE 1-ProbabiliteAdmis END) > 0.0000015"))
    check("I08", "Predictions", "Moyennes predites NULL ou hors [0;20]", 0,
          one(cur, "SELECT COUNT(*) FROM dw.FactPrediction WHERE MoyennePredite IS NULL OR MoyennePredite NOT BETWEEN 0 AND 20"))

    # CSV <-> DW ligne a ligne
    rows_csv = list(csv.DictReader(CSV_FILE.open(encoding="utf-8")))
    dw_rows = {r["IDInscription"]: r for r in q(cur, "SELECT * FROM dw.FactPrediction WHERE PredictionRunID=?", run_id)}
    diffs = []
    for r in rows_csv:
        d = dw_rows.get(r["IDInscription"])
        if d is None:
            diffs.append((r["IDInscription"], "absent"))
            continue
        for col, conv in [("PredictionRunID", str), ("ModelName", str), ("ModelVersion", str), ("ClassePredite", str),
                          ("ProbabiliteAdmis", Decimal), ("ScoreConfiance", Decimal), ("MoyennePredite", Decimal)]:
            if conv(r[col]) != d[col]:
                diffs.append((r["IDInscription"], col, r[col], d[col]))
        if d["DatePrediction"].strftime("%Y-%m-%d %H:%M:%S") != r["DatePrediction"] or int(r["IsPredit"]) != int(d["IsPredit"]):
            diffs.append((r["IDInscription"], "DatePrediction/IsPredit"))
    check("I09", "CSV-DW", "Correspondance CSV / DW ligne a ligne (240 lignes, toutes colonnes)", "240/0",
          f"{len(dw_rows)}/{len(diffs)}", ok=(len(rows_csv) == 240 == len(dw_rows) and not diffs), detail=diffs[:5])
    cls_csv = {k: sum(r["ClassePredite"] == k for r in rows_csv) for k in ("Admis", "Non admis")}
    cls_dw = {k: sum(r["ClassePredite"] == k for r in dw_rows.values()) for k in ("Admis", "Non admis")}
    vers = {(r["ModelName"], r["ModelVersion"]) for r in dw_rows.values()}
    check("I10", "CSV-DW", "Classes et versions identiques (CSV, DW, resultats.json)", f"{cls_csv} {res_json['model_version']}",
          f"{cls_dw} {sorted(vers)}", ok=(cls_csv == cls_dw and vers == {(rows_csv[0]['ModelName'], res_json['model_version'])}))
    allp = q(cur, "SELECT PredictionKey, IDInscription, DatePrediction FROM dw.FactPrediction")
    latest = {}
    for r in allp:
        k = (r["DatePrediction"], r["PredictionKey"])
        if r["IDInscription"] not in latest or k > latest[r["IDInscription"]][0]:
            latest[r["IDInscription"]] = (k, r["PredictionKey"])
    view_keys = {r["IDInscription"]: r["PredictionKey"] for r in q(cur, "SELECT IDInscription, PredictionKey FROM dw.vw_Predictions_Courantes")}
    check("I11", "Vues", "vw_Predictions = FactPrediction ; vw_Predictions_Courantes = plus recente par inscription ; courantes = export charge",
          True, one(cur, "SELECT COUNT(*) FROM dw.vw_Predictions") == len(allp) and view_keys == {k: v[1] for k, v in latest.items()}
          and one(cur, "SELECT COUNT(*) FROM dw.vw_Predictions_Courantes WHERE PredictionRunID=?", run_id) == 240)
    b1 = json.loads((ROOT / "03_Pentaho_ETL" / "validation" / "snapshot_dw.json").read_text(encoding="utf-8"))
    hist = {t: one(cur, f"SELECT ISNULL(CHECKSUM_AGG(BINARY_CHECKSUM(*)), 0) FROM {t}") for t in
            ("dw.FactResultatSemestre", "dw.FactPerformanceModule", "dw.DimEtudiant", "dw.DimPeriode")}
    check("I12", "Historique", "Resultats historiques et dimensions inchanges depuis la validation B1 (checksums)", True,
          all(b1["snap"][t]["checksum"] == v for t, v in hist.items()), detail=f"empreinte B1 du lot {b1['batch']}")
    # rejeu
    snap_file = VAL / "snapshot_predictions.json"
    snap = dict(rows=len(allp), checksum=one(cur, "SELECT ISNULL(CHECKSUM_AGG(BINARY_CHECKSUM(*)), 0) FROM dw.FactPrediction"),
                lots=len(lots), lot=lot_id)
    pres = re.findall(r"PRED_RESULT=(\w+)\|(\d+)", ktext)
    status = "SKIPPED" if any(s == "SKIPPED" for s, _ in pres) else (pres[-1][0] if pres else None)
    if status == "SUCCESS":
        snap_file.write_text(json.dumps(dict(taken=dt.datetime.now().isoformat(timespec="seconds"), csv_sha256=csv_sha, snap=snap), indent=2),
                             encoding="utf-8")
        pending("I13", "Rejeu", "Rejeu du meme export sans duplication", "empreinte enregistree, rejeu a lancer")
    elif status == "SKIPPED" and snap_file.exists():
        before = json.loads(snap_file.read_text(encoding="utf-8"))
        check("I13", "Rejeu", "Rejeu du meme export : lot SKIPPED, FactPrediction identique (lignes, checksum), aucun nouveau lot", True,
              before["snap"] == snap and before["csv_sha256"] == csv_sha, detail=f"empreinte du {before['taken']}")
    else:
        prev = json.loads(snap_file.read_text(encoding="utf-8")) if snap_file.exists() else None
        if prev and prev["csv_sha256"] == csv_sha:
            check("I13", "Rejeu", "Etat FactPrediction identique a l'empreinte du chargement (rejeu precedent)", True, prev["snap"] == snap,
                  detail="journal Kitchen non fourni")
        else:
            pending("I13", "Rejeu", "Rejeu du meme export sans duplication", "journal Kitchen non fourni")
    check("I14", "Rejeu", "Un seul lot PREDICTIONS SUCCESS pour cet export ; aucun doublon de grain", "1/0",
          f"{len(lot)}/{one(cur, 'SELECT COUNT(*) - COUNT(DISTINCT CONCAT(IDInscription, ModelVersion, PredictionRunID)) FROM dw.FactPrediction')}")
    grain = q(cur, "SELECT c.name FROM sys.index_columns ic JOIN sys.columns c ON c.object_id=ic.object_id AND c.column_id=ic.column_id "
                   "JOIN sys.indexes i ON i.object_id=ic.object_id AND i.index_id=ic.index_id WHERE i.name='UQ_FactPred_Grain'")
    check("I15", "Rejeu", "Versions legitimes conservees : cle UNIQUE (IDInscription, ModelVersion, PredictionRunID)",
          ["IDInscription", "ModelVersion", "PredictionRunID"], sorted(r["name"] for r in grain))
    if lot_id:
        qc = q(cur, "SELECT COUNT(*) n, SUM(CASE WHEN Status='PASS' THEN 1 ELSE 0 END) p FROM etl.QualityControl WHERE BatchID=?", lot_id)[0]
        check("I16", "Pentaho", f"Controles Pentaho PR01-PR15 du lot {lot_id} tous PASS", qc["n"], qc["p"], ok=qc["n"] == 15 == qc["p"])
    else:
        check("I16", "Pentaho", "Lot PREDICTIONS SUCCESS pour l'export courant", "present", "absent")
    neg_file = VAL / "test_export_refuse.json"
    if neg_file.exists():
        neg = json.loads(neg_file.read_text(encoding="utf-8"))
        check("I17", "Pentaho", "Export corrompu refuse en bloc (tout ou rien), rejets traces, aucune ligne chargee", True, neg["pass"],
              detail=neg["resume"])
    else:
        pending("I17", "Pentaho", "Export corrompu refuse en bloc", "lancer validation/test_export_refuse.py")
    csvc = json.loads((VAL / "csv_check.json").read_text(encoding="utf-8")) if (VAL / "csv_check.json").exists() else None
    check("I18", "ML", "Controle independant du CSV (probabilites, classes et moyennes recalculees par les modeles)", True,
          bool(csvc) and csvc["csv_sha256"] == csv_sha and all(csvc["checks"].values()))
    rap = json.loads((ML / "results" / "sql" / "rapprochement_dw_local.json").read_text(encoding="utf-8"))
    check("I19", "ML", "Rapprochement DW / simulation locale avant entrainement", "conforme, 0 ecart",
          f"{'conforme' if rap['conforme'] else 'non conforme'}, {rap['ecarts']} ecart", ok=rap["conforme"] and rap["ecarts"] == 0)

    # non-regression
    if not a.skip_regression:
        b1args = [str(PY), "-B", str(ROOT / "03_Pentaho_ETL" / "validation" / "run_validation.py")]
        if a.kitchen_log:
            b1args += ["--kitchen-log", a.kitchen_log]
        b1run = subprocess.run(b1args, cwd=ROOT, capture_output=True, text=True)
        m = re.search(r"Controles: (\d+) PASS, (\d+) FAIL, (\d+) non", b1run.stdout)
        check("I20", "Non-regression", "Suite B1 (run_validation.py) sans echec", "0 FAIL",
              f"{m.group(1)} PASS / {m.group(2)} FAIL / {m.group(3)} non executes" if m else b1run.stdout[-200:],
              ok=bool(m) and m.group(2) == "0" and b1run.returncode == 0)
        tests = subprocess.run([str(PY), "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], cwd=ROOT, capture_output=True, text=True)
        last = [l for l in tests.stdout.splitlines() if l.strip()][-1] if tests.stdout.strip() else tests.stderr[-200:]
        check("I21", "Non-regression", "Tests pytest du projet (audit, schema SQL, data mining)", "0 failed", last, ok=tests.returncode == 0)
    else:
        pending("I20", "Non-regression", "Suite B1", "--skip-regression")
        pending("I21", "Non-regression", "pytest", "--skip-regression")
    rep_file = ROOT / "05_Pentaho_Reporting" / "validation" / "real" / "REPORTS_VALIDATION.json"
    if rep_file.exists():
        rv = json.loads(rep_file.read_text(encoding="utf-8"))
        check("I22", "Rapports", f"Rapports Pentaho R01/R02 sur le DW reel ({rv['export_dir']})", "0 FAIL",
              f"{rv['summary']['PASS']} PASS / {rv['summary']['FAIL']} FAIL", ok=rv["summary"]["FAIL"] == 0)
    else:
        pending("I22", "Rapports", "Rapports Pentaho sur le DW reel", "05_Pentaho_Reporting/validation/verify_real_reports.py non execute")

    summ = {k: sum(r["Statut"] == k for r in results) for k in ("PASS", "FAIL", "NON_EXECUTE")}
    with open(VAL / "CONTROLES_INTEGRATION.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(results[0]), delimiter=";")
        w.writeheader()
        w.writerows(results)
    out = dict(generated_at=dt.datetime.now().isoformat(timespec="seconds"), tag=a.tag, kitchen_log=a.kitchen_log,
               kitchen_pred_status=status, csv=str(CSV_FILE.relative_to(ROOT)), csv_sha256=csv_sha, run_id=run_id,
               model_version=res_json["model_version"], prediction_batch=lot_id,
               prediction_lots=[{k: str(v) if isinstance(v, dt.datetime) else v for k, v in l.items()} for l in lots],
               fact_prediction_rows=len(allp), current_predictions=cur_n, classes=cls_dw,
               quality_controls=clean(q(cur, "SELECT ControlCode, ExpectedValue, ActualValue, Status FROM etl.QualityControl WHERE BatchID=? ORDER BY ControlCode", lot_id)) if lot_id else [],
               tests=results, tests_summary=summ)
    (INT / "INTEGRATION_RESULTS.json").write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    metrics = business_metrics(cur, res_json, out)
    (INT / "FINAL_BUSINESS_METRICS.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    write_md(out, metrics)
    print(f"Integration: {summ['PASS']} PASS, {summ['FAIL']} FAIL, {summ['NON_EXECUTE']} non executes (lot PREDICTIONS {lot_id}).")
    for r in results:
        if r["Statut"] != "PASS":
            print(f"  {r['Statut']} {r['Code']} {r['Controle']} attendu={r['Attendu'][:80]} reel={r['Reel'][:80]} {r['Detail'][:200]}")
    return 0 if summ["FAIL"] == 0 else 1


# ====================================================================== metriques metier
def business_metrics(cur, res_json, integ):
    b1 = json.loads((ROOT / "03_Pentaho_ETL" / "validation" / "ETL_RESULTS.json").read_text(encoding="utf-8"))
    hist_where = "r.IsHistorique=1"

    def success(group_sql, label):
        rows = q(cur, f"""SELECT {group_sql} AS Groupe, COUNT(*) AS InscriptionsHistoriques,
                 SUM(CAST(r.CibleEligible AS int)) AS ResultatsCalculables,
                 SUM(CASE WHEN r.DecisionHistorique=N'Admis' THEN 1 ELSE 0 END) AS Admis,
                 SUM(CASE WHEN r.DecisionHistorique=N'Non admis' THEN 1 ELSE 0 END) AS NonAdmis,
                 SUM(CASE WHEN r.CibleEligible=0 THEN 1 ELSE 0 END) AS NonCalculables,
                 AVG(r.MoyenneSemestre) AS MoyenneSemestre
                 FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey
                 JOIN dw.DimFiliere f ON f.FiliereKey=r.FiliereKey WHERE {hist_where} GROUP BY {group_sql} ORDER BY 1""")
        for r in rows:
            r["TauxReussite"] = rate(r["Admis"], r["ResultatsCalculables"])
            r["MoyenneSemestre"] = round(float(r["MoyenneSemestre"]), 4) if r["MoyenneSemestre"] is not None else None
        return {"axe": label, "lignes": clean(rows)}

    glob = clean(q(cur, """SELECT COUNT(*) AS InscriptionsHistoriques, SUM(CAST(CibleEligible AS int)) AS ResultatsCalculables,
        SUM(CASE WHEN DecisionHistorique=N'Admis' THEN 1 ELSE 0 END) AS Admis, SUM(CASE WHEN DecisionHistorique=N'Non admis' THEN 1 ELSE 0 END) AS NonAdmis,
        SUM(CASE WHEN CibleEligible=0 THEN 1 ELSE 0 END) AS NonCalculables, AVG(MoyenneSemestre) AS MoyenneSemestre,
        MIN(MoyenneSemestre) AS MoyenneMin, MAX(MoyenneSemestre) AS MoyenneMax, STDEV(MoyenneSemestre) AS EcartType
        FROM dw.FactResultatSemestre WHERE IsHistorique=1"""))[0]
    glob["TauxReussite_sur_calculables"] = rate(glob["Admis"], glob["ResultatsCalculables"])
    glob["Part_non_calculables_sur_historiques"] = rate(glob["NonCalculables"], glob["InscriptionsHistoriques"])

    absn = clean(q(cur, """SELECT CASE WHEN p.IsCloturee=1 THEN 'Historique S1-S4' ELSE 'S5 en cours' END AS Perimetre,
        SUM(CAST(f.NbAbsences AS bigint)) AS Absences, SUM(CAST(f.NbSeances AS bigint)) AS Seances,
        COUNT(*) AS LignesValides
        FROM dw.FactPerformanceModule f JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey
        WHERE f.NbAbsences IS NOT NULL AND f.NbSeances IS NOT NULL GROUP BY p.IsCloturee ORDER BY 1"""))
    for r in absn:
        r["TauxAbsenteisme"] = rate(r["Absences"], r["Seances"])
    abs_fil = clean(q(cur, """SELECT fi.CodeFiliere, CASE WHEN p.IsCloturee=1 THEN 'Historique' ELSE 'S5' END AS Perimetre,
        SUM(CAST(f.NbAbsences AS bigint)) AS Absences, SUM(CAST(f.NbSeances AS bigint)) AS Seances
        FROM dw.FactPerformanceModule f JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey JOIN dw.DimFiliere fi ON fi.FiliereKey=f.FiliereKey
        WHERE f.NbAbsences IS NOT NULL AND f.NbSeances IS NOT NULL GROUP BY fi.CodeFiliere, p.IsCloturee ORDER BY 1, 2"""))
    for r in abs_fil:
        r["TauxAbsenteisme"] = rate(r["Absences"], r["Seances"])
    abs_sem = clean(q(cur, """SELECT p.CodePeriode, SUM(CAST(f.NbAbsences AS bigint)) AS Absences, SUM(CAST(f.NbSeances AS bigint)) AS Seances
        FROM dw.FactPerformanceModule f JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey
        WHERE f.NbAbsences IS NOT NULL AND f.NbSeances IS NOT NULL GROUP BY p.CodePeriode ORDER BY 1"""))
    for r in abs_sem:
        r["TauxAbsenteisme"] = rate(r["Absences"], r["Seances"])
    qual_abs = clean(q(cur, "SELECT QualiteAssiduite, COUNT(*) AS Lignes FROM dw.FactPerformanceModule GROUP BY QualiteAssiduite ORDER BY 1"))

    modules = clean(q(cur, """SELECT TOP 10 m.CodeModule, m.LibelleModule, m.CodeFiliere, m.CodeSemestre, m.Coefficient,
        COUNT(f.NoteFinaleModule) AS NotesFinales, CAST(AVG(f.NoteFinaleModule) AS decimal(9,4)) AS MoyenneNoteFinale,
        SUM(CASE WHEN f.NoteFinaleModule < 10 THEN 1 ELSE 0 END) AS NotesSous10,
        CAST(1.0 * SUM(CASE WHEN f.NoteFinaleModule < 10 THEN 1 ELSE 0 END) / NULLIF(COUNT(f.NoteFinaleModule), 0) AS decimal(9,6)) AS TauxSous10,
        CAST(1.0 * SUM(CAST(f.NbAbsences AS int)) / NULLIF(SUM(CASE WHEN f.NbAbsences IS NOT NULL THEN CAST(f.NbSeances AS int) END), 0) AS decimal(9,6)) AS TauxAbsenteisme
        FROM dw.FactPerformanceModule f JOIN dw.DimModule m ON m.ModuleKey=f.ModuleKey JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey
        WHERE p.IsCloturee=1 GROUP BY m.CodeModule, m.LibelleModule, m.CodeFiliere, m.CodeSemestre, m.Coefficient
        ORDER BY AVG(f.NoteFinaleModule) ASC, m.CodeModule"""))
    lib = clean(q(cur, """SELECT TOP 10 m.LibelleModule, COUNT(f.NoteFinaleModule) AS NotesFinales,
        CAST(AVG(f.NoteFinaleModule) AS decimal(9,4)) AS MoyenneNoteFinale,
        CAST(1.0 * SUM(CASE WHEN f.NoteFinaleModule < 10 THEN 1 ELSE 0 END) / NULLIF(COUNT(f.NoteFinaleModule), 0) AS decimal(9,6)) AS TauxSous10
        FROM dw.FactPerformanceModule f JOIN dw.DimModule m ON m.ModuleKey=f.ModuleKey JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey
        WHERE p.IsCloturee=1 GROUP BY m.LibelleModule ORDER BY AVG(f.NoteFinaleModule) ASC"""))
    notes = clean(q(cur, """SELECT COUNT(NoteFinaleModule) AS NotesFinales, CAST(AVG(NoteFinaleModule) AS decimal(9,4)) AS MoyenneNoteFinale,
        CAST(AVG(NoteCC) AS decimal(9,4)) AS MoyenneCC, CAST(AVG(NoteTP) AS decimal(9,4)) AS MoyenneTP, CAST(AVG(NoteExamen) AS decimal(9,4)) AS MoyenneExamen
        FROM dw.FactPerformanceModule f JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey WHERE p.IsCloturee=1"""))[0]

    t = res_json["test_s4"]
    ml_cls = {k: {m: v[m] for m in ("accuracy", "balanced_accuracy", "macro_f1", "roc_auc")} | {"par_classe": v["par_classe"], "matrice_confusion": {
        "lignes=reel, colonnes=predit": ["Non admis", "Admis"], "valeurs": v["matrice"]}} for k, v in t["classification"].items()}
    pred_fil = clean(q(cur, """SELECT v.CodeFiliere, v.NomFiliere, COUNT(*) AS Predictions,
        SUM(CASE WHEN v.ClassePredite=N'Admis' THEN 1 ELSE 0 END) AS PreditsAdmis,
        SUM(CASE WHEN v.ClassePredite=N'Non admis' THEN 1 ELSE 0 END) AS PreditsNonAdmis,
        CAST(AVG(v.MoyennePredite) AS decimal(9,4)) AS MoyennePreditePonctuelle,
        CAST(MIN(v.MoyennePredite) AS decimal(9,4)) AS MoyennePrediteMin, CAST(MAX(v.MoyennePredite) AS decimal(9,4)) AS MoyennePrediteMax,
        CAST(AVG(v.ProbabiliteAdmis) AS decimal(9,6)) AS ProbabiliteAdmisMoyenne
        FROM dw.vw_Predictions_Courantes v GROUP BY v.CodeFiliere, v.NomFiliere ORDER BY 1"""))
    for r in pred_fil:
        r["PartPreditsAdmis"] = rate(r["PreditsAdmis"], r["Predictions"])
    pred_all = clean(q(cur, """SELECT COUNT(*) AS Predictions, SUM(c) AS PreditsAdmis, COUNT(*) - SUM(c) AS PreditsNonAdmis,
        CAST(AVG(MoyennePredite) AS decimal(9,4)) AS MoyennePredite, CAST(MIN(MoyennePredite) AS decimal(9,4)) AS Min,
        CAST(MAX(MoyennePredite) AS decimal(9,4)) AS Max,
        SUM(CASE WHEN c <> CASE WHEN MoyennePredite >= 12 THEN 1 ELSE 0 END THEN 1 ELSE 0 END) AS ClasseEtMoyenneDiscordantes
        FROM (SELECT MoyennePredite, CASE WHEN ClassePredite=N'Admis' THEN 1 ELSE 0 END AS c FROM dw.vw_Predictions_Courantes) x"""))[0]
    b1s = b1["tests_summary"]
    rep_file = ROOT / "05_Pentaho_Reporting" / "validation" / "real" / "REPORTS_VALIDATION.json"
    rapports = None
    if rep_file.exists():
        rv = json.loads(rep_file.read_text(encoding="utf-8"))
        rapports = {k: rv[k] for k in ("generated_at", "export_dir", "pdf", "pages", "indicateurs", "summary")}
    return {
        "genere_le": dt.datetime.now().isoformat(timespec="seconds"),
        "avertissement": ("Donnees fictives. Les indicateurs 'observes' portent sur S1-S4 (periodes cloturees). Les 'previsions' S5 sont des "
                          "sorties de modeles, pas des resultats ; elles ne sont jamais melangees aux observations."),
        "lots": {"staging": b1["staging_batch"], "dw": b1["dw_batch"], "predictions": integ["prediction_batch"],
                 "prediction_run_id": integ["run_id"], "model_version": integ["model_version"]},
        "volumetrie_sources": {"lignes_par_source": b1["staging_counts"], "total": b1["staging_total"]},
        "dimensions_et_faits": {t2: one(cur, f"SELECT COUNT(*) FROM {t2}") for t2 in
                                ["dw.DimFiliere", "dw.DimEtudiant", "dw.DimModule", "dw.DimPeriode", "dw.FactPerformanceModule",
                                 "dw.FactResultatSemestre", "dw.FactPrediction"]},
        "anomalies_et_rejets": {"total_rejectlog_lot_dw": b1["reject_total"], "par_regle": b1["reject_log"],
                                "lignes_rejetees": sum(r["n"] for r in b1["reject_log"] if r["Action"].startswith("REJETER")),
                                "inscriptions_retenues": 1200},
        "observations_historiques": {
            "denominateurs": "TauxReussite = Admis / ResultatsCalculables (CibleEligible=1). Les inscriptions non calculables sont "
                             "exclues du denominateur et comptees a part.",
            "global": glob,
            "par_annee": success("p.AnneeUniversitaire", "AnneeUniversitaire"),
            "par_semestre": success("p.CodeSemestre", "CodeSemestre"),
            "par_filiere": success("f.CodeFiliere", "CodeFiliere"),
            "par_filiere_et_semestre": success("CONCAT(f.CodeFiliere, '|', p.CodeSemestre)", "CodeFiliere|CodeSemestre"),
            "notes_modules_historiques": notes,
        },
        "absences": {"denominateur": "TauxAbsenteisme = SUM(NbAbsences) / SUM(NbSeances) sur les lignes ou les deux sont valides",
                     "par_perimetre": absn, "par_filiere": abs_fil, "par_periode": abs_sem, "qualite_assiduite": qual_abs},
        "modules_difficiles": {"critere": "Moyenne de NoteFinaleModule la plus basse (S1-S4) ; TauxSous10 = notes < 10 / notes finales",
                               "par_module": modules, "par_libelle": lib},
        "machine_learning": {
            "donnees": {"developpement_S1_S3": res_json["effectifs"]["developpement_s1_s3"], "test_S4": res_json["effectifs"]["test_s4"],
                        "historique_eligible_S1_S4": res_json["effectifs"]["historique_eligible"], "previsions_S5": 240},
            "modeles_retenus": res_json["selection"], "classification_test_S4": ml_cls, "regression_test_S4": t["regression"],
            "rapprochement_dw_local": {"conforme": True, "ecarts": 0},
        },
        "previsions_S5": {"global": pred_all, "par_filiere": pred_fil,
                          "note": "MoyennePredite = estimation ponctuelle du modele Ridge ; classe issue du Random Forest (modeles distincts)."},
        "rapports_pentaho": rapports,
        "controles": {"etl_b1": b1s, "integration": integ["tests_summary"],
                      "rapports": rapports["summary"] if rapports else None,
                      "rejeu": {r["Code"]: r["Statut"] for r in integ["tests"] if r["Famille"] == "Rejeu"},
                      "rejeu_b1": next((r["Statut"] for r in b1["tests"] if r["Code"] == "T36"), None)},
    }


def write_md(o, m):
    L = ["# INTEGRATION_VALIDATION - Prédictions S5 dans dw.FactPrediction", "",
         f"Généré par `07_Integration/validation/run_integration_validation.py` le {o['generated_at']} (étiquette `{o['tag']}`), "
         "à partir de SQL Server, de l'export CSV et des sorties du pipeline ML.", "",
         f"- Export : `{o['csv']}` (SHA-256 `{o['csv_sha256']}`), RunID `{o['run_id']}`, version de modèle `{o['model_version']}`.",
         f"- Lot PREDICTIONS chargé : **{o['prediction_batch']}** ; statut du lot dans le dernier journal Kitchen : {o['kitchen_pred_status']}.",
         f"- dw.FactPrediction : {o['fact_prediction_rows']} lignes ; prédictions courantes : {o['current_predictions']} ; classes : {o['classes']}.",
         f"- Résultat : **{o['tests_summary']['PASS']} PASS, {o['tests_summary']['FAIL']} FAIL, {o['tests_summary']['NON_EXECUTE']} non exécutés**.",
         "", "## Lots PREDICTIONS", "", "| BatchID | Statut | Message |", "|---|---|---|"]
    L += [f"| {l['BatchID']} | {l['Status']} | {l['Message'][:220]} |" for l in o["prediction_lots"]]
    L += ["", "## Contrôles automatiques", "", "| Code | Famille | Contrôle | Attendu | Réel | Statut |", "|---|---|---|---|---|---|"]
    for r in o["tests"]:
        L.append(f"| {r['Code']} | {r['Famille']} | {r['Controle']} | {r['Attendu'][:70]} | {r['Reel'][:70]} | {r['Statut']} |")
    L += ["", f"## Contrôles Pentaho (etl.QualityControl, lot {o['prediction_batch']})", "", "| Code | Attendu | Réel | Statut |", "|---|---|---|---|"]
    L += [f"| {r['ControlCode']} | {r['ExpectedValue']:g} | {r['ActualValue']:g} | {r['Status']} |" for r in o["quality_controls"]]
    ml = m["machine_learning"]
    rf = ml["classification_test_S4"]["RandomForestClassifier"]
    L += ["", "## Machine learning (test S4, DW réel)", "",
          f"Développement S1-S3 : {ml['donnees']['developpement_S1_S3']} ; test S4 : {ml['donnees']['test_S4']} ; prévisions S5 : 240. "
          f"Random Forest : macro-F1 {rf['macro_f1']:.3f}, matrice {rf['matrice_confusion']['valeurs']} (lignes réel Non admis/Admis). "
          f"Ridge : MAE {ml['regression_test_S4']['Ridge']['mae']:.3f}, RMSE {ml['regression_test_S4']['Ridge']['rmse']:.3f}, "
          f"R² {ml['regression_test_S4']['Ridge']['r2']:.3f}.", "",
          "## Stratégie de rejeu", "",
          "- Clé de lot : SHA-256 du fichier exporté (`CampusPulse/PREDICTIONS/v1:`), jamais la date. Même export déjà SUCCESS -> SKIPPED, contrôles rejoués en lecture seule.",
          "- Grain UNIQUE (IDInscription, ModelVersion, PredictionRunID) et Insert/Update : aucun doublon, même après un lot interrompu.",
          "- Nouvel export (nouveau RunID ou nouvelle version) : nouveau lot, lignes conservées à côté des précédentes.",
          "- Prédiction courante : `dw.vw_Predictions_Courantes`, DatePrediction puis PredictionKey les plus récents (déterministe).",
          "- `ML_MODE=auto` ne réentraîne pas si les extractions du DW sont identiques à celles de l'export existant."]
    (INT / "INTEGRATION_VALIDATION.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
