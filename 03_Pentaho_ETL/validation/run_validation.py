"""Suite de controles automatiques du DW CampusPulse (lecture seule).

Lit SQL Server (pyodbc, authentification Windows), les sources Excel (lecture seule) et la simulation
de reference de 01_Analyse/audit_sources.py. N'ecrit rien dans la base.

Sorties (03_Pentaho_ETL/validation/): CONTROLES_DW.csv, ETL_RESULTS.json, ETL_VALIDATION.md,
snapshot_dw.json (empreinte du DW apres un chargement reussi, pour le test de rejeu).

Usage: .venv\\Scripts\\python.exe 03_Pentaho_ETL\\validation\\run_validation.py [--kitchen-log chemin]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

import pyodbc

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
ETL = ROOT / "03_Pentaho_ETL"
sys.path.insert(0, str(ROOT / "01_Analyse"))
import audit_sources as A  # noqa: E402

CONN = ("DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost,1433;DATABASE=CampusPulseDW;"
        "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes")
EXPECTED_STG = {"Filieres": 4, "Etudiants": 240, "Modules": 80, "Periodes": 5, "Inscriptions": 1206,
                "Notes_CC_TP": 4805, "Assiduite": 4803, "Examens_Finaux": 3842}
EXPECTED_DW = {"dw.DimFiliere": 4, "dw.DimEtudiant": 240, "dw.DimModule": 80, "dw.DimPeriode": 5,
               "dw.FactPerformanceModule": 4800, "dw.FactResultatSemestre": 1200, "dw.FactPrediction": 0}
DW_TABLES = list(EXPECTED_DW)

results: list[dict] = []


def check(code, family, name, expected, actual, ok=None, detail=""):
    status = "PASS" if (ok if ok is not None else expected == actual) else "FAIL"
    results.append(dict(Code=code, Famille=family, Controle=name, Attendu=str(expected), Reel=str(actual),
                        Statut=status, Detail=detail))
    return status == "PASS"


def pending(code, family, name, detail):
    results.append(dict(Code=code, Famille=family, Controle=name, Attendu="", Reel="", Statut="NON_EXECUTE", Detail=detail))


def scalar(cur, sql, *p):
    cur.execute(sql, *p)
    return cur.fetchone()[0]


def rows(cur, sql, *p):
    cur.execute(sql, *p)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def snapshot(cur):
    """Empreinte du perimetre ETL (B1) : dimensions et faits historiques, lots et rejets des jobs P3.
    dw.FactPrediction et les lots PREDICTIONS relevent de la reintegration (07_Integration)."""
    snap = {}
    for t in DW_TABLES:
        if t == "dw.FactPrediction":
            continue
        snap[t] = dict(rows=scalar(cur, f"SELECT COUNT(*) FROM {t}"),
                       checksum=scalar(cur, f"SELECT ISNULL(CHECKSUM_AGG(BINARY_CHECKSUM(*)), 0) FROM {t}"))
    snap["etl.BatchExecution.max"] = scalar(cur, "SELECT MAX(BatchID) FROM etl.BatchExecution WHERE JobName LIKE N'P3.%'")
    snap["etl.RejectLog.rows"] = scalar(cur, "SELECT COUNT(*) FROM etl.RejectLog r JOIN etl.BatchExecution b ON b.BatchID=r.BatchID "
                                             "WHERE b.JobName LIKE N'P3.%'")
    return snap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kitchen-log", default=None)
    args = ap.parse_args()
    klog = Path(args.kitchen_log) if args.kitchen_log else None
    ktext = klog.read_text(encoding="utf-8", errors="replace") if klog and klog.exists() else ""
    cn = pyodbc.connect(CONN, autocommit=True)
    cur = cn.cursor()

    # ---------------------------------------------------------------- lots
    dw = rows(cur, "SELECT TOP 1 * FROM etl.BatchExecution WHERE JobName=N'P3.3_DW_COMPLET' AND Status=N'SUCCESS' ORDER BY BatchID DESC")
    if not dw:
        print("Aucun lot DW SUCCESS.")
        return 2
    dw = dw[0]
    dwb = dw["BatchID"]
    stg = int(re.search(r"STAGING_BATCH_ID=(\d+)", dw["Message"]).group(1))
    batches = rows(cur, "SELECT BatchID, JobName, Status, StartedAt, EndedAt, Message FROM etl.BatchExecution ORDER BY BatchID")

    # ---------------------------------------------------------------- T01 sources
    summary = json.loads((ROOT / "01_Analyse" / "audit_summary.json").read_text(encoding="utf-8"))
    present, same = 0, 0
    for s in summary["sources"]:
        p = ROOT / "00_sources" / s["Fichier"]
        if p.exists():
            present += 1
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            logged = scalar(cur, "SELECT FileSHA256 FROM etl.SourceFileLog WHERE BatchID=? AND SourceFile=?", stg, s["Fichier"])
            same += int(h == s["SHA256"] == logged)
    check("T01", "Sources", "Presence des huit sources Excel", 8, present)
    check("T02", "Sources", "Sources inchangees (SHA-256 = audit = SourceFileLog du lot staging)", 8, same)

    # ---------------------------------------------------------------- T03 volumetrie par lot
    tot = 0
    for src, n in EXPECTED_STG.items():
        a = scalar(cur, f"SELECT COUNT(*) FROM stg.{src} WHERE BatchID=?", stg)
        tot += a
        check(f"T03_{src}", "Volumetrie", f"stg.{src} lot {stg}", n, a)
    check("T03_TOTAL", "Volumetrie", f"Total staging lot {stg}", 14985, tot)
    abs_n = scalar(cur, "SELECT (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=? AND (UPPER(NoteCC)='ABS' OR UPPER(NoteTP)='ABS'))"
                        " + (SELECT COUNT(*) FROM stg.Examens_Finaux WHERE BatchID=? AND UPPER(NoteExamen)='ABS')", stg, stg)
    empty_n = scalar(cur, "SELECT (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=? AND NoteCC IS NULL) + (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=? AND NoteTP IS NULL)"
                          " + (SELECT COUNT(*) FROM stg.Examens_Finaux WHERE BatchID=? AND NoteExamen IS NULL) + (SELECT COUNT(*) FROM stg.Assiduite WHERE BatchID=? AND NbAbsences IS NULL)",
                     stg, stg, stg, stg)
    check("T04_ABS", "Volumetrie", "Valeurs ABS conservees en staging", 9, abs_n)
    check("T04_VIDES", "Volumetrie", "Cellules de mesure vides conservees en staging", 14, empty_n)
    for t, n in EXPECTED_DW.items():
        if t == "dw.FactPrediction":  # alimentee ensuite par le lot PREDICTIONS (B3), jamais par le lot DW
            check(f"T05_{t}", "Volumetrie", f"Lignes {t} chargees par le lot DW", n,
                  scalar(cur, f"SELECT COUNT(*) FROM {t} WHERE LoadBatchID=?", dwb))
            continue
        check(f"T05_{t}", "Volumetrie", f"Effectif {t}", n, scalar(cur, f"SELECT COUNT(*) FROM {t}"))

    # ---------------------------------------------------------------- integrite, unicite, orphelins
    orph = scalar(cur, """SELECT
      (SELECT COUNT(*) FROM dw.FactPerformanceModule f LEFT JOIN dw.DimEtudiant d ON d.EtudiantKey=f.EtudiantKey WHERE d.EtudiantKey IS NULL)
    + (SELECT COUNT(*) FROM dw.FactPerformanceModule f LEFT JOIN dw.DimModule d ON d.ModuleKey=f.ModuleKey WHERE d.ModuleKey IS NULL)
    + (SELECT COUNT(*) FROM dw.FactPerformanceModule f LEFT JOIN dw.DimPeriode d ON d.PeriodeKey=f.PeriodeKey WHERE d.PeriodeKey IS NULL)
    + (SELECT COUNT(*) FROM dw.FactPerformanceModule f LEFT JOIN dw.DimFiliere d ON d.FiliereKey=f.FiliereKey WHERE d.FiliereKey IS NULL)
    + (SELECT COUNT(*) FROM dw.FactResultatSemestre f LEFT JOIN dw.DimEtudiant d ON d.EtudiantKey=f.EtudiantKey WHERE d.EtudiantKey IS NULL)
    + (SELECT COUNT(*) FROM dw.FactResultatSemestre f LEFT JOIN dw.DimPeriode d ON d.PeriodeKey=f.PeriodeKey WHERE d.PeriodeKey IS NULL)
    + (SELECT COUNT(*) FROM dw.FactResultatSemestre f LEFT JOIN dw.DimFiliere d ON d.FiliereKey=f.FiliereKey WHERE d.FiliereKey IS NULL)""")
    check("T06", "Integrite", "Faits orphelins (cle substitut sans dimension)", 0, orph)
    check("T07", "Integrite", "Performances sans resultat semestriel", 0,
          scalar(cur, "SELECT COUNT(*) FROM dw.FactPerformanceModule f WHERE NOT EXISTS (SELECT 1 FROM dw.FactResultatSemestre r WHERE r.IDInscription=f.IDInscription)"))
    check("T08", "Integrite", "Coherence filiere/periode/etudiant entre les deux faits", 0,
          scalar(cur, "SELECT COUNT(*) FROM dw.FactPerformanceModule f JOIN dw.FactResultatSemestre r ON r.IDInscription=f.IDInscription "
                      "WHERE r.EtudiantKey<>f.EtudiantKey OR r.PeriodeKey<>f.PeriodeKey OR r.FiliereKey<>f.FiliereKey"))
    check("T09", "Integrite", "Module hors plan d'etudes (filiere x semestre)", 0,
          scalar(cur, "SELECT COUNT(*) FROM dw.FactPerformanceModule f JOIN dw.DimModule m ON m.ModuleKey=f.ModuleKey "
                      "JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey JOIN dw.DimFiliere fi ON fi.FiliereKey=f.FiliereKey "
                      "WHERE m.CodeFiliere<>fi.CodeFiliere OR m.CodeSemestre<>p.CodeSemestre"))
    dup = 0
    for t, k in [("dw.DimFiliere", "CodeFiliere"), ("dw.DimEtudiant", "CodeEtudiant"), ("dw.DimModule", "CodeModule"),
                 ("dw.DimPeriode", "CodePeriode"), ("dw.FactResultatSemestre", "IDInscription"),
                 ("dw.FactPerformanceModule", "CONCAT(IDInscription,'|',ModuleKey)")]:
        dup += scalar(cur, f"SELECT COUNT(*) - COUNT(DISTINCT {k}) FROM {t}")
    dup += scalar(cur, "SELECT COUNT(*) FROM (SELECT IDNote FROM dw.FactPerformanceModule WHERE IDNote IS NOT NULL GROUP BY IDNote HAVING COUNT(*)>1) x")
    check("T10", "Unicite", "Doublons de cles metier (4 dimensions, 2 faits, IDNote)", 0, dup)

    # ---------------------------------------------------------------- mesures
    check("T11", "Mesures", "Notes hors [0;20] dans le DW", 0,
          scalar(cur, "SELECT COUNT(*) FROM dw.FactPerformanceModule WHERE NoteCC NOT BETWEEN 0 AND 20 OR NoteTP NOT BETWEEN 0 AND 20 OR NoteExamen NOT BETWEEN 0 AND 20"))
    check("T12", "Mesures", "ABS convertis en 0 (qualite ABS avec note non NULL)", 0,
          scalar(cur, "SELECT COUNT(*) FROM dw.FactPerformanceModule WHERE (QualiteCC='ABS' AND NoteCC IS NOT NULL) OR (QualiteTP='ABS' AND NoteTP IS NOT NULL) OR (QualiteExamen='ABS' AND NoteExamen IS NOT NULL)"))
    check("T13", "Mesures", "Absences incoherentes (negatives ou > seances)", 0,
          scalar(cur, "SELECT COUNT(*) FROM dw.FactPerformanceModule WHERE NbAbsences < 0 OR NbAbsences > NbSeances OR NbSeances <= 0"))
    q = {r["k"]: r["n"] for r in rows(cur, "SELECT CONCAT('CC:',QualiteCC) k, COUNT(*) n FROM dw.FactPerformanceModule GROUP BY QualiteCC UNION ALL "
                                           "SELECT CONCAT('TP:',QualiteTP), COUNT(*) FROM dw.FactPerformanceModule GROUP BY QualiteTP UNION ALL "
                                           "SELECT CONCAT('EX:',QualiteExamen), COUNT(*) FROM dw.FactPerformanceModule GROUP BY QualiteExamen UNION ALL "
                                           "SELECT CONCAT('AS:',QualiteAssiduite), COUNT(*) FROM dw.FactPerformanceModule GROUP BY QualiteAssiduite")}
    exp_q = {"CC:OK": 4788, "CC:MANQUANT": 9, "CC:HORS_BAREME": 3, "TP:OK": 4792, "TP:ABS": 6, "TP:HORS_BAREME": 2,
             "EX:OK": 3833, "EX:ABS": 3, "EX:HORS_BAREME": 2, "EX:MANQUANT": 2, "EX:NON_APPLICABLE": 960,
             "AS:OK": 4791, "AS:ABSENCES_MANQUANTES": 3, "AS:ABSENCES_SUP_SEANCES": 4, "AS:ABSENCES_NEGATIVES": 2}
    check("T14", "Mesures", "Repartition des codes qualite = contrat (section 10)", exp_q, q, ok=(q == exp_q))

    # ---------------------------------------------------------------- calculs (recalcul Python independant)
    perf = rows(cur, "SELECT f.IDInscription, f.Coefficient, f.NoteCC, f.NoteTP, f.NoteExamen, f.NoteFinaleModule, p.IsCloturee "
                     "FROM dw.FactPerformanceModule f JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey")
    res = {r["IDInscription"]: r for r in rows(cur, "SELECT * FROM dw.FactResultatSemestre")}
    bad_nf = 0
    agg: dict[str, list] = {}
    for r in perf:
        exp_nf = None
        if r["IsCloturee"] and None not in (r["NoteCC"], r["NoteTP"], r["NoteExamen"]):
            exp_nf = Decimal("0.30") * r["NoteCC"] + Decimal("0.20") * r["NoteTP"] + Decimal("0.50") * r["NoteExamen"]
        bad_nf += int(exp_nf != r["NoteFinaleModule"])
        agg.setdefault(r["IDInscription"], []).append((exp_nf, r["Coefficient"]))
    check("T15", "Calculs", "NoteFinaleModule = 0.30 CC + 0.20 TP + 0.50 Examen (exact)", 0, bad_nf)
    bad_sum = bad_dec = bad_moy = bad_elig = 0
    for iid, items in agg.items():
        r = res[iid]
        complete = all(nf is not None for nf, _ in items)
        elig = bool(r["IsHistorique"]) and complete and len(items) > 0
        bad_elig += int(elig != bool(r["CibleEligible"]))
        if elig:
            num = sum(nf * c for nf, c in items)
            den = sum(c for _, c in items)
            bad_sum += int(num != r["SommeNotesPonderees"] or den != r["SommeCoefficients"])
            bad_moy += int(abs(num / Decimal(den) - r["MoyenneSemestre"]) > Decimal("0.000000005"))
            bad_dec += int(("Admis" if num >= 12 * den else "Non admis") != r["DecisionHistorique"])
    check("T16", "Calculs", "Eligibilite de la cible recalculee", 0, bad_elig)
    check("T17", "Calculs", "SUM(NoteFinale x Coef) et SUM(Coef) recalcules (exact)", 0, bad_sum)
    check("T18", "Calculs", "MoyenneSemestre = somme ponderee / somme des coefficients", 0, bad_moy)
    check("T19", "Calculs", "Seuil 12 : Admis ssi somme ponderee >= 12 x somme coef (sans arrondi)", 0, bad_dec)
    border = scalar(cur, "SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE CibleEligible=1 AND ROUND(MoyenneSemestre,2)=12 AND DecisionHistorique=N'Non admis'")
    check("T19b", "Calculs", "Aucune decision fondee sur une moyenne arrondie (cas 11.995..11.9999)", 0,
          scalar(cur, "SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE CibleEligible=1 AND "
                      "((MoyenneSemestre < 12 AND DecisionHistorique=N'Admis') OR (MoyenneSemestre >= 12 AND DecisionHistorique=N'Non admis'))"),
          detail=f"moyennes arrondies a 12.00 mais < 12 : {border}")
    s5 = rows(cur, "SELECT COUNT(*) n, SUM(CASE WHEN r.DecisionHistorique IS NOT NULL OR r.MoyenneSemestre IS NOT NULL OR r.CibleEligible=1 OR r.IsHistorique=1 THEN 1 ELSE 0 END) bad "
                   "FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey WHERE p.IsCloturee=0")[0]
    s5perf = scalar(cur, "SELECT COUNT(*) FROM dw.FactPerformanceModule f JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey "
                         "WHERE p.IsCloturee=0 AND (f.NoteExamen IS NOT NULL OR f.NoteFinaleModule IS NOT NULL)")
    check("T20", "S5", "Aucun resultat final, moyenne ou note d'examen pour S5", 0, s5["bad"] + s5perf)
    check("T21", "S5", "Inscriptions S5 disponibles dans FactResultatSemestre", 240, s5["n"])
    check("T22", "S5", "Inscriptions S5 avec variables explicatives (MoyenneCC non NULL)", 240,
          scalar(cur, "SELECT COUNT(*) FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey WHERE p.IsCloturee=0 AND r.MoyenneCC IS NOT NULL"))
    check("T23", "Calculs", "Resultats historiques eligibles / admis / non admis / non calculables", "935/358/577/25",
          "/".join(str(scalar(cur, q2)) for q2 in [
              "SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE CibleEligible=1",
              "SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE DecisionHistorique=N'Admis'",
              "SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE DecisionHistorique=N'Non admis'",
              "SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE IsHistorique=1 AND CibleEligible=0"]))

    # ---------------------------------------------------------------- vues ML
    vcols = {r["v"]: set(r["cols"].split(",")) for r in rows(cur, "SELECT v.name v, STRING_AGG(c.name, ',') cols FROM sys.views v JOIN sys.columns c ON c.object_id=v.object_id GROUP BY v.name")}
    leak = {"NoteExamen", "NoteFinaleModule", "MoyenneSemestre", "DecisionHistorique", "Cible_Decision", "Cible_MoyenneSemestre"}
    leaks = sorted((v, c) for v in ("vw_ML_Historique_Features", "vw_ML_S5_Features", "vw_ML_Modules_PreExamen") for c in vcols.get(v, set()) & leak)
    check("T24", "Vues ML", "Aucune colonne cible dans les vues de variables explicatives", 0, len(leaks), detail=str(leaks))
    vc = "/".join(str(scalar(cur, f"SELECT COUNT(*) FROM dw.{v}")) for v in
                  ("vw_ML_Historique_Features", "vw_ML_Historique_Cibles", "vw_ML_S5_Features", "vw_ML_Modules_PreExamen"))
    check("T25", "Vues ML", "Volumes vues ML (features hist./cibles hist./S5/modules pre-examen)", "960/960/240/4800", vc)
    check("T26", "Vues ML", "Cibles eligibles exposees = 935 ; S5 absent des cibles", "935/0",
          f"{scalar(cur, 'SELECT COUNT(*) FROM dw.vw_ML_Historique_Cibles WHERE Cible_Eligible=1')}/"
          f"{scalar(cur, 'SELECT COUNT(*) FROM dw.vw_ML_Historique_Cibles c JOIN dw.vw_ML_S5_Features s ON s.IDInscription=c.IDInscription')}")

    # ---------------------------------------------------------------- correspondance audit
    reg = list(csv.DictReader(open(ROOT / "01_Analyse" / "registre_anomalies.csv", encoding="utf-8-sig"), delimiter=";"))
    def k_reg(a):
        src = "DW" if a["Source"] == "(derive)" else a["Source"]
        col = "*" if a["Column"] == "(ligne)" else a["Column"]
        return (src, a["RuleCode"], a["BusinessKey"], col, int(a["ExcelRow"]) if a["ExcelRow"] else None, a["Action"])
    log = rows(cur, "SELECT SourceName, RuleCode, BusinessKey, ColumnName, SourceRowNumber, Action, RawValue FROM etl.RejectLog WHERE BatchID=?", dwb)
    k_log = {(r["SourceName"], r["RuleCode"], r["BusinessKey"], r["ColumnName"], r["SourceRowNumber"], r["Action"]) for r in log}
    k_ref = {k_reg(a) for a in reg}
    check("T27", "Audit", "etl.RejectLog du lot DW = registre d'anomalies de l'audit (source, regle, cle, colonne, ligne, action)",
          len(k_ref), len(k_ref & k_log), ok=(k_ref == k_log),
          detail=f"absents du journal: {sorted(map(str, k_ref - k_log))[:5]} ; en trop: {sorted(map(str, k_log - k_ref))[:5]}")
    raw_ref = {(k_reg(a)[0], k_reg(a)[4], k_reg(a)[3]): a["RawValue"] for a in reg if a["ExcelRow"]}
    raw_bad = [r for r in log if r["SourceRowNumber"] and raw_ref.get((r["SourceName"], r["SourceRowNumber"], r["ColumnName"])) is not None
               and not (raw_ref[(r["SourceName"], r["SourceRowNumber"], r["ColumnName"])] == (r["RawValue"] or "")
                        or (r["RawValue"] and raw_ref[(r["SourceName"], r["SourceRowNumber"], r["ColumnName"])].rstrip("0").rstrip(".") == r["RawValue"]))]
    check("T28", "Audit", "Valeurs brutes tracees = valeurs brutes de l'audit", 0, len(raw_bad),
          detail=str([(r["SourceName"], r["SourceRowNumber"], r["RawValue"]) for r in raw_bad[:5]]))
    sim = A.simulate({n: v["rows"] for n, v in A.load_all().items()})
    ref_res = {r["IDInscription"]: r for r in sim["results"]}
    diff = 0
    for iid, r in res.items():
        s = ref_res.get(iid)
        if s is None or s["DecisionHistorique"] != r["DecisionHistorique"] or bool(s["CibleEligible"]) != bool(r["CibleEligible"]) \
                or s["SommeNotesPonderees"] != r["SommeNotesPonderees"] or s["NbModulesAttendus"] != r["NbModulesAttendus"] \
                or (s["MoyenneCC"] is None) != (r["MoyenneCC"] is None) \
                or (s["MoyenneCC"] is not None and abs(s["MoyenneCC"] - r["MoyenneCC"]) > Decimal("0.0000005")) \
                or (s["TauxAbsence"] is not None and abs(s["TauxAbsence"] - r["TauxAbsence"]) > Decimal("0.0000005")):
            diff += 1
    check("T29", "Audit", "Resultats par inscription = simulation de l'audit (decision, somme, eligibilite, MoyenneCC, TauxAbsence)",
          0, diff + abs(len(ref_res) - len(res)), detail=f"{len(res)} inscriptions DW, {len(ref_res)} simulees")
    nqc = rows(cur, "SELECT COUNT(*) n, SUM(CASE WHEN Status='PASS' THEN 1 ELSE 0 END) p FROM etl.QualityControl WHERE BatchID=?", dwb)[0]
    check("T30", "Audit", f"Controles Pentaho etl.QualityControl du lot {dwb} tous PASS", nqc["n"], nqc["p"])

    # ---------------------------------------------------------------- lots, pilote, rejeu
    check("T31", "Lots", "Faits et dimensions charges par le lot DW SUCCESS", 0,
          sum(scalar(cur, f"SELECT COUNT(*) FROM {t} WHERE LoadBatchID<>?", dwb) for t in DW_TABLES if t != "dw.FactPrediction"))
    pil = rows(cur, "SELECT COUNT(*) n, MIN(Status) s FROM etl.BatchExecution WHERE BatchID=1")[0]
    check("T32", "Lots", "Pilote P3.1 (BatchID=1) preserve : SUCCESS, 4 lignes, jamais lu par le DW", "SUCCESS/4/1",
          f"{pil['s']}/{scalar(cur, 'SELECT COUNT(*) FROM stg.Filieres WHERE BatchID=1')}/{int(stg != 1)}")
    orphan_rej = scalar(cur, """SELECT COUNT(*) FROM etl.RejectLog r WHERE r.BatchID=? AND r.SourceRowNumber IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM (SELECT 'Filieres' s, SourceRowNumber n, SourceFile f FROM stg.Filieres WHERE BatchID=? UNION ALL
                       SELECT 'Etudiants', SourceRowNumber, SourceFile FROM stg.Etudiants WHERE BatchID=? UNION ALL
                       SELECT 'Modules', SourceRowNumber, SourceFile FROM stg.Modules WHERE BatchID=? UNION ALL
                       SELECT 'Periodes', SourceRowNumber, SourceFile FROM stg.Periodes WHERE BatchID=? UNION ALL
                       SELECT 'Inscriptions', SourceRowNumber, SourceFile FROM stg.Inscriptions WHERE BatchID=? UNION ALL
                       SELECT 'Notes_CC_TP', SourceRowNumber, SourceFile FROM stg.Notes_CC_TP WHERE BatchID=? UNION ALL
                       SELECT 'Assiduite', SourceRowNumber, SourceFile FROM stg.Assiduite WHERE BatchID=? UNION ALL
                       SELECT 'Examens_Finaux', SourceRowNumber, SourceFile FROM stg.Examens_Finaux WHERE BatchID=?) x
        WHERE x.s=r.SourceName AND x.n=r.SourceRowNumber AND x.f=r.SourceFile)""", dwb, *([stg] * 8))
    check("T33", "Lots", f"Chaque rejet trace une ligne du lot staging {stg} (aucune ligne d'un autre lot)", 0, orphan_rej)
    check("T34", "Lots", "Un seul lot staging et un seul lot DW SUCCESS pour ces sources", "1/1",
          f"{scalar(cur, 'SELECT COUNT(*) FROM etl.BatchExecution WHERE JobName=? AND Status=?', 'P3.2_STAGING_COMPLET', 'SUCCESS')}/"
          f"{scalar(cur, 'SELECT COUNT(*) FROM etl.BatchExecution WHERE JobName=? AND Status=?', 'P3.3_DW_COMPLET', 'SUCCESS')}")
    running = scalar(cur, "SELECT COUNT(*) FROM etl.BatchExecution WHERE Status='RUNNING'")
    check("T35", "Lots", "Aucun lot reste RUNNING", 0, running)

    snap_file = OUT / "snapshot_dw.json"
    snap = snapshot(cur)
    kitchen_status = None
    m = re.findall(r"DW_RESULT=(\w+)\|(\d+)", ktext)
    if m:
        kitchen_status = m[-1][0] if m[-1][0] != "RUNNING" else m[-1][0]
        statuses = [x[0] for x in m]
        kitchen_status = "SKIPPED" if "SKIPPED" in statuses else statuses[-1]
    if kitchen_status == "SUCCESS":
        snap_file.write_text(json.dumps(dict(batch=dwb, taken=dt.datetime.now().isoformat(timespec="seconds"), snap=snap), indent=2),
                             encoding="utf-8")
        pending("T36", "Rejeu", "Rejeu complet sans duplication", "Empreinte enregistree; relancer Run-ETL.ps1 pour le test de rejeu")
    elif kitchen_status == "SKIPPED" and snap_file.exists():
        before = json.loads(snap_file.read_text(encoding="utf-8"))
        before_snap = {k: v for k, v in before["snap"].items() if k != "dw.FactPrediction"}
        same_snap = before_snap == snap and before["batch"] == dwb
        stg_skip = bool(re.search(r"STG_RESOLVED=SUCCESS\|%d" % stg, ktext))
        check("T36", "Rejeu", "Rejeu complet : staging SKIPPED, DW SKIPPED, aucun nouveau lot, tables DW identiques (lignes et checksums)",
              True, same_snap and stg_skip, detail=f"empreinte du lot {before['batch']} prise le {before['taken']}")
    else:
        pending("T36", "Rejeu", "Rejeu complet sans duplication", "Journal Kitchen non fourni ou sans rejeu")
    reprise = [b for b in batches if b["JobName"] == "P3.3_DW_COMPLET" and b["Status"] == "FAILED" and "incident simule" in (b["Message"] or "")]
    check("T37", "Rejeu", "Reprise apres incident : lot FAILED avec donnees deja chargees, puis nouveau lot SUCCESS sans doublon",
          True, bool(reprise) and max(b["BatchID"] for b in reprise) < dwb and dup == 0,
          detail=f"lots en incident simule : {[b['BatchID'] for b in reprise]}")

    # ---------------------------------------------------------------- artefacts Pentaho
    ktrs = sorted((ETL / "transformations").glob("*.ktr"))
    kjbs = sorted((ETL / "jobs").glob("*.kjb"))
    bad_xml, sql_writes = [], []
    for f in ktrs + kjbs:
        try:
            tree = ET.parse(f)
        except ET.ParseError as ex:
            bad_xml.append(f"{f.name}: {ex}")
            continue
        for st in tree.getroot().iter("step"):
            typ = st.findtext("type")
            if typ in ("ExecSQL", "ExecSQLRow", "SQLFileOutput"):
                sql_writes.append(f"{f.name}:{st.findtext('name')}")
    check("T38", "Pentaho", "Transformations et jobs XML valides", 0, len(bad_xml), detail="; ".join(bad_xml))
    check("T39", "Pentaho", "Aucune etape 'Execute SQL script' (chargements par etapes natives)", 0, len(sql_writes),
          detail="; ".join(sql_writes))

    # ---------------------------------------------------------------- sorties
    with open(OUT / "CONTROLES_DW.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(results[0]), delimiter=";")
        w.writeheader()
        w.writerows(results)
    counts_stg = {s: scalar(cur, f"SELECT COUNT(*) FROM stg.{s} WHERE BatchID=?", stg) for s in EXPECTED_STG}
    rej = rows(cur, "SELECT SourceName, RuleCode, Action, COUNT(*) n FROM etl.RejectLog WHERE BatchID=? GROUP BY SourceName, RuleCode, Action ORDER BY SourceName, RuleCode", dwb)
    qc = rows(cur, "SELECT ControlCode, ExpectedValue, ActualValue, Status FROM etl.QualityControl WHERE BatchID=? ORDER BY ControlCode", dwb)
    summ = {k: sum(1 for r in results if r["Statut"] == k) for k in ("PASS", "FAIL", "NON_EXECUTE")}
    out = dict(
        generated_at=dt.datetime.now().isoformat(timespec="seconds"), kitchen_log=str(klog) if klog else None,
        kitchen_dw_status=kitchen_status, staging_batch=stg, dw_batch=dwb, dw_batch_message=dw["Message"],
        batches=[{k: (str(v) if isinstance(v, dt.datetime) else v) for k, v in b.items()} for b in batches],
        staging_counts=counts_stg, staging_total=sum(counts_stg.values()),
        dw_counts={t: scalar(cur, f"SELECT COUNT(*) FROM {t}") for t in DW_TABLES},
        results_semestre=rows(cur, "SELECT p.CodePeriode, COUNT(*) Inscriptions, SUM(CAST(r.IsHistorique AS int)) Historiques, "
                                   "SUM(CAST(r.CibleEligible AS int)) Eligibles, SUM(CASE WHEN r.DecisionHistorique=N'Admis' THEN 1 ELSE 0 END) Admis, "
                                   "SUM(CASE WHEN r.DecisionHistorique=N'Non admis' THEN 1 ELSE 0 END) NonAdmis FROM dw.FactResultatSemestre r "
                                   "JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey GROUP BY p.CodePeriode ORDER BY p.CodePeriode"),
        reject_log=rej, reject_total=sum(r["n"] for r in rej), quality_controls=[{k: (float(v) if isinstance(v, Decimal) else v) for k, v in r.items()} for r in qc],
        pentaho_files=dict(transformations=[f.name for f in ktrs], jobs=[f.name for f in kjbs]),
        tests=results, tests_summary=summ)
    (OUT / "ETL_RESULTS.json").write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    write_md(out)
    print(f"Controles: {summ['PASS']} PASS, {summ['FAIL']} FAIL, {summ['NON_EXECUTE']} non executes (lot DW {dwb}, staging {stg}).")
    for r in results:
        if r["Statut"] != "PASS":
            print(f"  {r['Statut']} {r['Code']} {r['Controle']} attendu={r['Attendu'][:80]} reel={r['Reel'][:80]} {r['Detail'][:200]}")
    return 0 if summ["FAIL"] == 0 else 1


def write_md(o):
    L = [f"# ETL_VALIDATION - CampusPulse DW", "",
         f"Généré automatiquement par `03_Pentaho_ETL/validation/run_validation.py` le {o['generated_at']}, à partir de SQL Server "
         f"et du journal Kitchen `{Path(o['kitchen_log']).name if o['kitchen_log'] else '-'}` (statut DW du journal : {o['kitchen_dw_status']}).",
         "", f"Lot staging utilisé : **{o['staging_batch']}** (P3.2_STAGING_COMPLET). Lot DW validé : **{o['dw_batch']}** (P3.3_DW_COMPLET).",
         f"Résultat : **{o['tests_summary']['PASS']} contrôles PASS, {o['tests_summary']['FAIL']} FAIL, "
         f"{o['tests_summary']['NON_EXECUTE']} non exécutés**.", "", "## Lots", "", "| BatchID | Job | Statut | Message |", "|---|---|---|---|"]
    L += [f"| {b['BatchID']} | {b['JobName']} | {b['Status']} | {(b['Message'] or '')[:150]} |" for b in o["batches"]]
    L += ["", "## Effectifs", "", "| Table | Lignes |", "|---|---|"]
    L += [f"| stg.{k} (lot {o['staging_batch']}) | {v} |" for k, v in o["staging_counts"].items()]
    L += [f"| **staging total** | **{o['staging_total']}** |"] + [f"| {k} | {v} |" for k, v in o["dw_counts"].items()]
    L += ["", "## Résultats par période", "", "| Période | Inscriptions | Historiques | Éligibles | Admis | Non admis |", "|---|---|---|---|---|---|"]
    L += [f"| {r['CodePeriode']} | {r['Inscriptions']} | {r['Historiques']} | {r['Eligibles']} | {r['Admis']} | {r['NonAdmis']} |"
          for r in o["results_semestre"]]
    L += ["", f"## Rejets et indicateurs (etl.RejectLog, lot {o['dw_batch']} : {o['reject_total']} lignes)", "",
          "| Source | Règle | Action | Lignes |", "|---|---|---|---|"]
    L += [f"| {r['SourceName']} | {r['RuleCode']} | {r['Action']} | {r['n']} |" for r in o["reject_log"]]
    L += ["", "## Contrôles automatiques", "", "| Code | Famille | Contrôle | Attendu | Réel | Statut |", "|---|---|---|---|---|---|"]
    for r in o["tests"]:
        a, b = r["Attendu"], r["Reel"]
        if len(a) > 60:
            a, b = "voir CONTROLES_DW.csv", "idem" if r["Statut"] == "PASS" else b[:60]
        L.append(f"| {r['Code']} | {r['Famille']} | {r['Controle']} | {a} | {b} | {r['Statut']} |")
    L += ["", f"## Contrôles Pentaho (etl.QualityControl, lot {o['dw_batch']})", "",
          "| Code | Attendu | Réel | Statut |", "|---|---|---|---|"]
    L += [f"| {r['ControlCode']} | {r['ExpectedValue']:g} | {r['ActualValue']:g} | {r['Status']} |" for r in o["quality_controls"]]
    L += ["", "## Écarts et justification", "",
          "- Inscriptions : 1206 lignes staging = 1200 retenues + 4 doublons exacts + 2 étudiants inconnus (codes absents du référentiel, inscriptions S5). "
          "Les 240 inscriptions S5 restent disponibles car les deux rejetées sont des lignes en surplus.",
          "- Notes : 4805 = 4800 + 4 doublons exacts + 1 note rattachée à une inscription rejetée (REF_INSCRIPTION_REJETEE, rejet en cascade).",
          "- Assiduité : 4803 = 4800 + 3 doublons exacts. Examens : 3842 = 3840 + 2 doublons exacts ; aucun examen S5.",
          "- 25 inscriptions historiques sans moyenne : au moins une note finale de module manquante (note vide, ABS ou hors barème). "
          "Aucune imputation : CibleEligible = 0, décision NULL (CIBLE_NON_CALCULABLE).",
          "- Aucun effectif n'a été forcé : toutes les valeurs ci-dessus sont lues dans SQL Server après exécution Pentaho."]
    (OUT / "ETL_VALIDATION.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
