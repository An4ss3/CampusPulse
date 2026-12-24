"""Fixtures partagees. Les jeux de donnees ci-dessous sont des fixtures de test en memoire:
ils ne sont jamais ecrits dans le DW ni dans 00_sources."""
import copy
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_audit():
    spec = importlib.util.spec_from_file_location("audit_sources", ROOT / "01_Analyse" / "audit_sources.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["audit_sources"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def audit():
    return _load_audit()


@pytest.fixture(scope="session")
def root():
    return ROOT


@pytest.fixture(scope="session")
def real_sim(audit):
    """Simulation sur les vrais fichiers (lecture seule)."""
    S_all = audit.load_all()
    S = {n: S_all[n]["rows"] for n in audit.ORDER}
    return audit, S_all, S, audit.simulate(S)


def _row(audit, src, n, **kw):
    cols = list(audit.SOURCES[src]["cols"])
    r = {c: None for c in cols}
    r.update(kw)
    r["_row"] = n
    return r


@pytest.fixture()
def mini(audit):
    """Mini jeu coherent: 1 filiere, 1 etudiant, 2 periodes (S1 cloturee, S5 en cours)."""
    R = lambda src, n, **kw: _row(audit, src, n, **kw)
    S = {
        "Filieres": [R("Filieres", 2, CodeFiliere="F", NomFiliere="Filiere", Departement="D")],
        "Etudiants": [R("Etudiants", 2, CodeEtudiant="E1", LibelleEtudiant="Etudiant 1", CodeFiliere="F",
                        Ville="V", TypeBac="B", DateEntree="2024-09-01")],
        "Modules": [
            R("Modules", 2, CodeModule="M_F_S1_01", LibelleModule="A", CodeFiliere="F", CodeSemestre="S1", Coefficient=2, Credits=4),
            R("Modules", 3, CodeModule="M_F_S1_02", LibelleModule="B", CodeFiliere="F", CodeSemestre="S1", Coefficient=3, Credits=6),
            R("Modules", 4, CodeModule="M_F_S5_01", LibelleModule="C", CodeFiliere="F", CodeSemestre="S5", Coefficient=2, Credits=4)],
        "Periodes": [
            R("Periodes", 2, CodePeriode="P2425S1", AnneeUniversitaire="2024-2025", CodeSemestre="S1",
              DateDebut="2024-09-16", DateFin="2025-01-31", Statut="Cloturee"),
            R("Periodes", 3, CodePeriode="P2627S5", AnneeUniversitaire="2026-2027", CodeSemestre="S5",
              DateDebut="2026-09-14", DateFin="2027-01-30", Statut="En_cours")],
        "Inscriptions": [
            R("Inscriptions", 2, IDInscription="I1", CodeEtudiant="E1", CodePeriode="P2425S1",
              DateInscription="2024-09-16", StatutInscription="Inscrit"),
            R("Inscriptions", 3, IDInscription="I5", CodeEtudiant="E1", CodePeriode="P2627S5",
              DateInscription="2026-09-14", StatutInscription="Inscrit")],
        "Notes_CC_TP": [
            R("Notes_CC_TP", 2, IDNote="N1", IDInscription="I1", CodeModule="M_F_S1_01", NoteCC=10, NoteTP=12, DateSaisie="2024-11-22"),
            R("Notes_CC_TP", 3, IDNote="N2", IDInscription="I1", CodeModule="M_F_S1_02", NoteCC=8.0, NoteTP=10.0, DateSaisie="2024-11-22"),
            R("Notes_CC_TP", 4, IDNote="N3", IDInscription="I5", CodeModule="M_F_S5_01", NoteCC=11.5, NoteTP=13, DateSaisie="2026-11-22")],
        "Assiduite": [
            R("Assiduite", 2, IDAssiduite="A1", IDInscription="I1", CodeModule="M_F_S1_01", NbSeances=16, NbAbsences=2, DateMAJ="2024-11-22"),
            R("Assiduite", 3, IDAssiduite="A2", IDInscription="I1", CodeModule="M_F_S1_02", NbSeances=14, NbAbsences=0, DateMAJ="2024-11-22"),
            R("Assiduite", 4, IDAssiduite="A3", IDInscription="I5", CodeModule="M_F_S5_01", NbSeances=12, NbAbsences=1, DateMAJ="2026-11-22")],
        "Examens_Finaux": [
            R("Examens_Finaux", 2, IDExamen="X1", IDInscription="I1", CodeModule="M_F_S1_01", NoteExamen=14, DateExamen="2025-01-20"),
            R("Examens_Finaux", 3, IDExamen="X2", IDInscription="I1", CodeModule="M_F_S1_02", NoteExamen=12, DateExamen="2025-01-20")],
    }
    return S


@pytest.fixture()
def mini_copy(mini):
    return lambda: copy.deepcopy(mini)
