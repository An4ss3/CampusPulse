#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""CampusPulse - Audit reproductible des 8 sources Excel (Partie A).

Principes
- Les classeurs de 00_sources/ sont ouverts en lecture seule (octets lus, jamais ecrits).
- Aucun resultat attendu n'est code en dur: tout est calcule depuis les fichiers.
- La simulation des regles qualite est faite EN MEMOIRE. Aucun fichier nettoye n'est
  produit: le chargement du DW reste exclusivement le role de Pentaho.

Usage:  .venv\\Scripts\\python.exe 01_Analyse\\audit_sources.py
"""
from __future__ import annotations

import collections
import csv
import datetime as dt
import hashlib
import json
import re
import statistics
import sys
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "00_sources"
OUT_DIR = ROOT / "01_Analyse"

# --------------------------------------------------------------------------
# Specification des sources (nom, fichier, cles, colonnes documentees)
# --------------------------------------------------------------------------
# colonne -> (type logique, description, cible DW)
SOURCES = {
    "Filieres": dict(
        file="01_Filieres.xlsx", bk=["CodeFiliere"], alt=[],
        grain="1 ligne = 1 filiere", origin="Direction des etudes",
        required=["CodeFiliere", "NomFiliere"],
        cols={
            "CodeFiliere": ("Identifiant texte", "Code metier de la filiere", "dw.DimFiliere.CodeFiliere"),
            "NomFiliere": ("Texte", "Libelle de la filiere", "dw.DimFiliere.NomFiliere"),
            "Departement": ("Texte", "Departement de rattachement", "dw.DimFiliere.Departement"),
        }),
    "Etudiants": dict(
        file="02_Etudiants.xlsx", bk=["CodeEtudiant"], alt=[],
        grain="1 ligne = 1 etudiant (fictif)", origin="Scolarite",
        required=["CodeEtudiant", "CodeFiliere"],
        cols={
            "CodeEtudiant": ("Identifiant texte", "Code etudiant fictif", "dw.DimEtudiant.CodeEtudiant"),
            "LibelleEtudiant": ("Texte", "Libelle fictif", "dw.DimEtudiant.LibelleEtudiant"),
            "CodeFiliere": ("Reference", "Filiere de l'etudiant -> Filieres", "dw.FactPerformanceModule.FiliereKey (lookup)"),
            "Ville": ("Texte", "Ville", "dw.DimEtudiant.Ville"),
            "TypeBac": ("Texte", "Type de baccalaureat", "dw.DimEtudiant.TypeBac"),
            "DateEntree": ("Date ISO (texte)", "Date d'entree dans l'etablissement", "dw.DimEtudiant.DateEntree"),
        }),
    "Modules": dict(
        file="03_Modules.xlsx", bk=["CodeModule"], alt=[],
        grain="1 ligne = 1 module d'une filiere pour un semestre", origin="Departements",
        required=["CodeModule", "CodeFiliere", "CodeSemestre", "Coefficient"],
        cols={
            "CodeModule": ("Identifiant texte", "Code module (M_<filiere>_<semestre>_<nn>)", "dw.DimModule.CodeModule"),
            "LibelleModule": ("Texte", "Libelle (repete entre filieres)", "dw.DimModule.LibelleModule"),
            "CodeFiliere": ("Reference", "Filiere du module -> Filieres", "dw.DimModule.CodeFiliere (attribut)"),
            "CodeSemestre": ("Reference", "Semestre S1..S5 -> Periodes.CodeSemestre", "dw.DimModule.CodeSemestre"),
            "Coefficient": ("Entier", "Coefficient > 0 utilise dans la moyenne", "dw.DimModule.Coefficient"),
            "Credits": ("Entier", "Credits > 0", "dw.DimModule.Credits"),
        }),
    "Periodes": dict(
        file="04_Periodes.xlsx", bk=["CodePeriode"], alt=[],
        grain="1 ligne = 1 semestre d'une annee universitaire", origin="Scolarite",
        required=["CodePeriode", "AnneeUniversitaire", "CodeSemestre", "DateDebut", "DateFin", "Statut"],
        cols={
            "CodePeriode": ("Identifiant texte", "Code periode", "dw.DimPeriode.CodePeriode"),
            "AnneeUniversitaire": ("Texte AAAA-AAAA", "Annee universitaire", "dw.DimPeriode.AnneeUniversitaire"),
            "CodeSemestre": ("Texte S<n>", "Semestre", "dw.DimPeriode.CodeSemestre"),
            "DateDebut": ("Date ISO (texte)", "Debut de periode", "dw.DimPeriode.DateDebut"),
            "DateFin": ("Date ISO (texte)", "Fin de periode", "dw.DimPeriode.DateFin"),
            "Statut": ("Texte (Cloturee/En_cours)", "Statut", "dw.DimPeriode.Statut"),
        }),
    "Inscriptions": dict(
        file="05_Inscriptions.xlsx", bk=["IDInscription"], alt=[["CodeEtudiant", "CodePeriode"]],
        grain="1 ligne = 1 etudiant x 1 periode", origin="Scolarite",
        required=["IDInscription", "CodeEtudiant", "CodePeriode"],
        cols={
            "IDInscription": ("Identifiant texte", "Cle metier de l'inscription", "dw.FactResultatSemestre.IDInscription"),
            "CodeEtudiant": ("Reference", "-> Etudiants", "dw.FactResultatSemestre.EtudiantKey (lookup)"),
            "CodePeriode": ("Reference", "-> Periodes", "dw.FactResultatSemestre.PeriodeKey (lookup)"),
            "DateInscription": ("Date ISO (texte)", "Date d'inscription", "(controle uniquement)"),
            "StatutInscription": ("Texte", "Statut (valeur unique: Inscrit)", "(controle uniquement)"),
        }),
    "Notes_CC_TP": dict(
        file="06_Notes_CC_TP.xlsx", bk=["IDNote"], alt=[["IDInscription", "CodeModule"]],
        grain="1 ligne = 1 inscription x 1 module", origin="Enseignants",
        required=["IDNote", "IDInscription", "CodeModule"],
        cols={
            "IDNote": ("Identifiant texte", "Cle metier de la note", "dw.FactPerformanceModule.IDNote"),
            "IDInscription": ("Reference", "-> Inscriptions", "dw.FactPerformanceModule.IDInscription"),
            "CodeModule": ("Reference", "-> Modules", "dw.FactPerformanceModule.ModuleKey (lookup)"),
            "NoteCC": ("Decimal [0;20]", "Note de controle continu", "dw.FactPerformanceModule.NoteCC"),
            "NoteTP": ("Decimal [0;20] (ABS possible)", "Note de TP", "dw.FactPerformanceModule.NoteTP"),
            "DateSaisie": ("Date ISO (texte)", "Date de saisie", "(controle uniquement)"),
        }),
    "Assiduite": dict(
        file="07_Assiduite.xlsx", bk=["IDAssiduite"], alt=[["IDInscription", "CodeModule"]],
        grain="1 ligne = 1 inscription x 1 module", origin="Vie universitaire",
        required=["IDAssiduite", "IDInscription", "CodeModule"],
        cols={
            "IDAssiduite": ("Identifiant texte", "Cle metier de l'assiduite", "dw.FactPerformanceModule.IDAssiduite"),
            "IDInscription": ("Reference", "-> Inscriptions", "dw.FactPerformanceModule.IDInscription"),
            "CodeModule": ("Reference", "-> Modules", "dw.FactPerformanceModule.ModuleKey (lookup)"),
            "NbSeances": ("Entier > 0", "Nombre de seances", "dw.FactPerformanceModule.NbSeances"),
            "NbAbsences": ("Entier [0;NbSeances]", "Nombre d'absences", "dw.FactPerformanceModule.NbAbsences"),
            "DateMAJ": ("Date ISO (texte)", "Date de mise a jour", "(controle uniquement)"),
        }),
    "Examens_Finaux": dict(
        file="08_Examens_Finaux.xlsx", bk=["IDExamen"], alt=[["IDInscription", "CodeModule"]],
        grain="1 ligne = 1 inscription x 1 module (periodes cloturees)", origin="Service des examens",
        required=["IDExamen", "IDInscription", "CodeModule"],
        cols={
            "IDExamen": ("Identifiant texte", "Cle metier de l'examen", "dw.FactPerformanceModule.IDExamen"),
            "IDInscription": ("Reference", "-> Inscriptions", "dw.FactPerformanceModule.IDInscription"),
            "CodeModule": ("Reference", "-> Modules", "dw.FactPerformanceModule.ModuleKey (lookup)"),
            "NoteExamen": ("Decimal [0;20] (ABS possible)", "Note d'examen final", "dw.FactPerformanceModule.NoteExamen"),
            "DateExamen": ("Date ISO (texte)", "Date de l'examen", "(controle uniquement)"),
        }),
}
ORDER = list(SOURCES)

# Relations declarees par le cahier des charges (enfant, colonne, parent, colonne)
RELATIONS = [
    ("Etudiants", "CodeFiliere", "Filieres", "CodeFiliere"),
    ("Modules", "CodeFiliere", "Filieres", "CodeFiliere"),
    ("Modules", "CodeSemestre", "Periodes", "CodeSemestre"),
    ("Inscriptions", "CodeEtudiant", "Etudiants", "CodeEtudiant"),
    ("Inscriptions", "CodePeriode", "Periodes", "CodePeriode"),
    ("Notes_CC_TP", "IDInscription", "Inscriptions", "IDInscription"),
    ("Notes_CC_TP", "CodeModule", "Modules", "CodeModule"),
    ("Assiduite", "IDInscription", "Inscriptions", "IDInscription"),
    ("Assiduite", "CodeModule", "Modules", "CodeModule"),
    ("Examens_Finaux", "IDInscription", "Inscriptions", "IDInscription"),
    ("Examens_Finaux", "CodeModule", "Modules", "CodeModule"),
]

NOTE_MIN, NOTE_MAX = Decimal(0), Decimal(20)
W_CC, W_TP, W_EX = Decimal("0.30"), Decimal("0.20"), Decimal("0.50")
SEUIL = Decimal(12)

# --------------------------------------------------------------------------
# Catalogue des regles qualite
# code -> (severite, action, description, justification)
# --------------------------------------------------------------------------
REJECT, CASCADE, SETNULL, FLAG, CORRECT, EXCLUDE = (
    "REJETER_LIGNE", "REJETER_LIGNE_CASCADE", "METTRE_A_NULL", "CONSERVER_AVEC_INDICATEUR",
    "CORRIGER", "EXCLURE_APPRENTISSAGE")

RULES = {
    "ESPACES_PARASITES": ("Mineure", CORRECT, "Espaces en debut/fin de valeur texte",
                          "Correction deterministe (TRIM) sans perte d'information."),
    "CHAMP_OBLIGATOIRE_NULL": ("Majeure", REJECT, "Cle ou champ obligatoire vide",
                               "Une ligne sans cle ou sans reference ne peut pas etre rattachee."),
    "ATTRIBUT_MANQUANT": ("Mineure", FLAG, "Attribut descriptif vide",
                          "Conserve; l'attribut reste NULL, aucune valeur inventee."),
    "DUP_EXACT": ("Majeure", REJECT, "Doublon exact (toutes colonnes identiques)",
                  "On conserve la premiere occurrence, les copies sont rejetees (idempotence)."),
    "DUP_KEY": ("Majeure", REJECT, "Doublon sur cle metier avec contenu different",
                "Conflit non arbitrable automatiquement: premiere occurrence conservee, suivantes rejetees et tracees."),
    "DUP_KEY_NATURELLE": ("Majeure", REJECT, "Doublon sur cle naturelle (ex. etudiant x periode, inscription x module)",
                          "Garantit le grain de la table de faits."),
    "REF_FILIERE_INCONNUE": ("Majeure", REJECT, "Code filiere absent du referentiel Filieres",
                             "Impossible de rattacher a la dimension filiere."),
    "REF_SEMESTRE_INCONNU": ("Majeure", REJECT, "Semestre du module absent de Periodes",
                             "Module non rattachable a un semestre."),
    "REF_ETUDIANT_INCONNU": ("Majeure", REJECT, "Etudiant de l'inscription absent de Etudiants",
                             "Pas de lookup possible vers DimEtudiant; rejet pour garder l'integrite referentielle."),
    "REF_PERIODE_INCONNUE": ("Majeure", REJECT, "Periode de l'inscription absente de Periodes",
                             "Pas de lookup possible vers DimPeriode."),
    "REF_INSCRIPTION_INCONNUE": ("Majeure", REJECT, "Inscription absente de Inscriptions",
                                 "Ligne orpheline."),
    "REF_INSCRIPTION_REJETEE": ("Majeure", CASCADE, "Inscription parente rejetee par une autre regle",
                                "Rejet en cascade: une mesure sans inscription valide ne peut pas etre chargee."),
    "REF_MODULE_INCONNU": ("Majeure", REJECT, "Module absent de Modules (ou module rejete)",
                           "Pas de lookup possible vers DimModule."),
    "MODULE_NON_ATTENDU": ("Majeure", REJECT, "Module hors du plan d'etudes attendu (filiere de l'etudiant, semestre de la periode)",
                           "Hors grain attendu inscription x module."),
    "COEFFICIENT_INVALIDE": ("Majeure", REJECT, "Coefficient non numerique, non entier ou <= 0",
                             "La moyenne ponderee est incalculable sans coefficient fiable."),
    "CREDITS_INVALIDES": ("Mineure", SETNULL, "Credits non numeriques ou <= 0",
                          "Les credits n'entrent pas dans la moyenne: mesure mise a NULL, module conserve."),
    "CODE_MODULE_INCOHERENT": ("Mineure", FLAG, "Code module incoherent avec filiere/semestre declares",
                               "Signalement uniquement; les colonnes declarees font foi."),
    "PERIODE_DATES_INVALIDES": ("Majeure", REJECT, "Dates de periode invalides ou DateDebut > DateFin",
                                "Periode inutilisable."),
    "STATUT_PERIODE_INVALIDE": ("Majeure", REJECT, "Statut de periode hors {Cloturee, En_cours}",
                                "Le statut pilote la disponibilite des examens et des cibles."),
    "PERIODE_INCOHERENTE": ("Mineure", FLAG, "Code periode/semestre/annee incoherents",
                            "Signalement uniquement."),
    "DATE_INVALIDE": ("Mineure", SETNULL, "Date non interpretable (AAAA-MM-JJ attendu)",
                      "Colonne de date mise a NULL, ligne conservee."),
    "DATE_HORS_PERIODE": ("Mineure", FLAG, "Date hors de l'intervalle de la periode",
                          "Incoherence temporelle signalee, ligne conservee."),
    "DATE_AVANT_ENTREE": ("Mineure", FLAG, "Inscription anterieure a la date d'entree de l'etudiant",
                          "Incoherence temporelle signalee, ligne conservee."),
    "STATUT_INSCRIPTION_INVALIDE": ("Mineure", FLAG, "Statut d'inscription different de 'Inscrit'",
                                    "Signalement uniquement."),
    "NOTE_MANQUANTE": ("Majeure", FLAG, "Note vide",
                       "La mesure reste NULL (jamais 0). Le resultat semestriel concerne devient non calculable."),
    "NOTE_ABS": ("Majeure", SETNULL, "Valeur textuelle ABS dans une note",
                 "ABS (absent) n'est pas 0: mesure NULL + qualite 'ABS'. Decision pedagogique a valider."),
    "NOTE_NON_NUMERIQUE": ("Majeure", SETNULL, "Texte non numerique dans une note (hors ABS)",
                           "Mesure NULL, valeur brute tracee."),
    "NOTE_HORS_BAREME": ("Majeure", SETNULL, "Note numerique hors [0;20]",
                         "Valeur impossible: mesure NULL, pas d'ecretage (ne pas inventer une note)."),
    "SEANCES_INVALIDE": ("Majeure", SETNULL, "NbSeances vide, non entier ou <= 0",
                         "Taux d'absence incalculable: NbSeances NULL."),
    "ABSENCES_MANQUANTES": ("Mineure", FLAG, "NbAbsences vide",
                            "NULL conserve: une absence inconnue n'est pas zero absence."),
    "ABSENCES_NEGATIVES": ("Majeure", SETNULL, "NbAbsences < 0",
                           "Valeur impossible: NULL."),
    "ABSENCES_NON_ENTIERES": ("Majeure", SETNULL, "NbAbsences non entier",
                              "Valeur impossible: NULL."),
    "ABSENCES_SUP_SEANCES": ("Majeure", SETNULL, "NbAbsences > NbSeances",
                             "Incoherence: NbAbsences NULL, NbSeances conserve."),
    "EXAMEN_SEMESTRE_EN_COURS": ("Majeure", REJECT, "Examen final present pour un semestre non cloture",
                                 "Interdit par le cahier (S5 sans note finale); protege contre la fuite d'information."),
    "LIGNE_ATTENDUE_ABSENTE": ("Majeure", FLAG, "Ligne attendue (inscription x module) absente de la source",
                               "Ligne de fait creee avec mesures NULL et qualite LIGNE_ABSENTE."),
    "AUCUN_MODULE_ATTENDU": ("Majeure", FLAG, "Aucun module au plan d'etudes pour (filiere, semestre)",
                             "Inscription conservee, resultat non calculable."),
    "CIBLE_NON_CALCULABLE": ("Majeure", EXCLUDE, "Moyenne semestrielle non calculable de facon fiable (note finale manquante)",
                             "Pas d'imputation de la cible: MoyenneSemestre et decision NULL, exclue de l'apprentissage ML."),
}


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------
def is_blank(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip() == "")


def to_decimal(v):
    """Retourne (Decimal|None, statut) ; statut in OK, MANQUANT, ABS, NON_NUMERIQUE."""
    if is_blank(v):
        return None, "MANQUANT"
    if isinstance(v, bool):
        return None, "NON_NUMERIQUE"
    if isinstance(v, (int, float, Decimal)):
        try:
            d = Decimal(repr(v)) if isinstance(v, float) else Decimal(v)
        except InvalidOperation:
            return None, "NON_NUMERIQUE"
        if d.is_nan() or d.is_infinite():
            return None, "NON_NUMERIQUE"
        return d, "OK"
    s = str(v).strip()
    if s.upper() == "ABS":
        return None, "ABS"
    try:
        d = Decimal(s.replace(",", "."))
    except InvalidOperation:
        return None, "NON_NUMERIQUE"
    if d.is_nan() or d.is_infinite():
        return None, "NON_NUMERIQUE"
    return d, "OK"


def to_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if is_blank(v):
        return None
    try:
        return dt.date.fromisoformat(str(v).strip())
    except ValueError:
        return None


def is_int_like(d: Decimal) -> bool:
    return d == d.to_integral_value()


def norm_cell(v):
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, float) and v == int(v):
        return int(v)
    return v


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def key_str(row: dict, cols) -> str:
    return "|".join("" if row.get(c) is None else str(row.get(c)) for c in cols)


# --------------------------------------------------------------------------
# Lecture des classeurs (lecture seule)
# --------------------------------------------------------------------------
def read_workbook(path: Path):
    """Lit la 1re feuille avec openpyxl (read_only). Retourne (feuille, entetes, lignes[dict+_row])."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb[wb.sheetnames[0]]
        sheet = ws.title
        it = ws.iter_rows(values_only=True)
        header = [str(c) for c in next(it)]
        rows = []
        for i, vals in enumerate(it, start=2):
            if all(v is None for v in vals):
                continue
            d = {h: v for h, v in zip(header, vals)}
            d["_row"] = i
            rows.append(d)
        return sheet, header, rows, wb.sheetnames
    finally:
        wb.close()


def xml_row_count(path: Path) -> dict:
    """Comptage independant: lecture du XML de la feuille (sans openpyxl)."""
    with zipfile.ZipFile(path, "r") as z:
        names = [n for n in z.namelist() if n.startswith("xl/worksheets/sheet")]
        xml = z.read(sorted(names)[0]).decode("utf-8", "ignore")
    dim = re.search(r'<(?:\w+:)?dimension ref="([^"]+)"', xml)
    n_rows = len(re.findall(r"<(?:\w+:)?row[ >]", xml))
    return dict(dimension=dim.group(1) if dim else None, xml_rows=n_rows, xml_data_rows=n_rows - 1)


def load_all(src_dir: Path = SRC_DIR) -> dict:
    out = {}
    for name, spec in SOURCES.items():
        p = src_dir / spec["file"]
        sheet, header, rows, sheets = read_workbook(p)
        out[name] = dict(path=p, sheet=sheet, sheets=sheets, header=header, rows=rows)
    return out


# --------------------------------------------------------------------------
# Registre d'anomalies
# --------------------------------------------------------------------------
class Registry:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, source, row, key, column, raw, rule, extra=""):
        sev, action, desc, _ = RULES[rule]
        self.items.append(dict(
            Source=source, SourceFile=SOURCES[source]["file"] if source in SOURCES else "(derive)",
            ExcelRow=row, BusinessKey=key, Column=column,
            RawValue="" if raw is None else str(raw),
            RawType=type(raw).__name__ if raw is not None else "NoneType",
            RuleCode=rule, Severity=sev, Action=action,
            Description=desc + (f" [{extra}]" if extra else "")))


# --------------------------------------------------------------------------
# Simulation des regles qualite (miroir de ce que Pentaho devra faire)
# --------------------------------------------------------------------------
def simulate(S: dict) -> dict:
    """S: {source: list[dict avec _row]}. Retourne un dictionnaire de resultats simules."""
    reg = Registry()
    stats = {n: collections.Counter() for n in ORDER}
    rejected = {n: collections.Counter() for n in ORDER}
    raw_count = {n: len(S[n]) for n in ORDER}
    nulled_cells = collections.Counter()
    flagged_rows = collections.defaultdict(set)
    spec = SOURCES

    def reject(src, r, rule, col, raw):
        reg.add(src, r["_row"], key_str(r, spec[src]["bk"]), col, raw, rule)
        rejected[src][rule] += 1

    def trim_and_dedup(src):
        keep, seen_exact, seen_key = [], {}, {}
        seen_alt = [dict() for _ in spec[src]["alt"]]
        cols = list(spec[src]["cols"])
        for r in S[src]:
            r = dict(r)
            for c in cols:
                v = r.get(c)
                if isinstance(v, str) and v != v.strip():
                    reg.add(src, r["_row"], key_str(r, spec[src]["bk"]), c, v, "ESPACES_PARASITES")
                if isinstance(v, str):
                    v = v.strip()
                    r[c] = None if v == "" else v
            # champs obligatoires
            missing = [c for c in spec[src]["required"] if is_blank(r.get(c))]
            if missing:
                reject(src, r, "CHAMP_OBLIGATOIRE_NULL", ",".join(missing), None)
                continue
            sig = tuple(norm_cell(r.get(c)) for c in cols)
            if sig in seen_exact:
                reg.add(src, r["_row"], key_str(r, spec[src]["bk"]), "*", f"identique a la ligne {seen_exact[sig]}", "DUP_EXACT")
                rejected[src]["DUP_EXACT"] += 1
                continue
            seen_exact[sig] = r["_row"]
            k = key_str(r, spec[src]["bk"])
            if k in seen_key:
                reject(src, r, "DUP_KEY", ",".join(spec[src]["bk"]), f"cle deja vue ligne {seen_key[k]}")
                continue
            dup_alt = False
            for i, alt in enumerate(spec[src]["alt"]):
                ak = key_str(r, alt)
                if ak in seen_alt[i]:
                    reject(src, r, "DUP_KEY_NATURELLE", ",".join(alt), f"{ak} deja vue ligne {seen_alt[i][ak]}")
                    dup_alt = True
                    break
            if dup_alt:
                continue
            seen_key[k] = r["_row"]
            for i, alt in enumerate(spec[src]["alt"]):
                seen_alt[i][key_str(r, alt)] = r["_row"]
            keep.append(r)
        return keep

    def optional_missing(src, r):
        for c in spec[src]["cols"]:
            if c in spec[src]["required"]:
                continue
            if r.get(c) is None and c not in ("NoteCC", "NoteTP", "NoteExamen", "NbAbsences", "NbSeances",
                                              "DateSaisie", "DateMAJ", "DateExamen", "DateInscription", "StatutInscription"):
                reg.add(src, r["_row"], key_str(r, spec[src]["bk"]), c, None, "ATTRIBUT_MANQUANT")
                flagged_rows[src].add(r["_row"])

    # ---- Filieres
    filieres = {}
    for r in trim_and_dedup("Filieres"):
        optional_missing("Filieres", r)
        filieres[r["CodeFiliere"]] = r

    # ---- Periodes
    periodes = {}
    for r in trim_and_dedup("Periodes"):
        d1, d2 = to_date(r["DateDebut"]), to_date(r["DateFin"])
        if d1 is None or d2 is None or d1 > d2:
            reject("Periodes", r, "PERIODE_DATES_INVALIDES", "DateDebut,DateFin", f"{r['DateDebut']}..{r['DateFin']}")
            continue
        if r["Statut"] not in ("Cloturee", "En_cours"):
            reject("Periodes", r, "STATUT_PERIODE_INVALIDE", "Statut", r["Statut"])
            continue
        m = re.match(r"^P(\d{2})(\d{2})(S\d+)$", str(r["CodePeriode"]))
        an = re.match(r"^(\d{4})-(\d{4})$", str(r["AnneeUniversitaire"]))
        if not m or not an or m.group(3) != r["CodeSemestre"] or int(an.group(2)) != int(an.group(1)) + 1 \
                or an.group(1)[2:] != m.group(1) or an.group(2)[2:] != m.group(2):
            reg.add("Periodes", r["_row"], r["CodePeriode"], "CodePeriode", r["CodePeriode"], "PERIODE_INCOHERENTE")
            flagged_rows["Periodes"].add(r["_row"])
        r["_debut"], r["_fin"], r["_cloturee"] = d1, d2, r["Statut"] == "Cloturee"
        periodes[r["CodePeriode"]] = r
    semestres = {p["CodeSemestre"] for p in periodes.values()}

    # ---- Etudiants
    etudiants = {}
    for r in trim_and_dedup("Etudiants"):
        if r["CodeFiliere"] not in filieres:
            reject("Etudiants", r, "REF_FILIERE_INCONNUE", "CodeFiliere", r["CodeFiliere"])
            continue
        optional_missing("Etudiants", r)
        d = to_date(r.get("DateEntree"))
        if r.get("DateEntree") is not None and d is None:
            reg.add("Etudiants", r["_row"], r["CodeEtudiant"], "DateEntree", r["DateEntree"], "DATE_INVALIDE")
            nulled_cells["Etudiants.DateEntree"] += 1
        r["_entree"] = d
        etudiants[r["CodeEtudiant"]] = r

    # ---- Modules
    modules = {}
    for r in trim_and_dedup("Modules"):
        if r["CodeFiliere"] not in filieres:
            reject("Modules", r, "REF_FILIERE_INCONNUE", "CodeFiliere", r["CodeFiliere"])
            continue
        if r["CodeSemestre"] not in semestres:
            reject("Modules", r, "REF_SEMESTRE_INCONNU", "CodeSemestre", r["CodeSemestre"])
            continue
        coef, st = to_decimal(r["Coefficient"])
        if st != "OK" or not is_int_like(coef) or coef <= 0:
            reject("Modules", r, "COEFFICIENT_INVALIDE", "Coefficient", r["Coefficient"])
            continue
        r["_coef"] = int(coef)
        cr, st = to_decimal(r.get("Credits"))
        if st == "OK" and is_int_like(cr) and cr > 0:
            r["_credits"] = int(cr)
        else:
            reg.add("Modules", r["_row"], r["CodeModule"], "Credits", r.get("Credits"), "CREDITS_INVALIDES")
            nulled_cells["Modules.Credits"] += 1
            flagged_rows["Modules"].add(r["_row"])
            r["_credits"] = None
        m = re.match(r"^M_(.+)_(S\d+)_(\d+)$", str(r["CodeModule"]))
        if not m or m.group(1) != r["CodeFiliere"] or m.group(2) != r["CodeSemestre"]:
            reg.add("Modules", r["_row"], r["CodeModule"], "CodeModule", r["CodeModule"], "CODE_MODULE_INCOHERENT")
            flagged_rows["Modules"].add(r["_row"])
        optional_missing("Modules", r)
        modules[r["CodeModule"]] = r
    plan = collections.defaultdict(list)   # (filiere, semestre) -> [codes]
    for code, m in modules.items():
        plan[(m["CodeFiliere"], m["CodeSemestre"])].append(code)

    # ---- Inscriptions
    raw_ins_ids = {r.get("IDInscription") for r in S["Inscriptions"]}
    inscriptions = {}
    rejected_ins = set()
    seen_ins_after_dedup = trim_and_dedup("Inscriptions")
    kept_ids = set()
    for r in seen_ins_after_dedup:
        if r["CodeEtudiant"] not in etudiants:
            reject("Inscriptions", r, "REF_ETUDIANT_INCONNU", "CodeEtudiant", r["CodeEtudiant"])
            rejected_ins.add(r["IDInscription"])
            continue
        if r["CodePeriode"] not in periodes:
            reject("Inscriptions", r, "REF_PERIODE_INCONNUE", "CodePeriode", r["CodePeriode"])
            rejected_ins.add(r["IDInscription"])
            continue
        p, e = periodes[r["CodePeriode"]], etudiants[r["CodeEtudiant"]]
        if r.get("StatutInscription") != "Inscrit":
            reg.add("Inscriptions", r["_row"], r["IDInscription"], "StatutInscription", r.get("StatutInscription"), "STATUT_INSCRIPTION_INVALIDE")
            flagged_rows["Inscriptions"].add(r["_row"])
        d = to_date(r.get("DateInscription"))
        if r.get("DateInscription") is not None and d is None:
            reg.add("Inscriptions", r["_row"], r["IDInscription"], "DateInscription", r["DateInscription"], "DATE_INVALIDE")
            nulled_cells["Inscriptions.DateInscription"] += 1
        elif d is not None:
            if not (p["_debut"] <= d <= p["_fin"]):
                reg.add("Inscriptions", r["_row"], r["IDInscription"], "DateInscription", r["DateInscription"], "DATE_HORS_PERIODE")
                flagged_rows["Inscriptions"].add(r["_row"])
            if e["_entree"] and d < e["_entree"]:
                reg.add("Inscriptions", r["_row"], r["IDInscription"], "DateInscription", r["DateInscription"], "DATE_AVANT_ENTREE")
                flagged_rows["Inscriptions"].add(r["_row"])
        r["_filiere"], r["_semestre"] = e["CodeFiliere"], p["CodeSemestre"]
        r["_cloturee"] = p["_cloturee"]
        inscriptions[r["IDInscription"]] = r
        kept_ids.add(r["IDInscription"])
    # inscriptions dont un doublon a ete rejete: l'ID reste valide si l'original est conserve
    rejected_ins -= kept_ids

    def ref_ins(src, r):
        """Verifie l'inscription parente. Retourne l'inscription ou None (ligne rejetee)."""
        iid = r["IDInscription"]
        if iid in inscriptions:
            return inscriptions[iid]
        if iid in rejected_ins:
            reject(src, r, "REF_INSCRIPTION_REJETEE", "IDInscription", iid)
        else:
            reject(src, r, "REF_INSCRIPTION_INCONNUE", "IDInscription", iid)
        return None

    def ref_mod(src, r, ins):
        mc = r["CodeModule"]
        if mc not in modules:
            reject(src, r, "REF_MODULE_INCONNU", "CodeModule", mc)
            return False
        if mc not in plan.get((ins["_filiere"], ins["_semestre"]), []):
            reject(src, r, "MODULE_NON_ATTENDU", "CodeModule", mc)
            return False
        return True

    def date_check(src, r, ins, col):
        d = to_date(r.get(col))
        if r.get(col) is not None and d is None:
            reg.add(src, r["_row"], key_str(r, spec[src]["bk"]), col, r[col], "DATE_INVALIDE")
            nulled_cells[f"{src}.{col}"] += 1
            return
        if d is not None:
            p = periodes[ins["CodePeriode"]]
            if not (p["_debut"] <= d <= p["_fin"]):
                reg.add(src, r["_row"], key_str(r, spec[src]["bk"]), col, r[col], "DATE_HORS_PERIODE")
                flagged_rows[src].add(r["_row"])

    def note_measure(src, r, col):
        v, st = to_decimal(r.get(col))
        key = key_str(r, spec[src]["bk"])
        if st == "OK" and not (NOTE_MIN <= v <= NOTE_MAX):
            reg.add(src, r["_row"], key, col, r.get(col), "NOTE_HORS_BAREME")
            nulled_cells[f"{src}.{col}"] += 1
            flagged_rows[src].add(r["_row"])
            return None, "HORS_BAREME"
        if st == "MANQUANT":
            reg.add(src, r["_row"], key, col, r.get(col), "NOTE_MANQUANTE")
            flagged_rows[src].add(r["_row"])
        elif st == "ABS":
            reg.add(src, r["_row"], key, col, r.get(col), "NOTE_ABS")
            nulled_cells[f"{src}.{col}"] += 1
            flagged_rows[src].add(r["_row"])
        elif st == "NON_NUMERIQUE":
            reg.add(src, r["_row"], key, col, r.get(col), "NOTE_NON_NUMERIQUE")
            nulled_cells[f"{src}.{col}"] += 1
            flagged_rows[src].add(r["_row"])
        return v, st

    # ---- Notes CC/TP
    notes = {}
    for r in trim_and_dedup("Notes_CC_TP"):
        ins = ref_ins("Notes_CC_TP", r)
        if ins is None or not ref_mod("Notes_CC_TP", r, ins):
            continue
        date_check("Notes_CC_TP", r, ins, "DateSaisie")
        cc, scc = note_measure("Notes_CC_TP", r, "NoteCC")
        tp, stp = note_measure("Notes_CC_TP", r, "NoteTP")
        notes[(r["IDInscription"], r["CodeModule"])] = dict(r, _cc=cc, _scc=scc, _tp=tp, _stp=stp)

    # ---- Assiduite
    assid = {}
    for r in trim_and_dedup("Assiduite"):
        ins = ref_ins("Assiduite", r)
        if ins is None or not ref_mod("Assiduite", r, ins):
            continue
        date_check("Assiduite", r, ins, "DateMAJ")
        key = r["IDAssiduite"]
        ns, sns = to_decimal(r.get("NbSeances"))
        if sns != "OK" or not is_int_like(ns) or ns <= 0:
            reg.add("Assiduite", r["_row"], key, "NbSeances", r.get("NbSeances"), "SEANCES_INVALIDE")
            nulled_cells["Assiduite.NbSeances"] += 1
            flagged_rows["Assiduite"].add(r["_row"])
            ns, qs = None, "SEANCES_INVALIDE"
        else:
            ns, qs = int(ns), "OK"
        na, sna = to_decimal(r.get("NbAbsences"))
        if sna == "MANQUANT":
            reg.add("Assiduite", r["_row"], key, "NbAbsences", r.get("NbAbsences"), "ABSENCES_MANQUANTES")
            flagged_rows["Assiduite"].add(r["_row"])
            na, qa = None, "ABSENCES_MANQUANTES"
        elif sna != "OK":
            reg.add("Assiduite", r["_row"], key, "NbAbsences", r.get("NbAbsences"), "ABSENCES_NON_ENTIERES")
            nulled_cells["Assiduite.NbAbsences"] += 1
            flagged_rows["Assiduite"].add(r["_row"])
            na, qa = None, "ABSENCES_NON_ENTIERES"
        elif not is_int_like(na):
            reg.add("Assiduite", r["_row"], key, "NbAbsences", r.get("NbAbsences"), "ABSENCES_NON_ENTIERES")
            nulled_cells["Assiduite.NbAbsences"] += 1
            flagged_rows["Assiduite"].add(r["_row"])
            na, qa = None, "ABSENCES_NON_ENTIERES"
        elif na < 0:
            reg.add("Assiduite", r["_row"], key, "NbAbsences", r.get("NbAbsences"), "ABSENCES_NEGATIVES")
            nulled_cells["Assiduite.NbAbsences"] += 1
            flagged_rows["Assiduite"].add(r["_row"])
            na, qa = None, "ABSENCES_NEGATIVES"
        elif ns is not None and na > ns:
            reg.add("Assiduite", r["_row"], key, "NbAbsences", r.get("NbAbsences"), "ABSENCES_SUP_SEANCES")
            nulled_cells["Assiduite.NbAbsences"] += 1
            flagged_rows["Assiduite"].add(r["_row"])
            na, qa = None, "ABSENCES_SUP_SEANCES"
        else:
            na, qa = int(na), "OK"
        q = qs if qs != "OK" else qa
        assid[(r["IDInscription"], r["CodeModule"])] = dict(r, _ns=ns, _na=na, _q=q)

    # ---- Examens
    exams = {}
    for r in trim_and_dedup("Examens_Finaux"):
        ins = ref_ins("Examens_Finaux", r)
        if ins is None:
            continue
        if not ins["_cloturee"]:
            reject("Examens_Finaux", r, "EXAMEN_SEMESTRE_EN_COURS", "IDInscription", r["IDInscription"])
            continue
        if not ref_mod("Examens_Finaux", r, ins):
            continue
        date_check("Examens_Finaux", r, ins, "DateExamen")
        ex, st = note_measure("Examens_Finaux", r, "NoteExamen")
        exams[(r["IDInscription"], r["CodeModule"])] = dict(r, _ex=ex, _st=st)

    # ---- Faits: inscription x module attendu
    perf = []
    for iid, ins in inscriptions.items():
        mods = sorted(plan.get((ins["_filiere"], ins["_semestre"]), []))
        if not mods:
            reg.add("(derive)", None, iid, "CodeModule", None, "AUCUN_MODULE_ATTENDU")
        for mc in mods:
            n, a, e = notes.get((iid, mc)), assid.get((iid, mc)), exams.get((iid, mc))
            m = modules[mc]
            if n is None:
                reg.add("Notes_CC_TP", None, f"{iid}|{mc}", "(ligne)", None, "LIGNE_ATTENDUE_ABSENTE")
            if a is None:
                reg.add("Assiduite", None, f"{iid}|{mc}", "(ligne)", None, "LIGNE_ATTENDUE_ABSENTE")
            if ins["_cloturee"] and e is None:
                reg.add("Examens_Finaux", None, f"{iid}|{mc}", "(ligne)", None, "LIGNE_ATTENDUE_ABSENTE")
            cc = n["_cc"] if n else None
            tp = n["_tp"] if n else None
            ex = e["_ex"] if e else None
            nf = (W_CC * cc + W_TP * tp + W_EX * ex) if (ins["_cloturee"] and None not in (cc, tp, ex)) else None
            perf.append(dict(
                IDInscription=iid, CodeEtudiant=ins["CodeEtudiant"], CodePeriode=ins["CodePeriode"],
                CodeFiliere=ins["_filiere"], CodeSemestre=ins["_semestre"], CodeModule=mc,
                Coefficient=m["_coef"], Credits=m["_credits"], Cloturee=ins["_cloturee"],
                IDNote=n["IDNote"] if n else None, IDAssiduite=a["IDAssiduite"] if a else None,
                IDExamen=e["IDExamen"] if e else None,
                NoteCC=cc, NoteTP=tp, NoteExamen=ex,
                QualiteCC=n["_scc"] if n else "LIGNE_ABSENTE", QualiteTP=n["_stp"] if n else "LIGNE_ABSENTE",
                QualiteExamen=(e["_st"] if e else "LIGNE_ABSENTE") if ins["_cloturee"] else "NON_APPLICABLE",
                NbSeances=a["_ns"] if a else None, NbAbsences=a["_na"] if a else None,
                QualiteAssiduite=a["_q"] if a else "LIGNE_ABSENTE",
                NoteFinaleModule=nf))

    # ---- Resultats par inscription
    by_ins = collections.defaultdict(list)
    for p in perf:
        by_ins[p["IDInscription"]].append(p)
    results = []
    for iid, ins in inscriptions.items():
        ps = by_ins.get(iid, [])
        cl = ins["_cloturee"]
        den = sum(p["Coefficient"] for p in ps)
        ok_nf = [p for p in ps if p["NoteFinaleModule"] is not None]
        num = sum((p["NoteFinaleModule"] * p["Coefficient"] for p in ok_nf), Decimal(0))
        den_ok = sum(p["Coefficient"] for p in ok_nf)
        eligible = bool(cl and ps and len(ok_nf) == len(ps))
        moyenne = (num / Decimal(den_ok)) if eligible else None
        decision = None
        if eligible:
            decision = "Admis" if num >= SEUIL * den_ok else "Non admis"   # comparaison exacte, sans arrondi

        def wavg(field):
            sel = [p for p in ps if p[field] is not None]
            d = sum(p["Coefficient"] for p in sel)
            return (sum((p[field] * p["Coefficient"] for p in sel), Decimal(0)) / Decimal(d)) if d else None

        seances = sum(p["NbSeances"] for p in ps if p["NbSeances"] is not None and p["NbAbsences"] is not None)
        absn = sum(p["NbAbsences"] for p in ps if p["NbSeances"] is not None and p["NbAbsences"] is not None)
        reasons = []
        if cl and not eligible:
            for p in ps:
                if p["NoteFinaleModule"] is None:
                    reasons.append(f"{p['CodeModule']}(CC:{p['QualiteCC']},TP:{p['QualiteTP']},EX:{p['QualiteExamen']})")
            if not ps:
                reasons.append("aucun module attendu")
            reg.add("(derive)", None, iid, "MoyenneSemestre", None, "CIBLE_NON_CALCULABLE", "; ".join(reasons))
        results.append(dict(
            IDInscription=iid, CodeEtudiant=ins["CodeEtudiant"], CodePeriode=ins["CodePeriode"],
            CodeFiliere=ins["_filiere"], CodeSemestre=ins["_semestre"], Historique=cl,
            NbModulesAttendus=len(ps), NbModulesNoteFinale=len(ok_nf), CoefficientTotalAttendu=den,
            SommeNotesPonderees=num if eligible else None, SommeCoefficients=den_ok if eligible else None,
            MoyenneSemestre=moyenne, DecisionHistorique=decision, CibleEligible=eligible,
            MoyenneCC=wavg("NoteCC"), MoyenneTP=wavg("NoteTP"),
            NbModulesCC=sum(p["NoteCC"] is not None for p in ps), NbModulesTP=sum(p["NoteTP"] is not None for p in ps),
            NbModulesExamen=sum(p["NoteExamen"] is not None for p in ps),
            NbModulesAssiduite=sum(p["NbSeances"] is not None and p["NbAbsences"] is not None for p in ps),
            TauxAbsence=(Decimal(absn) / Decimal(seances)) if seances else None,
            Raisons="; ".join(reasons)))

    # ---- Effectifs
    kept = {
        "Filieres": len(filieres), "Etudiants": len(etudiants), "Modules": len(modules),
        "Periodes": len(periodes), "Inscriptions": len(inscriptions), "Notes_CC_TP": len(notes),
        "Assiduite": len(assid), "Examens_Finaux": len(exams)}
    return dict(registry=reg, raw_count=raw_count, kept=kept, rejected=rejected, nulled=nulled_cells,
                flagged={k: len(v) for k, v in flagged_rows.items()}, perf=perf, results=results,
                dims=dict(filieres=filieres, etudiants=etudiants, modules=modules, periodes=periodes),
                inscriptions=inscriptions)


def dw_counts(sim: dict) -> dict:
    d = sim["dims"]
    return {
        "dw.DimFiliere": len(d["filieres"]), "dw.DimEtudiant": len(d["etudiants"]),
        "dw.DimModule": len(d["modules"]), "dw.DimPeriode": len(d["periodes"]),
        "dw.FactPerformanceModule": len(sim["perf"]), "dw.FactResultatSemestre": len(sim["results"]),
        "dw.FactPrediction": 0}


# --------------------------------------------------------------------------
# Profilage
# --------------------------------------------------------------------------
def profile_columns(S_all: dict, registry: Registry) -> list[dict]:
    anomalies = collections.Counter((a["Source"], a["Column"]) for a in registry.items
                                    if a["RuleCode"] not in ("DUP_EXACT", "DUP_KEY", "DUP_KEY_NATURELLE", "LIGNE_ATTENDUE_ABSENTE"))
    out = []
    for name in ORDER:
        info, spec = S_all[name], SOURCES[name]
        rows = info["rows"]
        for c in info["header"]:
            vals = [r.get(c) for r in rows]
            types = collections.Counter(type(v).__name__ for v in vals)
            nn = [v for v in vals if not is_blank(v)]
            distinct = len(set(map(str, nn)))
            nums = [to_decimal(v)[0] for v in nn]
            nums = [float(x) for x in nums if x is not None]
            mn = mx = mean = std = q1 = med = q3 = None
            if nums and len(nums) >= 0.5 * max(len(nn), 1):
                nums_sorted = sorted(nums)
                mn, mx = nums_sorted[0], nums_sorted[-1]
                mean = statistics.fmean(nums)
                std = statistics.pstdev(nums) if len(nums) > 1 else 0.0
                qs = statistics.quantiles(nums, n=4) if len(nums) > 1 else [mn] * 3
                q1, med, q3 = qs
            ldef = spec["cols"].get(c, ("?", "", ""))
            out.append(dict(
                Source=name, Colonne=c, TypeLogique=ldef[0], Description=ldef[1], CibleDW=ldef[2],
                TypesPhysiques=", ".join(f"{k}:{v}" for k, v in types.most_common()),
                Lignes=len(vals), Nulls=len(vals) - len(nn), Distincts=distinct,
                Min=mn, Q1=q1, Mediane=med, Moyenne=mean, Q3=q3, Max=mx, EcartType=std,
                CleMetier="oui" if c in spec["bk"] else ("naturelle" if any(c in a for a in spec["alt"]) else ""),
                ValeursInvalides=anomalies.get((name, c), 0)))
    return out


def relations_report(S: dict) -> list[dict]:
    out = []
    for child, ccol, parent, pcol in RELATIONS:
        pvals = {norm_cell(r.get(pcol)) for r in S[parent] if not is_blank(r.get(pcol))}
        orph = [r for r in S[child] if not is_blank(r.get(ccol)) and norm_cell(r.get(ccol)) not in pvals]
        out.append(dict(Enfant=child, ColonneEnfant=ccol, Parent=parent, ColonneParent=pcol,
                        LignesEnfant=len(S[child]), LignesOrphelines=len(orph),
                        ValeursOrphelines=len({norm_cell(r[ccol]) for r in orph}),
                        Exemples=", ".join(sorted({str(norm_cell(r[ccol])) for r in orph})[:5])))
    return out


def duplicates_report(S: dict, sim: dict) -> list[dict]:
    out = []
    reg = sim["registry"].items
    for name in ORDER:
        c = collections.Counter(a["RuleCode"] for a in reg if a["Source"] == name and a["RuleCode"].startswith("DUP"))
        out.append(dict(Source=name, Lignes=len(S[name]), DoublonsExacts=c["DUP_EXACT"],
                        DoublonsCleMetier=c["DUP_KEY"], DoublonsCleNaturelle=c["DUP_KEY_NATURELLE"]))
    return out


def coherence_report(S: dict, sim: dict) -> dict:
    """Coherence filieres / modules / semestres et couverture des modules attendus."""
    d = sim["dims"]
    plan = collections.Counter((m["CodeFiliere"], m["CodeSemestre"]) for m in d["modules"].values())
    plan_rows = [dict(CodeFiliere=k[0], CodeSemestre=k[1], NbModules=v,
                      CoefficientTotal=sum(m["_coef"] for m in d["modules"].values()
                                           if (m["CodeFiliere"], m["CodeSemestre"]) == k))
                 for k, v in sorted(plan.items())]
    perf = sim["perf"]
    cover = collections.Counter()
    for p in perf:
        cover["lignes_fait_attendues"] += 1
        cover["avec_note_source"] += p["IDNote"] is not None
        cover["avec_assiduite_source"] += p["IDAssiduite"] is not None
        if p["Cloturee"]:
            cover["avec_examen_source (periodes cloturees)"] += p["IDExamen"] is not None
            cover["lignes_cloturees"] += 1
    cover_rows = [dict(Indicateur=k, Valeur=v) for k, v in cover.items()]
    # inscriptions par periode et filiere
    ip = collections.Counter((i["CodePeriode"], i["_filiere"]) for i in sim["inscriptions"].values())
    ip_rows = [dict(CodePeriode=k[0], CodeFiliere=k[1], Inscriptions=v) for k, v in sorted(ip.items())]
    # modules rejetes en raison de MODULE_NON_ATTENDU
    mismatch = collections.Counter(a["RuleCode"] for a in sim["registry"].items if a["RuleCode"] in ("MODULE_NON_ATTENDU",))
    return dict(plan=plan_rows, couverture=cover_rows, inscriptions=ip_rows,
                module_non_attendu=mismatch.get("MODULE_NON_ATTENDU", 0))


def before_after(S_all: dict, sim: dict) -> list[dict]:
    reg = sim["registry"].items
    dw_map = {"Filieres": "dw.DimFiliere", "Etudiants": "dw.DimEtudiant", "Modules": "dw.DimModule",
              "Periodes": "dw.DimPeriode", "Inscriptions": "dw.FactResultatSemestre",
              "Notes_CC_TP": "dw.FactPerformanceModule (note)", "Assiduite": "dw.FactPerformanceModule (assiduite)",
              "Examens_Finaux": "dw.FactPerformanceModule (examen)"}
    rows = []
    for n in ORDER:
        rej = sim["rejected"][n]
        ref = sum(v for k, v in rej.items() if k.startswith("REF_") or k == "MODULE_NON_ATTENDU")
        dupx = rej["DUP_EXACT"]
        dupk = rej["DUP_KEY"] + rej["DUP_KEY_NATURELLE"]
        other = sum(rej.values()) - ref - dupx - dupk
        rows.append(dict(
            Source=n, StagingCible=f"stg.{n}", CibleDW=dw_map[n],
            LignesBrutes=sim["raw_count"][n], RejetsDoublonsExacts=dupx, RejetsDoublonsCle=dupk,
            RejetsReferences=ref, RejetsAutres=other, LignesConserveesSimulees=sim["kept"][n],
            ControleArithmetique="OK" if sim["raw_count"][n] - sum(rej.values()) == sim["kept"][n] else "ECART",
            CellulesMisesANull=sum(v for k, v in sim["nulled"].items() if k.startswith(n + ".")),
            LignesAvecIndicateurQualite=sim["flagged"].get(n, 0),
            ValeurPentahoReelle="NON EXECUTE", EcartSimuleVsReel="n/a"))
    return rows


# --------------------------------------------------------------------------
# Ecriture des livrables
# --------------------------------------------------------------------------
def df_to_sheet(writer, name, rows, cols=None):
    import pandas as pd
    df = pd.DataFrame(rows)
    if cols:
        df = df[cols]
    df.to_excel(writer, sheet_name=name[:31], index=False)
    ws = writer.sheets[name[:31]]
    from openpyxl.styles import Font, PatternFill
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
    for i, col in enumerate(df.columns, start=1):
        width = max([len(str(col))] + [len(str(x)) for x in df[col].head(200)]) + 2
        ws.column_dimensions[ws.cell(1, i).column_letter].width = min(width, 70)
    ws.freeze_panes = "A2"


def fnum(x):
    if isinstance(x, Decimal):
        return float(x)
    return x


def write_registry_csv(path: Path, items: list[dict]):
    cols = ["AnomalyID", "Source", "SourceFile", "ExcelRow", "BusinessKey", "Column", "RawValue", "RawType",
            "RuleCode", "Severity", "Action", "Description"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter=";")
        w.writeheader()
        for i, a in enumerate(items, start=1):
            w.writerow({"AnomalyID": i, **a})


def write_rules_md(path: Path, sim: dict):
    cnt = collections.Counter(a["RuleCode"] for a in sim["registry"].items)
    lines = ["# Regles qualite CampusPulse", "",
             "Fichier genere par `01_Analyse/audit_sources.py` a partir du catalogue `RULES`. "
             "Ne pas editer a la main.", "",
             "## Principes", "",
             "1. Les fichiers Excel ne sont jamais modifies. Toute correction est appliquee par Pentaho entre staging et DW.",
             "2. Cinq types d'action: **CORRIGER** (deterministe, sans perte), **REJETER_LIGNE** (ligne tracee dans `etl.RejectLog`), "
             "**METTRE_A_NULL** (mesure invalide, ligne conservee, valeur brute tracee), "
             "**CONSERVER_AVEC_INDICATEUR** (colonne qualite), **EXCLURE_APPRENTISSAGE** (cible non calculable).",
             "3. Imputation: interdite dans le DW. Reservee au pipeline ML (variables explicatives uniquement, jamais les cibles).",
             "4. ABS n'est jamais transforme en 0.",
             "5. La moyenne semestrielle n'est calculee que si tous les modules attendus ont une note finale valide "
             "(CC, TP et examen valides). Sinon `MoyenneSemestre` et `DecisionHistorique` restent NULL.",
             "6. Les inscriptions S5 valides sont conservees meme si des variables explicatives manquent. "
             "Aucune decision historique n'est attribuee a S5.",
             "", "## Catalogue des regles", "",
             "| Code | Severite | Action | Description | Justification | Occurrences (simulation) |",
             "|---|---|---|---|---|---|"]
    for code, (sev, act, desc, just) in RULES.items():
        lines.append(f"| `{code}` | {sev} | {act} | {desc} | {just} | {cnt.get(code, 0)} |")
    lines += ["", "## Formules obligatoires", "",
              "- `NoteFinaleModule = 0.30*NoteCC + 0.20*NoteTP + 0.50*NoteExamen` (aucun arrondi, periodes cloturees uniquement, "
              "les trois notes doivent etre valides).",
              "- `MoyenneSemestre = SUM(NoteFinaleModule*Coefficient) / SUM(Coefficient)`.",
              "- `Admis` si `SommeNotesPonderees >= 12 * SommeCoefficients` (comparaison exacte, equivalent a moyenne >= 12 sans arrondi), sinon `Non admis`.",
              "- Eligibilite de la cible: `CibleEligible = 1` si periode cloturee et tous les modules attendus ont une note finale.",
              "", "## Decisions a faire valider", "",
              "1. ABS en TP ou examen: traite comme valeur manquante (NULL) et non comme 0; la moyenne devient non calculable. "
              "Alternative pedagogique possible: ABS = 0, non retenue sans accord.",
              "2. Moyenne partielle (modules disponibles seulement): non retenue, cible non fiable.",
              "3. Note hors bareme: NULL, sans ecretage a 20.",
              "4. Doublon exact: premiere occurrence conservee. Doublon sur cle avec contenu different: premiere occurrence conservee et rejets traces.",
              "5. Lignes de fait creees pour chaque inscription x module attendu, meme sans ligne source (mesures NULL, qualite `LIGNE_ABSENTE`).",
              ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main(out_dir: Path = OUT_DIR, src_dir: Path = SRC_DIR) -> dict:
    import pandas as pd
    out_dir.mkdir(exist_ok=True)
    hashes_before = {n: sha256_file(src_dir / s["file"]) for n, s in SOURCES.items()}
    S_all = load_all(src_dir)
    S = {n: S_all[n]["rows"] for n in ORDER}
    sim = simulate(S)
    reg = sim["registry"]

    # --- inventaire + controle de comptage independant
    inv = []
    for n in ORDER:
        info = S_all[n]
        xml = xml_row_count(info["path"])
        inv.append(dict(
            Source=n, Fichier=SOURCES[n]["file"], Feuille=info["sheet"], NbFeuilles=len(info["sheets"]),
            LignesDonnees=len(info["rows"]), Colonnes=len(info["header"]),
            LignesDonneesXML=xml["xml_data_rows"], DimensionXML=xml["dimension"],
            ComptageConcordant="oui" if xml["xml_data_rows"] == len(info["rows"]) else "NON",
            SHA256=hashes_before[n], Taille=(src_dir / SOURCES[n]["file"]).stat().st_size,
            Grain=SOURCES[n]["grain"], CleMetier=",".join(SOURCES[n]["bk"]),
            CleNaturelle=" ; ".join(",".join(a) for a in SOURCES[n]["alt"]), Origine=SOURCES[n]["origin"]))

    cols = profile_columns(S_all, reg)
    rels = relations_report(S)
    dups = duplicates_report(S, sim)
    coh = coherence_report(S, sim)
    ba = before_after(S_all, sim)
    dwc = dw_counts(sim)

    by_rule = collections.Counter((a["Source"], a["RuleCode"], a["Action"]) for a in reg.items)
    rule_rows = [dict(Source=k[0], RuleCode=k[1], Action=k[2], Occurrences=v) for k, v in sorted(by_rule.items())]

    # completude par periode
    comp = collections.defaultdict(lambda: collections.Counter())
    for r in sim["results"]:
        c = comp[r["CodePeriode"]]
        c["Inscriptions"] += 1
        c["Historiques"] += r["Historique"]
        c["CibleEligible"] += r["CibleEligible"]
        c["Admis"] += r["DecisionHistorique"] == "Admis"
        c["NonAdmis"] += r["DecisionHistorique"] == "Non admis"
        c["NonCalculable"] += (r["Historique"] and not r["CibleEligible"])
        c["S5_ou_en_cours_sans_decision"] += (not r["Historique"])
    comp_rows = [dict(CodePeriode=k, **dict(v)) for k, v in sorted(comp.items())]

    # statistiques descriptives des notes finales simulees
    nf = [float(p["NoteFinaleModule"]) for p in sim["perf"] if p["NoteFinaleModule"] is not None]
    mo = [float(r["MoyenneSemestre"]) for r in sim["results"] if r["MoyenneSemestre"] is not None]

    def desc(x):
        q = statistics.quantiles(x, n=4)
        return dict(N=len(x), Min=min(x), Q1=q[0], Mediane=q[1], Moyenne=statistics.fmean(x), Q3=q[2], Max=max(x),
                    EcartType=statistics.pstdev(x))
    sd = [dict(Mesure="NoteFinaleModule (simulee)", **desc(nf)), dict(Mesure="MoyenneSemestre (simulee)", **desc(mo))]

    # ---- Fichiers
    write_registry_csv(out_dir / "registre_anomalies.csv", reg.items)
    write_rules_md(out_dir / "regles_qualite.md", sim)

    with pd.ExcelWriter(out_dir / "dictionnaire_donnees.xlsx", engine="openpyxl") as w:
        df_to_sheet(w, "Sources", inv)
        df_to_sheet(w, "Colonnes", [{k: fnum(v) for k, v in c.items()} for c in cols])
        df_to_sheet(w, "Relations", rels)
        df_to_sheet(w, "Regles_Qualite", [dict(Code=k, Severite=v[0], Action=v[1], Description=v[2], Justification=v[3])
                                          for k, v in RULES.items()])

    with pd.ExcelWriter(out_dir / "audit_qualite.xlsx", engine="openpyxl") as w:
        df_to_sheet(w, "Avant_Apres", ba)
        df_to_sheet(w, "Effectifs_DW_Simules", [dict(Table=k, EffectifSimule=v, EffectifPentahoReel="NON EXECUTE") for k, v in dwc.items()])
        df_to_sheet(w, "Anomalies_par_regle", rule_rows)
        df_to_sheet(w, "Doublons", dups)
        df_to_sheet(w, "Integrite_Referentielle", rels)
        df_to_sheet(w, "Stats_Descriptives", [{k: fnum(v) for k, v in c.items() if k in (
            "Source", "Colonne", "Lignes", "Nulls", "Distincts", "Min", "Q1", "Mediane", "Moyenne", "Q3", "Max", "EcartType",
            "TypesPhysiques", "ValeursInvalides")} for c in cols])
        df_to_sheet(w, "Notes_Simulees", sd)
        df_to_sheet(w, "Completude_Resultats", comp_rows)
        df_to_sheet(w, "Plan_Etudes", coh["plan"])
        df_to_sheet(w, "Couverture", coh["couverture"])
        df_to_sheet(w, "Inscriptions_Periode", coh["inscriptions"])

    summary = dict(
        generated_at=dt.datetime.now().isoformat(timespec="seconds"),
        sources=[{k: v for k, v in i.items() if k in ("Source", "Fichier", "Feuille", "LignesDonnees", "Colonnes",
                                                      "LignesDonneesXML", "ComptageConcordant", "SHA256")} for i in inv],
        raw_counts=sim["raw_count"], simulated_kept=sim["kept"],
        rejected={n: dict(v) for n, v in sim["rejected"].items()},
        nulled_cells=dict(sim["nulled"]), rows_flagged=sim["flagged"],
        anomalies_total=len(reg.items),
        anomalies_by_rule=dict(collections.Counter(a["RuleCode"] for a in reg.items)),
        dw_expected_counts=dwc,
        results_by_period={r["CodePeriode"]: {k: v for k, v in r.items() if k != "CodePeriode"} for r in comp_rows},
        referential_integrity=rels, exact_duplicates_total=sum(d["DoublonsExacts"] for d in dups),
        pentaho_actual=None,
        note="Valeurs simulees en memoire. Les effectifs reels Pentaho restent a renseigner apres execution.")
    (out_dir / "audit_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str), encoding="utf-8")

    write_report(out_dir / "rapport_audit.md", inv, rels, dups, ba, dwc, rule_rows, comp_rows, coh, sd, sim)

    hashes_after = {n: sha256_file(src_dir / s["file"]) for n, s in SOURCES.items()}
    if hashes_after != hashes_before:
        raise RuntimeError("Fichiers sources modifies pendant l'audit !")
    return summary


def md_table(rows: list[dict], cols=None) -> str:
    if not rows:
        return "(vide)"
    cols = cols or list(rows[0])
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join("" if r.get(c) is None else (f"{r[c]:.3f}" if isinstance(r[c], float) else str(r[c])) for c in cols) + " |")
    return "\n".join(out)


def write_report(path, inv, rels, dups, ba, dwc, rule_rows, comp_rows, coh, sd, sim):
    reg = sim["registry"].items
    cnt = collections.Counter(a["RuleCode"] for a in reg)
    n_dup = sum(d["DoublonsExacts"] for d in dups)
    L = ["# Rapport d'audit des sources CampusPulse", "",
         "Genere par `01_Analyse/audit_sources.py` (reproductible, lecture seule des classeurs). "
         "Les valeurs ci-dessous sont calculees, pas saisies.", "",
         "## 1. Inventaire", "",
         md_table(inv, ["Source", "Fichier", "Feuille", "LignesDonnees", "Colonnes", "LignesDonneesXML", "ComptageConcordant", "Grain", "CleMetier"]),
         "", "Empreintes SHA-256: voir `audit_summary.json` et `dictionnaire_donnees.xlsx`.", "",
         "## 2. Doublons", "", md_table(dups), "",
         f"Total de doublons exacts: **{n_dup}**.", "",
         "## 3. Integrite referentielle (donnees brutes)", "", md_table(rels), "",
         "## 4. Anomalies par regle (simulation)", "", md_table(rule_rows), "",
         "## 5. Coherence filieres / modules / semestres", "",
         "Plan d'etudes retenu (modules valides par filiere et semestre):", "", md_table(coh["plan"]), "",
         f"Lignes rejetees pour `MODULE_NON_ATTENDU` (module hors filiere de l'etudiant ou hors semestre): {coh['module_non_attendu']}.", "",
         "Couverture des lignes attendues (inscription x module):", "", md_table(coh["couverture"]), "",
         "## 6. Tableau avant/apres", "",
         "La colonne `ValeurPentahoReelle` reste a renseigner apres execution de Pentaho. "
         "Toutes les autres colonnes sont issues de la simulation en memoire.", "", md_table(ba), "",
         "Effectifs DW attendus:", "", md_table([dict(Table=k, EffectifSimule=v, PentahoReel="NON EXECUTE") for k, v in dwc.items()]), "",
         "## 7. Resultats semestriels simules", "", md_table(comp_rows), "",
         md_table(sd), "",
         "## 8. Lecture des resultats", "",
         f"- Doublons exacts: {n_dup}, tous rejetes (premiere occurrence conservee).",
         f"- Inscriptions rejetees pour etudiant inconnu: {cnt.get('REF_ETUDIANT_INCONNU', 0)}.",
         f"- Lignes de notes/assiduite/examens rejetees en cascade ou pour inscription inconnue: "
         f"{cnt.get('REF_INSCRIPTION_REJETEE', 0) + cnt.get('REF_INSCRIPTION_INCONNUE', 0)}.",
         f"- Notes ABS: {cnt.get('NOTE_ABS', 0)}; notes manquantes: {cnt.get('NOTE_MANQUANTE', 0)}; "
         f"notes hors bareme: {cnt.get('NOTE_HORS_BAREME', 0)}.",
         f"- Assiduite: absences negatives {cnt.get('ABSENCES_NEGATIVES', 0)}, absences superieures aux seances "
         f"{cnt.get('ABSENCES_SUP_SEANCES', 0)}, absences manquantes {cnt.get('ABSENCES_MANQUANTES', 0)}, seances invalides {cnt.get('SEANCES_INVALIDE', 0)}.",
         f"- Examens sur semestre en cours: {cnt.get('EXAMEN_SEMESTRE_EN_COURS', 0)}.",
         f"- Inscriptions datees avant l'entree de l'etudiant (signalement): {cnt.get('DATE_AVANT_ENTREE', 0)}.",
         f"- Lignes attendues absentes des sources: {cnt.get('LIGNE_ATTENDUE_ABSENTE', 0)}.",
         f"- Resultats historiques non calculables (exclus de l'apprentissage): {cnt.get('CIBLE_NON_CALCULABLE', 0)}.",
         "", "Le registre detaille (source, ligne Excel, cle, colonne, valeur brute, regle, action) est dans `registre_anomalies.csv`.", ""]
    path.write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    s = main()
    print(json.dumps({k: s[k] for k in ("raw_counts", "simulated_kept", "anomalies_by_rule", "dw_expected_counts")},
                     indent=1, ensure_ascii=False))
