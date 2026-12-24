"""Verification des deux PDF Pentaho produits sur le DW reel (lecture seule).

1. Execute les requetes des rapports (sql/R01.sql, sql/R02.sql, filtres '*') sur CampusPulseDW.
2. Recalcule independamment les totaux depuis les faits (requetes ecrites ici, sans reutiliser le SQL des rapports).
3. Extrait le texte des deux PDF du dernier export (iText 2.1.7 de Report Designer, outil 07_Integration/tools/PdfText.java)
   et verifie la presence des valeurs reelles (totaux et lignes de synthese).
Sortie : validation/real/REPORTS_VALIDATION.json et .md.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pyodbc

def _cp_path(var: str, *default_parts: str) -> Path:
    """Chemin configurable par variable d'environnement, avec la valeur locale du poste de developpement par defaut."""
    import os
    value = os.environ.get(var)
    return Path(value) if value else Path.home().joinpath("Downloads", *default_parts)


PENTAHO_ROOT = _cp_path("CAMPUSPULSE_PENTAHO_ROOT", "Pentaho")
JAVA_HOME = Path(__import__("os").environ.get("CAMPUSPULSE_JAVA_HOME") or PENTAHO_ROOT / "jdk-11.0.33.1+1")
JDBC_ROOT = _cp_path("CAMPUSPULSE_JDBC_ROOT", "sqljdbc_13.6.0.0_enu", "sqljdbc_13.6", "enu")

HERE = Path(__file__).resolve().parent
REP = HERE.parent
ROOT = REP.parent
OUT = HERE / "real"
JDK = JAVA_HOME / "bin"
LIB = PENTAHO_ROOT / "report-designer" / "lib"
CONN = ("DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost,1433;DATABASE=CampusPulseDW;"
        "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes")
checks = []


def check(code, name, expected, actual, ok=None):
    st = "PASS" if (expected == actual if ok is None else ok) else "FAIL"
    checks.append(dict(Code=code, Controle=name, Attendu=str(expected), Reel=str(actual), Statut=st))


def rows(cur, sql):
    cur.execute(sql)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def report_rows(cur, name):
    sql = (REP / "sql" / f"{name}.sql").read_text(encoding="utf-8")
    for p in ("ANNEE", "SEMESTRE", "FILIERE"):
        sql = sql.replace("${" + p + "}", "N'*'")
    return rows(cur, sql)


def pdf_text(pdf: Path) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        src = ROOT / "07_Integration" / "tools" / "PdfText.java"
        cp = f"{LIB / 'itext-2.1.7.jar'};{tmp}"
        subprocess.run([str(JDK / "javac.exe"), "-encoding", "UTF-8", "-cp", cp, "-d", tmp, str(src)], check=True, capture_output=True)
        r = subprocess.run([str(JDK / "java.exe"), "-cp", cp, "PdfText", str(pdf)], check=True, capture_output=True)
        return r.stdout.decode("utf-8", errors="replace")


def fmt(v, nd):
    """Representations possibles d'un nombre dans le PDF (point ou virgule decimale)."""
    q = Decimal(str(v)).quantize(Decimal(1).scaleb(-nd), ROUND_HALF_UP)
    s = f"{q:f}"
    grouped = f"{q:,.{nd}f}".replace(",", " ")
    return {s, s.replace(".", ","), grouped, grouped.replace(".", ",")}


def present(text, v, nd):
    flat = text.replace("\u00a0", " ").replace("\u202f", " ")
    return any(re.search(r"(?<![\d.,])" + re.escape(x) + r"(?![\d])", flat) for x in fmt(v, nd))


def main():
    exports = sorted((p for p in (REP / "exports").iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
    exp = exports[-1]
    pdfs = {p.name.split("_")[0]: p for p in exp.glob("*.pdf")}
    cn = pyodbc.connect(CONN, autocommit=True)
    cur = cn.cursor()
    check("RP00", "Deux PDF exportes dans le meme dossier", ["R01", "R02"], sorted(pdfs))

    # ------------------------------------------------------------------ R01
    r01 = report_rows(cur, "R01")
    tot = [r for r in r01 if r["Niveau"] == 3][0]
    ind = rows(cur, """SELECT COUNT(*) Inscrits, SUM(CASE WHEN r.CibleEligible=1 AND p.IsCloturee=1 THEN 1 ELSE 0 END) Calculables,
        SUM(CASE WHEN r.DecisionHistorique=N'Admis' THEN 1 ELSE 0 END) Admis, SUM(CASE WHEN r.DecisionHistorique=N'Non admis' THEN 1 ELSE 0 END) NonAdmis,
        AVG(CAST(r.MoyenneSemestre AS decimal(18,8))) Moyenne, MIN(r.MoyenneSemestre) MoyMin, MAX(r.MoyenneSemestre) MoyMax
        FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey""")[0]
    for k, kk in [("Inscrits", "Inscrits"), ("Calculables", "Calculables"), ("Admis", "Admis"), ("NonAdmis", "NonAdmis")]:
        check(f"RP01_{k}", f"R01 synthese generale {k} = recalcul SQL independant", ind[kk], tot[k])
    check("RP01_Moyenne", "R01 moyenne generale = recalcul independant", round(float(ind["Moyenne"]), 6), round(float(tot["MoyenneGenerale"]), 6))
    fil = rows(cur, """SELECT f.CodeFiliere, p.AnneeUniversitaire, p.CodeSemestre, COUNT(*) Inscrits,
        SUM(CASE WHEN r.DecisionHistorique=N'Admis' THEN 1 ELSE 0 END) Admis, SUM(CAST(r.CibleEligible AS int)) Calculables
        FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey JOIN dw.DimFiliere f ON f.FiliereKey=r.FiliereKey
        GROUP BY f.CodeFiliere, p.AnneeUniversitaire, p.CodeSemestre""")
    rep0 = {(r["CodeFiliere"], r["AnneeUniversitaire"], r["CodeSemestre"]): r for r in r01 if r["Niveau"] == 0}
    bad = [f for f in fil if (f["CodeFiliere"], f["AnneeUniversitaire"], f["CodeSemestre"]) not in rep0 or
           rep0[(f["CodeFiliere"], f["AnneeUniversitaire"], f["CodeSemestre"])]["Admis"] != f["Admis"] or
           rep0[(f["CodeFiliere"], f["AnneeUniversitaire"], f["CodeSemestre"])]["Inscrits"] != f["Inscrits"] or
           rep0[(f["CodeFiliere"], f["AnneeUniversitaire"], f["CodeSemestre"])]["Calculables"] != f["Calculables"]]
    check("RP02", "R01 lignes filiere x semestre = recalcul independant (inscrits, calculables, admis)", 0, len(bad))
    t1 = pdf_text(pdfs["R01"])
    pages1 = int(re.search(r"PAGES=(\d+)", t1).group(1))
    check("RP03", "R01 PDF : synthese generale reelle presente (1200, 935, 358, 577)", True,
          all(present(t1, v, 0) for v in (tot["Inscrits"], tot["Calculables"], tot["Admis"], tot["NonAdmis"])))
    rate = Decimal(tot["Admis"]) / Decimal(tot["Calculables"]) * 100
    check("RP04", "R01 PDF : taux de reussite global et moyenne generale affiches", True,
          (present(t1, rate, 1) or present(t1, rate, 2) or present(t1, rate / 100, 3)) and
          (present(t1, tot["MoyenneGenerale"], 2) or present(t1, tot["MoyenneGenerale"], 1)))
    check("RP05", "R01 PDF : donnees reelles (4 filieres, 3 annees universitaires du DW, nom sans TEST)", True,
          all(c in t1 for c in ("INFO", "INDUS", "ENER", "LOG", "2024-2025", "2025-2026", "2026-2027")) and "TEST" not in pdfs["R01"].name)

    # ------------------------------------------------------------------ R02
    r02 = report_rows(cur, "R02")
    tot2 = [r for r in r02 if r["Niveau"] == 3]
    ind2 = rows(cur, """SELECT p.AnneeUniversitaire, p.CodeSemestre, COUNT(DISTINCT f.IDInscription) Effectif,
        SUM(CAST(f.NbSeances AS int)) Seances, SUM(CAST(f.NbAbsences AS int)) Absences,
        SUM(CASE WHEN f.NbAbsences IS NOT NULL THEN CAST(f.NbSeances AS int) END) SeancesAppariees,
        AVG(CAST(f.NoteFinaleModule AS decimal(18,8))) MoyenneFinale
        FROM dw.FactPerformanceModule f JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey GROUP BY p.AnneeUniversitaire, p.CodeSemestre""")
    by = {(r["AnneeUniversitaire"], r["CodeSemestre"]): r for r in ind2}
    bad2 = []
    for r in tot2:
        k = by.get((r["AnneeUniversitaire"], r["CodeSemestre"]))
        if r["AnneeUniversitaire"] is None:
            continue
        if not k or k["Effectif"] != r["Effectif"] or k["Absences"] != r["TotalAbsences"] or k["SeancesAppariees"] != r["SeancesTaux"] \
                or (k["MoyenneFinale"] is None) != (r["MoyenneFinale"] is None):
            bad2.append((r["AnneeUniversitaire"], r["CodeSemestre"]))
    lvl2 = [r for r in r02 if r["Niveau"] == 2]
    for r in lvl2:
        k = by.get((r["AnneeUniversitaire"], r["CodeSemestre"]))
        if not k or k["Effectif"] != r["Effectif"] or k["Absences"] != r["TotalAbsences"] or k["SeancesAppariees"] != r["SeancesTaux"]:
            bad2.append(("niveau2", r["AnneeUniversitaire"], r["CodeSemestre"]))
    check("RP06", "R02 sous-totaux semestre = recalcul independant (effectif, absences, seances appariees, notes finales)", 0, len(bad2))
    s5 = [r for r in lvl2 if r["CodeSemestre"] == "S5"]
    check("RP07", "R02 S5 : aucune moyenne d'examen ni finale", True, bool(s5) and all(r["MoyenneExamen"] is None and r["MoyenneFinale"] is None for r in s5))
    allmods = rows(cur, "SELECT COUNT(DISTINCT CONCAT(f.PeriodeKey,'|',f.ModuleKey)) n FROM dw.FactPerformanceModule f")[0]["n"]
    check("RP08", "R02 lignes module x periode = couples presents dans les faits", allmods, len([r for r in r02 if r["Niveau"] == 0]))
    t2 = pdf_text(pdfs["R02"])
    pages2 = int(re.search(r"PAGES=(\d+)", t2).group(1))
    gen = [r for r in r02 if r["Niveau"] == 2]
    ok_tot = sum(present(t2, r["TotalAbsences"], 0) and present(t2, r["Effectif"], 0) for r in gen)
    check("RP09", "R02 PDF : sous-totaux semestre reels presents (absences et effectifs)", len(gen), ok_tot)
    mods = rows(cur, "SELECT DISTINCT CodeModule FROM dw.DimModule")
    check("RP10", "R02 PDF : les 80 modules reels apparaissent", 80, sum(m["CodeModule"] in t2 for m in mods))
    check("RP11", "Pagination : pages numerotees et > 1", True, pages1 >= 1 and pages2 > 1)

    OUT.mkdir(exist_ok=True)
    summ = {k: sum(c["Statut"] == k for c in checks) for k in ("PASS", "FAIL")}
    res = dict(generated_at=dt.datetime.now().isoformat(timespec="seconds"), export_dir=str(exp.relative_to(ROOT)),
               pdf={k: dict(fichier=p.name, octets=p.stat().st_size) for k, p in pdfs.items()}, pages=dict(R01=pages1, R02=pages2),
               indicateurs=dict(
                   R01_synthese={k: (float(v) if isinstance(v, Decimal) else v) for k, v in tot.items()},
                   R01_taux_reussite=float(rate / 100),
                   R02_sous_totaux_semestre=[{k: (float(v) if isinstance(v, Decimal) else v) for k, v in r.items()
                                              if k in ("AnneeUniversitaire", "CodeSemestre", "Effectif", "MoyenneCC", "MoyenneTP",
                                                       "MoyenneExamen", "MoyenneFinale", "TotalSeances", "TotalAbsences", "SeancesTaux",
                                                       "TauxAbsenteisme")} for r in gen],
                   R02_alertes=dict(note_finale_sous_12=sum(r["AlerteNote"] for r in r02), absenteisme_20=sum(r["AlerteAbsence"] for r in r02))),
               checks=checks, summary=summ)
    (OUT / "REPORTS_VALIDATION.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    (OUT / "R01_texte.txt").write_text(t1, encoding="utf-8")
    (OUT / "R02_texte.txt").write_text(t2, encoding="utf-8")
    md = ["# Validation des rapports sur le DW réel", "", f"Export `{res['export_dir']}` ; R01 {pages1} pages, R02 {pages2} pages.",
          f"Résultat : {summ['PASS']} PASS, {summ['FAIL']} FAIL.", "", "| Code | Contrôle | Attendu | Réel | Statut |", "|---|---|---|---|---|"]
    md += [f"| {c['Code']} | {c['Controle']} | {c['Attendu'][:40]} | {c['Reel'][:40]} | {c['Statut']} |" for c in checks]
    (OUT / "REPORTS_VALIDATION.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Rapports: {summ['PASS']} PASS, {summ['FAIL']} FAIL ({res['export_dir']})")
    for c in checks:
        if c["Statut"] != "PASS":
            print("  FAIL", c)
    return 0 if summ["FAIL"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
