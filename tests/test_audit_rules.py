"""Tests des regles qualite sur des jeux minimaux (fixtures en memoire)."""
import copy
from decimal import Decimal


def rules(sim):
    return [(a["Source"], a["RuleCode"], a["Column"]) for a in sim["registry"].items]


def has(sim, src, rule, key=None):
    return any(a["Source"] == src and a["RuleCode"] == rule and (key is None or a["BusinessKey"] == key)
               for a in sim["registry"].items)


def result(sim, iid):
    return next(r for r in sim["results"] if r["IDInscription"] == iid)


def test_mini_baseline_is_clean(audit, mini):
    sim = audit.simulate(mini)
    assert not [a for a in sim["registry"].items if a["Severity"] == "Majeure"]
    assert len(sim["perf"]) == 3 and len(sim["results"]) == 2


# ---- doublons
def test_exact_duplicate_detected_and_first_kept(audit, mini):
    d = copy.deepcopy(mini["Notes_CC_TP"][0]); d["_row"] = 9
    mini["Notes_CC_TP"].append(d)
    sim = audit.simulate(mini)
    assert has(sim, "Notes_CC_TP", "DUP_EXACT")
    assert sim["kept"]["Notes_CC_TP"] == 3
    assert sim["raw_count"]["Notes_CC_TP"] - sum(sim["rejected"]["Notes_CC_TP"].values()) == sim["kept"]["Notes_CC_TP"]


def test_duplicate_business_key_with_different_content_rejected(audit, mini):
    d = copy.deepcopy(mini["Inscriptions"][0]); d["_row"] = 9; d["DateInscription"] = "2024-09-17"
    mini["Inscriptions"].append(d)
    sim = audit.simulate(mini)
    assert has(sim, "Inscriptions", "DUP_KEY") and not has(sim, "Inscriptions", "DUP_EXACT")


def test_natural_key_duplicate_rejected(audit, mini):
    d = copy.deepcopy(mini["Notes_CC_TP"][0]); d["_row"] = 9; d["IDNote"] = "N9"
    mini["Notes_CC_TP"].append(d)
    sim = audit.simulate(mini)
    assert has(sim, "Notes_CC_TP", "DUP_KEY_NATURELLE")
    assert sim["kept"]["Notes_CC_TP"] == 3


# ---- references
def test_unknown_student_inscription_rejected_and_cascade(audit, mini):
    mini["Inscriptions"].append(dict(mini["Inscriptions"][0], _row=9, IDInscription="IX", CodeEtudiant="E999"))
    mini["Notes_CC_TP"].append(dict(mini["Notes_CC_TP"][0], _row=9, IDNote="NX", IDInscription="IX"))
    mini["Assiduite"].append(dict(mini["Assiduite"][0], _row=9, IDAssiduite="AX", IDInscription="IX"))
    sim = audit.simulate(mini)
    assert has(sim, "Inscriptions", "REF_ETUDIANT_INCONNU", "IX")
    assert has(sim, "Notes_CC_TP", "REF_INSCRIPTION_REJETEE", "NX")
    assert has(sim, "Assiduite", "REF_INSCRIPTION_REJETEE", "AX")
    assert sim["kept"]["Inscriptions"] == 2 and len(sim["results"]) == 2


def test_orphan_inscription_and_module_rejected(audit, mini):
    mini["Notes_CC_TP"].append(dict(mini["Notes_CC_TP"][0], _row=9, IDNote="N8", IDInscription="NOPE"))
    mini["Notes_CC_TP"].append(dict(mini["Notes_CC_TP"][0], _row=10, IDNote="N9", CodeModule="M_X_S1_01"))
    sim = audit.simulate(mini)
    assert has(sim, "Notes_CC_TP", "REF_INSCRIPTION_INCONNUE", "N8")
    assert has(sim, "Notes_CC_TP", "REF_MODULE_INCONNU", "N9")


def test_module_not_in_student_plan_rejected(audit, mini):
    # module S5 rattache a une inscription S1
    mini["Notes_CC_TP"].append(dict(mini["Notes_CC_TP"][0], _row=9, IDNote="N7", CodeModule="M_F_S5_01"))
    sim = audit.simulate(mini)
    assert has(sim, "Notes_CC_TP", "MODULE_NON_ATTENDU", "N7")


def test_invalid_coefficient_rejects_module(audit, mini):
    mini["Modules"][0]["Coefficient"] = 0
    sim = audit.simulate(mini)
    assert has(sim, "Modules", "COEFFICIENT_INVALIDE")
    assert "M_F_S1_01" not in sim["dims"]["modules"]


def test_invalid_credits_set_to_null_module_kept(audit, mini):
    mini["Modules"][0]["Credits"] = -3
    sim = audit.simulate(mini)
    assert has(sim, "Modules", "CREDITS_INVALIDES")
    assert sim["dims"]["modules"]["M_F_S1_01"]["_credits"] is None


# ---- notes ABS / hors bareme / manquantes
def test_abs_is_null_not_zero(audit, mini):
    mini["Notes_CC_TP"][0]["NoteTP"] = "ABS"
    sim = audit.simulate(mini)
    p = next(p for p in sim["perf"] if p["IDInscription"] == "I1" and p["CodeModule"] == "M_F_S1_01")
    assert has(sim, "Notes_CC_TP", "NOTE_ABS") and p["NoteTP"] is None and p["QualiteTP"] == "ABS"
    assert p["NoteFinaleModule"] is None


def test_out_of_range_notes_set_to_null_not_clamped(audit, mini):
    mini["Notes_CC_TP"][0]["NoteCC"] = 22.3
    mini["Notes_CC_TP"][1]["NoteTP"] = -1
    mini["Examens_Finaux"][0]["NoteExamen"] = 21
    sim = audit.simulate(mini)
    assert sum(1 for a in sim["registry"].items if a["RuleCode"] == "NOTE_HORS_BAREME") == 3
    p = next(p for p in sim["perf"] if p["CodeModule"] == "M_F_S1_01" and p["IDInscription"] == "I1")
    assert p["NoteCC"] is None and p["QualiteCC"] == "HORS_BAREME" and p["NoteExamen"] is None


def test_bounds_inclusive(audit, mini):
    mini["Notes_CC_TP"][0]["NoteCC"] = 0
    mini["Notes_CC_TP"][0]["NoteTP"] = 20
    sim = audit.simulate(mini)
    assert not has(sim, "Notes_CC_TP", "NOTE_HORS_BAREME")


def test_missing_note_stays_null(audit, mini):
    mini["Notes_CC_TP"][0]["NoteCC"] = None
    sim = audit.simulate(mini)
    p = next(p for p in sim["perf"] if p["CodeModule"] == "M_F_S1_01" and p["IDInscription"] == "I1")
    assert has(sim, "Notes_CC_TP", "NOTE_MANQUANTE") and p["NoteCC"] is None and p["QualiteCC"] == "MANQUANT"


def test_non_numeric_text_note(audit, mini):
    mini["Notes_CC_TP"][0]["NoteCC"] = "abc"
    sim = audit.simulate(mini)
    assert has(sim, "Notes_CC_TP", "NOTE_NON_NUMERIQUE")


# ---- assiduite
def test_attendance_anomalies(audit, mini):
    mini["Assiduite"][0]["NbAbsences"] = -2
    mini["Assiduite"][1]["NbAbsences"] = 20      # > 14 seances
    mini["Assiduite"][2]["NbSeances"] = 0
    sim = audit.simulate(mini)
    assert has(sim, "Assiduite", "ABSENCES_NEGATIVES", "A1")
    assert has(sim, "Assiduite", "ABSENCES_SUP_SEANCES", "A2")
    assert has(sim, "Assiduite", "SEANCES_INVALIDE", "A3")
    q = {p["IDAssiduite"]: p for p in sim["perf"] if p["IDAssiduite"]}
    assert q["A1"]["NbAbsences"] is None and q["A2"]["NbAbsences"] is None and q["A3"]["NbSeances"] is None
    assert q["A2"]["NbSeances"] == 14       # seances conservees


def test_missing_absences_not_zero(audit, mini):
    mini["Assiduite"][0]["NbAbsences"] = None
    sim = audit.simulate(mini)
    assert has(sim, "Assiduite", "ABSENCES_MANQUANTES")
    p = next(p for p in sim["perf"] if p["IDAssiduite"] == "A1")
    assert p["NbAbsences"] is None


def test_non_integer_absences(audit, mini):
    mini["Assiduite"][0]["NbAbsences"] = 1.5
    sim = audit.simulate(mini)
    assert has(sim, "Assiduite", "ABSENCES_NON_ENTIERES")


# ---- temporel
def test_temporal_inconsistencies_flagged(audit, mini):
    mini["Notes_CC_TP"][0]["DateSaisie"] = "2030-01-01"
    mini["Inscriptions"][0]["DateInscription"] = "2024-08-01"          # avant l'entree et hors periode
    mini["Examens_Finaux"][0]["DateExamen"] = "not-a-date"
    sim = audit.simulate(mini)
    assert has(sim, "Notes_CC_TP", "DATE_HORS_PERIODE")
    assert has(sim, "Inscriptions", "DATE_AVANT_ENTREE") and has(sim, "Inscriptions", "DATE_HORS_PERIODE")
    assert has(sim, "Examens_Finaux", "DATE_INVALIDE")


def test_period_with_inverted_dates_rejected(audit, mini):
    mini["Periodes"][0]["DateDebut"], mini["Periodes"][0]["DateFin"] = "2025-02-01", "2024-09-01"
    sim = audit.simulate(mini)
    assert has(sim, "Periodes", "PERIODE_DATES_INVALIDES")


# ---- moyenne ponderee et seuil
def test_weighted_average_exact(audit, mini):
    sim = audit.simulate(mini)
    r = result(sim, "I1")
    # NF1 = 3+2.4+7 = 12.4 (coef 2) ; NF2 = 2.4+2+6 = 10.4 (coef 3) -> (24.8+31.2)/5 = 11.2
    assert r["SommeNotesPonderees"] == Decimal("56.0") and r["SommeCoefficients"] == 5
    assert r["MoyenneSemestre"] == Decimal("11.2")
    assert r["DecisionHistorique"] == "Non admis" and r["CibleEligible"]


def test_final_grade_formula(audit, mini):
    sim = audit.simulate(mini)
    p = next(p for p in sim["perf"] if p["IDInscription"] == "I1" and p["CodeModule"] == "M_F_S1_01")
    assert p["NoteFinaleModule"] == Decimal("0.30") * 10 + Decimal("0.20") * 12 + Decimal("0.50") * 14


def test_threshold_exactly_12_is_admis(audit, mini):
    for r in mini["Notes_CC_TP"][:2]:
        r["NoteCC"] = r["NoteTP"] = 12
    for r in mini["Examens_Finaux"]:
        r["NoteExamen"] = 12
    sim = audit.simulate(mini)
    assert result(sim, "I1")["MoyenneSemestre"] == Decimal(12)
    assert result(sim, "I1")["DecisionHistorique"] == "Admis"


def test_threshold_just_below_12_is_non_admis_no_rounding(audit, mini):
    for r in mini["Notes_CC_TP"][:2]:
        r["NoteCC"] = r["NoteTP"] = 12
    mini["Examens_Finaux"][0]["NoteExamen"] = 11.9
    mini["Examens_Finaux"][1]["NoteExamen"] = 12
    sim = audit.simulate(mini)
    r = result(sim, "I1")
    assert r["MoyenneSemestre"] < 12 and round(float(r["MoyenneSemestre"]), 1) == 12.0   # l'arrondi masquerait l'ecart
    assert r["DecisionHistorique"] == "Non admis"


# ---- cibles incompletes / S5
def test_incomplete_target_not_computable_and_excluded(audit, mini):
    mini["Notes_CC_TP"][0]["NoteTP"] = "ABS"
    sim = audit.simulate(mini)
    r = result(sim, "I1")
    assert r["CibleEligible"] is False and r["MoyenneSemestre"] is None and r["DecisionHistorique"] is None
    assert r["SommeNotesPonderees"] is None
    assert has(sim, "(derive)", "CIBLE_NON_CALCULABLE", "I1")


def test_missing_exam_row_makes_target_incomplete(audit, mini):
    mini["Examens_Finaux"].pop()
    sim = audit.simulate(mini)
    assert has(sim, "Examens_Finaux", "LIGNE_ATTENDUE_ABSENTE")
    assert result(sim, "I1")["DecisionHistorique"] is None


def test_s5_never_gets_historical_target(audit, mini):
    sim = audit.simulate(mini)
    r = result(sim, "I5")
    assert r["Historique"] is False and r["DecisionHistorique"] is None and r["MoyenneSemestre"] is None
    assert r["CibleEligible"] is False
    p = next(p for p in sim["perf"] if p["IDInscription"] == "I5")
    assert p["NoteExamen"] is None and p["NoteFinaleModule"] is None and p["QualiteExamen"] == "NON_APPLICABLE"


def test_exam_on_s5_is_rejected_even_if_valid(audit, mini):
    mini["Examens_Finaux"].append(dict(mini["Examens_Finaux"][0], _row=9, IDExamen="XS5", IDInscription="I5", CodeModule="M_F_S5_01", NoteExamen=15))
    sim = audit.simulate(mini)
    assert has(sim, "Examens_Finaux", "EXAMEN_SEMESTRE_EN_COURS", "XS5")
    assert result(sim, "I5")["DecisionHistorique"] is None
    assert all(p["NoteExamen"] is None for p in sim["perf"] if p["IDInscription"] == "I5")


def test_s5_with_missing_features_is_kept(audit, mini):
    mini["Notes_CC_TP"][2]["NoteCC"] = None
    mini["Assiduite"][2]["NbAbsences"] = None
    sim = audit.simulate(mini)
    assert "I5" in sim["inscriptions"]
    r = result(sim, "I5")
    assert r["MoyenneCC"] is None and r["TauxAbsence"] is None and r["NbModulesAttendus"] == 1


def test_pre_exam_aggregates_ignore_exam(audit, mini):
    sim = audit.simulate(mini)
    r = result(sim, "I1")
    # MoyenneCC = (10*2 + 8*3)/5 = 8.8 ; MoyenneTP = (12*2 + 10*3)/5 = 10.8
    assert r["MoyenneCC"] == Decimal("8.8") and r["MoyenneTP"] == Decimal("10.8")
    assert r["TauxAbsence"] == Decimal(2) / Decimal(30)


# ---- effectifs
def test_counts_are_consistent(audit, mini):
    d = copy.deepcopy(mini["Notes_CC_TP"][0]); d["_row"] = 9
    mini["Notes_CC_TP"].append(d)
    mini["Inscriptions"].append(dict(mini["Inscriptions"][0], _row=9, IDInscription="IZ", CodeEtudiant="E404"))
    sim = audit.simulate(mini)
    for n in audit.ORDER:
        assert sim["raw_count"][n] - sum(sim["rejected"][n].values()) == sim["kept"][n], n
    assert len(sim["results"]) == sim["kept"]["Inscriptions"]
    assert len(sim["perf"]) == sum(r["NbModulesAttendus"] for r in sim["results"])


def test_trailing_spaces_corrected(audit, mini):
    mini["Etudiants"][0]["Ville"] = "Fes  "
    sim = audit.simulate(mini)
    assert has(sim, "Etudiants", "ESPACES_PARASITES")
    assert sim["dims"]["etudiants"]["E1"]["Ville"] == "Fes"
