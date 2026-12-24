"""Test negatif de la reintegration : un export corrompu doit etre refuse en bloc par Pentaho (JB_20).

Cree une copie alteree de l'export dans validation/tmp (l'export reel n'est jamais modifie), lance JB_20 avec Kitchen
et verifie : echec du job, lot PREDICTIONS en FAILED, rejets traces par regle, aucune ligne ajoutee a dw.FactPrediction.
Resultat : validation/test_export_refuse.json. Cree un lot FAILED a chaque execution (utiliser --force pour relancer).
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pyodbc

ROOT = Path(__file__).resolve().parents[2]
VAL = Path(__file__).resolve().parent
SRC = ROOT / "06_DataMining" / "predictions" / "sql" / "predictions_s5.csv"
CONN = ("DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost,1433;DATABASE=CampusPulseDW;"
        "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes")
EXPECTED = {"PRED_PROBABILITE_INVALIDE", "PRED_CLASSE_INVALIDE", "PRED_HORS_S5", "PRED_DOUBLON", "PRED_SCORE_DEFINITION",
            "PRED_MOYENNE_HORS_BORNES"}


def main():
    out = VAL / "test_export_refuse.json"
    if out.exists() and "--force" not in sys.argv:
        print("Test deja execute:", json.loads(out.read_text(encoding="utf-8"))["resume"])
        return 0
    rows = list(csv.DictReader(SRC.open(encoding="utf-8")))
    cols = list(rows[0])
    rows[0]["ProbabiliteAdmis"] = "1.200000"                 # probabilite hors [0;1]
    rows[1]["ClassePredite"] = "Peut-etre"                    # classe non autorisee
    rows[2]["IDInscription"] = "INS_P2526S4_0001"             # inscription historique (S4)
    rows[3]["ScoreConfiance"] = "0.123456"                    # score != P(classe predite)
    rows[4]["MoyennePredite"] = "21.500000"                   # moyenne hors [0;20]
    rows.append(dict(rows[10]))                               # doublon
    tmp = VAL / "tmp"
    tmp.mkdir(exist_ok=True)
    bad = tmp / "predictions_s5_corrompu.csv"
    with bad.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    cn = pyodbc.connect(CONN, autocommit=True)
    cur = cn.cursor()
    before = cur.execute("SELECT COUNT(*), ISNULL(CHECKSUM_AGG(BINARY_CHECKSUM(*)),0) FROM dw.FactPrediction").fetchone()
    log = ROOT / "07_Integration" / "logs" / "test-export-refuse.log"
    r = subprocess.run(["cmd.exe", "/c", str(ROOT / "Run-Kitchen.bat"), f"/file:{ROOT / '07_Integration' / 'JB_20_Integration_Predictions.kjb'}",
                        "/level:Basic", f"/logfile:{log}", f"/param:CSV_FILE={bad}"], cwd=ROOT, capture_output=True)
    after = cur.execute("SELECT COUNT(*), ISNULL(CHECKSUM_AGG(BINARY_CHECKSUM(*)),0) FROM dw.FactPrediction").fetchone()
    lot = cur.execute("SELECT TOP 1 BatchID, Status, Message FROM etl.BatchExecution WHERE JobName=N'P4_INTEGRATION_PREDICTIONS' "
                      "ORDER BY BatchID DESC").fetchone()
    rules = {k: n for k, n in cur.execute("SELECT RuleCode, COUNT(*) FROM etl.RejectLog WHERE BatchID=? GROUP BY RuleCode", lot[0]).fetchall()}
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    gate = next((l.split("PRED_GATE=")[1] for l in text.splitlines() if "PRED_GATE=" in l), None)
    ok = r.returncode != 0 and lot[1] == "FAILED" and tuple(before) == tuple(after) and EXPECTED <= set(rules)
    res = dict(pass_=ok, kitchen_exit=r.returncode, lot=lot[0], lot_status=lot[1], rejets_par_regle=rules, gate=gate,
               factprediction_avant=list(before), factprediction_apres=list(after), fichier=str(bad.relative_to(ROOT)))
    res["pass"] = res.pop("pass_")
    res["resume"] = (f"lot {lot[0]} {lot[1]}, Kitchen exit {r.returncode}, rejets {sum(rules.values())} "
                     f"({', '.join(sorted(rules))}), FactPrediction {before[0]} -> {after[0]} lignes")
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(("PASS " if ok else "FAIL ") + res["resume"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
