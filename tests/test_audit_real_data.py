"""Tests sur les vrais fichiers Excel (lecture seule).
Les valeurs de reference viennent de l'enonce (comptages bruts independants) et ne sont PAS dans l'audit."""
import hashlib
import json
import subprocess
import sys
import zipfile
import re
from pathlib import Path

import pytest

REFERENCE_RAW = {"Filieres": 4, "Etudiants": 240, "Modules": 80, "Periodes": 5, "Inscriptions": 1206,
                 "Notes_CC_TP": 4805, "Assiduite": 4803, "Examens_Finaux": 3842}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def test_eight_source_files_present(audit, root):
    for n, s in audit.SOURCES.items():
        assert (root / "00_sources" / s["file"]).is_file(), n


def test_raw_counts_match_reference_and_independent_xml_count(real_sim, root):
    audit, S_all, S, sim = real_sim
    for n, expected in REFERENCE_RAW.items():
        assert len(S[n]) == expected, n
        with zipfile.ZipFile(root / "00_sources" / audit.SOURCES[n]["file"]) as z:
            xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8", "ignore")
        assert len(re.findall(r"<(?:\w+:)?row[ >]", xml)) - 1 == expected, n


def test_thirteen_exact_duplicates(real_sim):
    sim = real_sim[3]
    assert sum(1 for a in sim["registry"].items if a["RuleCode"] == "DUP_EXACT") == 13


def test_two_s5_inscriptions_with_unknown_students_and_one_note_cascade(real_sim):
    sim = real_sim[3]
    unk = [a for a in sim["registry"].items if a["RuleCode"] == "REF_ETUDIANT_INCONNU"]
    assert len(unk) == 2 and all(a["BusinessKey"].startswith("INS_P2627S5_") for a in unk)
    casc = [a for a in sim["registry"].items if a["RuleCode"] == "REF_INSCRIPTION_REJETEE"]
    assert len(casc) == 1 and casc[0]["Source"] == "Notes_CC_TP"


def test_counts_consistency_on_real_data(real_sim):
    audit, _, _, sim = real_sim
    for n in audit.ORDER:
        assert sim["raw_count"][n] - sum(sim["rejected"][n].values()) == sim["kept"][n], n
    dw = audit.dw_counts(sim)
    assert dw["dw.FactResultatSemestre"] == sim["kept"]["Inscriptions"]
    assert dw["dw.FactPerformanceModule"] == sum(r["NbModulesAttendus"] for r in sim["results"])
    assert dw["dw.FactPrediction"] == 0


def test_no_historical_target_on_s5_real_data(real_sim):
    sim = real_sim[3]
    s5 = [r for r in sim["results"] if r["CodeSemestre"] == "S5"]
    assert s5 and all(r["DecisionHistorique"] is None and r["MoyenneSemestre"] is None and not r["CibleEligible"] for r in s5)
    assert not any(p["NoteExamen"] is not None for p in sim["perf"] if p["CodeSemestre"] == "S5")


def test_target_only_when_all_modules_valid_real_data(real_sim):
    sim = real_sim[3]
    for r in sim["results"]:
        if r["CibleEligible"]:
            assert r["NbModulesNoteFinale"] == r["NbModulesAttendus"] > 0 and r["DecisionHistorique"] in ("Admis", "Non admis")
            assert (r["DecisionHistorique"] == "Admis") == (r["SommeNotesPonderees"] >= 12 * r["SommeCoefficients"])
        else:
            assert r["DecisionHistorique"] is None and r["MoyenneSemestre"] is None


def test_abs_never_counted_as_zero_real_data(real_sim):
    sim = real_sim[3]
    abs_rows = [p for p in sim["perf"] if "ABS" in (p["QualiteCC"], p["QualiteTP"], p["QualiteExamen"])]
    assert abs_rows and all(p["NoteFinaleModule"] is None for p in abs_rows)


def test_sources_untouched_by_audit(audit, root, tmp_path):
    before = {n: sha(root / "00_sources" / s["file"]) for n, s in audit.SOURCES.items()}
    mtimes = {n: (root / "00_sources" / s["file"]).stat().st_mtime_ns for n, s in audit.SOURCES.items()}
    audit.main(out_dir=tmp_path)           # execute l'audit complet, sorties dans un dossier temporaire
    after = {n: sha(root / "00_sources" / s["file"]) for n, s in audit.SOURCES.items()}
    assert before == after
    assert mtimes == {n: (root / "00_sources" / s["file"]).stat().st_mtime_ns for n, s in audit.SOURCES.items()}
    summary = json.loads((tmp_path / "audit_summary.json").read_text(encoding="utf-8"))
    assert {s["Source"]: s["SHA256"] for s in summary["sources"]} == before
    for f in ("dictionnaire_donnees.xlsx", "audit_qualite.xlsx", "registre_anomalies.csv", "regles_qualite.md", "rapport_audit.md"):
        assert (tmp_path / f).stat().st_size > 0


def test_registry_is_traceable(real_sim):
    items = real_sim[3]["registry"].items
    need = ("Source", "SourceFile", "ExcelRow", "BusinessKey", "Column", "RawValue", "RuleCode", "Action")
    assert items and all(k in items[0] for k in need)
    direct = [a for a in items if a["Source"] != "(derive)" and a["RuleCode"] not in ("LIGNE_ATTENDUE_ABSENTE",)]
    assert all(isinstance(a["ExcelRow"], int) and a["ExcelRow"] >= 2 for a in direct)
    assert all(a["BusinessKey"] for a in items)
