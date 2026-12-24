"""Genere les transformations (.ktr) et jobs (.kjb) Pentaho de la chaine DW CampusPulse.

Les regles et leurs libelles viennent de 01_Analyse/audit_sources.py (RULES, SOURCES) afin que
etl.RejectLog utilise exactement les memes codes que le registre d'anomalies de l'audit.
Execution:  .venv\\Scripts\\python.exe 03_Pentaho_ETL\\tools\\generate_dw_etl.py
"""
from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "01_Analyse"))

import audit_sources as A  # noqa: E402
from kettle_xml import Job, Trans, cond_eq, cond_fields, cond_ne, cond_null, e  # noqa: E402

TR_DIR = ROOT / "03_Pentaho_ETL" / "transformations"
JOB_DIR = ROOT / "03_Pentaho_ETL" / "jobs"
RULES, SOURCES = A.RULES, A.SOURCES

WORK = "${WORK_DIR}/lot_${DW_BATCH_ID}_"
P_STG = ("STG_BATCH_ID", "0", "BatchID du staging complet valide (P3.2) a lire")
P_DW = ("DW_BATCH_ID", "0", "BatchID du lot DW RUNNING")
P_WORK = ("WORK_DIR", "${Internal.Transformation.Filename.Directory}/../work", "Dossier des fichiers intermediaires")
STD = [P_STG, P_DW, P_WORK]

BLUE, GREEN, RED, GREY = (220, 235, 255), (225, 245, 225), (255, 228, 225), (240, 240, 240)

# ------------------------------------------------------------------ Java helpers


def blank(f):
    return f"({f} == null || {f}.trim().length() == 0)"


NUM_RE = r'"-?[0-9]+(\\.[0-9]+)?"'
DATE_RE = r'"(19|20)[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"'


def isnum(f):
    return f"(!{blank(f)} && {f}.trim().matches({NUM_RE}))"


def bd(f):
    return f"new java.math.BigDecimal({f}.trim())"


def isint(f):
    return f"({isnum(f)} && {bd(f)}.stripTrailingZeros().scale() <= 0)"


def isdate(f):
    return f"({f}.trim().matches({DATE_RE}))"


def s(x):
    return '"' + x.replace("\\", "\\\\").replace('"', '\\"') + '"'


def nz(f):
    return f'({f} == null ? "" : String.valueOf({f}))'


def concat_list(items):
    """items: [(condition java, libelle)] -> expression renvoyant la liste 'a,b' ou null."""
    parts = " + ".join(f'({c} ? "{lab}," : "")' for c, lab in items)
    return f'(({parts}).length() == 0 ? null : ({parts}).substring(0, ({parts}).length() - 1))'


def chain_map(field, mapping, default="null"):
    expr = default
    for k, v in reversed(list(mapping.items())):
        expr = f'("{k}".equals({field}) ? {s(v)} : {expr})'
    return expr


# ------------------------------------------------------------------ reject log helpers
REJ_COLS = ["BatchID", "SourceName", "SourceFile", "SourceRowNumber", "BusinessKey", "ColumnName", "RawValue",
            "RuleCode", "Action", "Description"]


def trunc(expr, n):
    return f"({expr} == null ? null : ({expr}).length() > {n} ? ({expr}).substring(0, {n}) : ({expr}))"


class Q(Trans):
    """Transformation avec un ecrivain unique etl.RejectLog."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.writer = None
        self.nrej = 0

    def rejectlog_writer(self, col, row):
        self.writer = self.table_output("Écrire etl.RejectLog", "etl", "RejectLog", [(c, c) for c in REJ_COLS], col, row)
        return self.writer

    def reject(self, label, src_name, rule, column, raw, bk, col, row, rownum="SourceRowNumber", file="SourceFile",
               rules=None, extra=None):
        """Construit une branche de journalisation. rule: expression Java (code de regle);
        rules: codes possibles (pour action et description)."""
        self.nrej += 1
        rules = rules or [rule.strip('"')]
        act = chain_map("R_RuleCode", {r: RULES[r][1] for r in rules})
        desc = chain_map("R_RuleCode", {r: RULES[r][2] for r in rules})
        if extra:
            desc = f'{desc} + ({extra} == null ? "" : " [" + {extra} + "]")'
        a = self.udje(f"Préparer rejet {label}", [
            ("R_BatchID", "DwBatchID", "Integer"),
            ("R_SourceName", s(src_name), "String"),
            ("R_SourceFile", file if file != "null" else "(String) null", "String"),
            ("R_SourceRowNumber", rownum if rownum != "null" else "(Long) null", "Integer"),
            ("R_RuleCode", rule, "String"),
            ("R_BusinessKey", trunc(bk, 100), "String"),
            ("R_ColumnName", trunc(column, 60), "String"),
            ("R_RawValue", trunc(raw, 500), "String"),
            ("R_Action", act, "String"),
            ("R_Description", trunc(desc, 500), "String"),
        ], col, row)
        b = self.select(f"Format RejectLog {label}", [("R_" + c, c) for c in REJ_COLS], col + 1, row)
        self.hop(a, b)
        self.hop(b, self.writer)
        return a


def bk_expr(src):
    cols = SOURCES[src]["bk"]
    return " + \"|\" + ".join(nz(c) for c in cols)


def staging_sql(src, cols):
    raw = ", ".join(f"[{c}], [{c}] AS [{c}_Brut]" for c in cols)
    return (f"\nSELECT SourceFile, SourceRowNumber, {raw}\nFROM stg.[{src}]\n"
            "WHERE BatchID = ${STG_BATCH_ID}\nORDER BY SourceRowNumber\n")


def qual_common(t, src, row0=1):
    """Lecture staging, trim, champs obligatoires, doublons. Retourne le dernier pas conserve et la colonne."""
    spec = SOURCES[src]
    cols = list(spec["cols"])
    t.rejectlog_writer(13, 6)
    c = 0
    ti = t.table_input(f"Lire stg.{src} (lot staging)", staging_sql(src, cols), c, row0)
    gv = t.get_vars("Paramètres du lot DW", [("DwBatchID", "${DW_BATCH_ID}", "Integer")], c + 1, row0)
    sp = t.udje("Détecter espaces parasites", [
        ("Espaces", concat_list([(f"({x} != null && !{x}.equals({x}.trim()))", x) for x in cols]), "String")],
        c + 2, row0, copy=True)
    tr = t.trim("Supprimer espaces (TRIM)", cols, c + 3, row0)
    t.chain(ti, gv, sp, tr)
    f_sp = t.filter("Espaces détectés ?", cond_null("Espaces", negate=True), "Préparer rejet espaces", None, c + 2, row0 + 2)
    t.hop(sp, f_sp)
    t.reject("espaces", src, '"ESPACES_PARASITES"', "Espaces", "Espaces", bk_expr(src), c + 2, row0 + 3)
    # obligatoires
    ob = t.udje("Contrôler champs obligatoires", [
        ("Manquants", concat_list([(blank(x), x) for x in spec["required"]]), "String")], c + 4, row0)
    t.hop(tr, ob)
    f_ob = t.filter("Champs obligatoires présents ?", cond_null("Manquants"), "Trier doublons exacts",
                    "Préparer rejet obligatoire", c + 5, row0)
    t.hop(ob, f_ob)
    t.reject("obligatoire", src, '"CHAMP_OBLIGATOIRE_NULL"', "Manquants", "(String) null", bk_expr(src), c + 5, row0 + 3)
    # doublons exacts
    so = t.sort("Trier doublons exacts", cols + ["SourceRowNumber"], c + 6, row0)
    gb = t.group_by("Repérer 1re occurrence exacte", cols, [("PremiereExacte", "SourceRowNumber", "MIN", "")], c + 7, row0,
                    all_rows=True)
    t.hop(f_ob, so)
    t.hop(so, gb)
    nxt_bk = "Trier doublons clé métier"
    f_dx = t.filter("Doublon exact ?", cond_fields("SourceRowNumber", "=", "PremiereExacte"), nxt_bk,
                    "Préparer rejet doublon exact", c + 8, row0)
    t.hop(gb, f_dx)
    t.reject("doublon exact", src, '"DUP_EXACT"', '"*"', '"identique a la ligne " + PremiereExacte', bk_expr(src),
             c + 8, row0 + 3)
    # doublons de cle metier
    bk = spec["bk"]
    so2 = t.sort(nxt_bk, bk + ["SourceRowNumber"], c + 9, row0)
    gb2 = t.group_by("Repérer 1re occurrence clé", bk, [("PremiereCle", "SourceRowNumber", "MIN", "")], c + 10, row0,
                     all_rows=True)
    t.hop(f_dx, so2)
    t.hop(so2, gb2)
    alt = spec["alt"][0] if spec["alt"] else None
    nxt = "Trier doublons clé naturelle" if alt else "Lignes dédoublonnées"
    f_dk = t.filter("Doublon de clé métier ?", cond_fields("SourceRowNumber", "=", "PremiereCle"), nxt,
                    "Préparer rejet doublon clé", c + 11, row0)
    t.hop(gb2, f_dk)
    t.reject("doublon clé", src, '"DUP_KEY"', s(",".join(bk)), '"cle deja vue ligne " + PremiereCle', bk_expr(src),
             c + 11, row0 + 3)
    last = f_dk
    if alt:
        so3 = t.sort(nxt, alt + ["SourceRowNumber"], c + 12, row0)
        gb3 = t.group_by("Repérer 1re occurrence naturelle", alt, [("PremiereNat", "SourceRowNumber", "MIN", "")],
                         c + 13, row0, all_rows=True)
        t.hop(f_dk, so3)
        t.hop(so3, gb3)
        f_dn = t.filter("Doublon de clé naturelle ?", cond_fields("SourceRowNumber", "=", "PremiereNat"),
                        "Lignes dédoublonnées", "Préparer rejet doublon naturel", c + 14, row0)
        t.hop(gb3, f_dn)
        akey = " + \"|\" + ".join(nz(x) for x in alt)
        t.reject("doublon naturel", src, '"DUP_KEY_NATURELLE"', s(",".join(alt)),
                 f'{akey} + " deja vue ligne " + PremiereNat', bk_expr(src), c + 14, row0 + 3)
        last = f_dn
    d = t.dummy("Lignes dédoublonnées", 0, row0 + 6)
    t.hop(last, d)
    t.note(f"Nettoyage de {src} (lot staging ${{STG_BATCH_ID}}, journal du lot DW ${{DW_BATCH_ID}}). "
           "Ordre des règles identique à l'audit : TRIM (ESPACES_PARASITES), champs obligatoires, doublon exact "
           "(1re occurrence = plus petit SourceRowNumber conservée), doublon de clé métier"
           + (", doublon de clé naturelle" if alt else "") + ". Les lignes brutes restent intactes dans stg.",
           0, 0, 900, 45, BLUE)
    t.note("Chaque rejet ou indicateur est tracé dans etl.RejectLog : BatchID, source, ligne Excel, clé métier, "
           "colonne, valeur brute, règle, action (décision) et motif.", 2, row0 + 4.6, 700, 40, RED)
    return d


def ref_lookup_inputs(t, items, row):
    """items: [(nom pas, fichier)] lectures des referentiels nettoyes."""
    out = []
    for i, (n, f) in enumerate(items):
        out.append(t.cube_in(n, WORK + f, 1 + 2 * i, row))
    return out


def flag_branches(t, src, start, flags, col, row, rownum="SourceRowNumber"):
    """flags: [(champ code regle, colonne expr, brut expr, regles possibles)] -> branches d'indicateurs."""
    names = []
    for i, (field, column, raw, rules) in enumerate(flags):
        lab = f"{field}"
        f = t.filter(f"Indicateur {lab} ?", cond_null(field, negate=True), f"Préparer rejet {lab}", None,
                     col + 2 * i, row)
        t.hop(start, f)
        t.reject(lab, src, field, column, raw, bk_expr(src), col + 2 * i, row + 1, rownum=rownum, rules=rules)
        names.append(f)
    return names


# =================================================================== QUAL referentiels
def tr_qual_filieres():
    t = Q("TR_21_QUAL_Filieres", "Nettoyage et validation des filieres (stg -> fichier de travail + etl.RejectLog).", STD)
    d = qual_common(t, "Filieres")
    opt = [c for c in SOURCES["Filieres"]["cols"] if c not in SOURCES["Filieres"]["required"]]
    u = t.udje("Contrôler attributs facultatifs", [
        ("F_Attribut", concat_list([(blank(c), c) for c in opt]) if opt else "(String) null", "String")], 1, 7, copy=True)
    t.hop(d, u)
    out = t.select("Colonnes filières nettoyées", [("CodeFiliere", None), ("NomFiliere", None), ("Departement", None)], 2, 7)
    w = t.cube_out("Écrire filières nettoyées", WORK + "filieres.ser", 3, 7)
    t.chain(u, out, w)
    f = t.filter("Attribut manquant ?", cond_null("F_Attribut", negate=True), "Préparer rejet attribut", None, 4, 7)
    t.hop(u, f)
    t.reject("attribut", "Filieres", '"ATTRIBUT_MANQUANT"', "F_Attribut", "(String) null", bk_expr("Filieres"), 4, 8)
    return t


def tr_qual_periodes():
    t = Q("TR_22_QUAL_Periodes", "Nettoyage et validation des periodes.", STD)
    d = qual_common(t, "Periodes")
    rej = t.udje("Valider dates et statut", [
        ("Rejet", f'(!{isdate("DateDebut")} || !{isdate("DateFin")} || DateDebut.compareTo(DateFin) > 0) ? '
                  '"PERIODE_DATES_INVALIDES" : (!"Cloturee".equals(Statut) && !"En_cours".equals(Statut)) ? '
                  '"STATUT_PERIODE_INVALIDE" : null', "String"),
        ("RejetColonne", '"PERIODE_DATES_INVALIDES".equals(Rejet) ? "DateDebut,DateFin" : "Statut"', "String"),
        ("RejetValeur", '"PERIODE_DATES_INVALIDES".equals(Rejet) ? DateDebut + ".." + DateFin : Statut', "String"),
    ], 1, 7)
    t.hop(d, rej)
    f = t.filter("Période valide ?", cond_null("Rejet"), "Contrôler cohérence période", "Préparer rejet période", 2, 7)
    t.hop(rej, f)
    t.reject("période", "Periodes", "Rejet", "RejetColonne", "RejetValeur", bk_expr("Periodes"), 2, 9,
             rules=["PERIODE_DATES_INVALIDES", "STATUT_PERIODE_INVALIDE"])
    coh = ('(AnneeUniversitaire.matches("[0-9]{4}-[0-9]{4}") && '
           'Integer.parseInt(AnneeUniversitaire.substring(5, 9)) == Integer.parseInt(AnneeUniversitaire.substring(0, 4)) + 1 && '
           'CodePeriode.equals("P" + AnneeUniversitaire.substring(2, 4) + AnneeUniversitaire.substring(7, 9) + CodeSemestre))')
    u = t.udje("Contrôler cohérence période", [
        ("F_Coherence", f'{coh} ? null : "PERIODE_INCOHERENTE"', "String"),
        ("IsCloturee", '"Cloturee".equals(Statut) ? Long.valueOf(1) : Long.valueOf(0)', "Integer")], 4, 7, copy=True)
    t.hop(f, u)
    out = t.select("Colonnes périodes nettoyées", [(c, None) for c in SOURCES["Periodes"]["cols"]] + [("IsCloturee", None)],
                   5, 7)
    w = t.cube_out("Écrire périodes nettoyées", WORK + "periodes.ser", 6, 7)
    t.chain(u, out, w)
    flag_branches(t, "Periodes", u, [("F_Coherence", '"CodePeriode"', "CodePeriode", ["PERIODE_INCOHERENTE"])], 7, 7)
    t.note("Règles spécifiques : dates ISO obligatoires et DateDebut <= DateFin, statut dans {Cloturee, En_cours}, "
           "cohérence code/année/semestre (indicateur). IsCloturee pilote examens et cibles.", 1, 6.35, 760, 40, GREEN)
    return t


def tr_qual_etudiants():
    t = Q("TR_23_QUAL_Etudiants", "Nettoyage et validation des etudiants.", STD)
    d = qual_common(t, "Etudiants")
    fil = t.cube_in("Lire filières nettoyées", WORK + "filieres.ser", 1, 8)
    lk = t.stream_lookup("Rechercher la filière", fil, [("CodeFiliere", "CodeFiliere")],
                         [("CodeFiliere", "RefFiliere", None, "String")], 1, 7)
    t.hop(d, lk)
    t.hop(fil, lk)
    f = t.filter("Filière connue ?", cond_null("RefFiliere", negate=True), "Contrôler date et attributs",
                 "Préparer rejet filière", 2, 7)
    t.hop(lk, f)
    t.reject("filière", "Etudiants", '"REF_FILIERE_INCONNUE"', '"CodeFiliere"', "CodeFiliere", bk_expr("Etudiants"), 2, 9)
    opt = [c for c in SOURCES["Etudiants"]["cols"] if c not in SOURCES["Etudiants"]["required"]]
    u = t.udje("Contrôler date et attributs", [
        ("F_Attribut", concat_list([(blank(c), c) for c in opt if c != "DateEntree"] + [(blank("DateEntree"), "DateEntree")]),
         "String"),
        ("F_Date", f'(!{blank("DateEntree")} && !{isdate("DateEntree")}) ? "DATE_INVALIDE" : null', "String"),
        ("DateEntreeISO", f'({blank("DateEntree")} || !{isdate("DateEntree")}) ? null : DateEntree', "String"),
    ], 4, 7, copy=True)
    t.hop(f, u)
    out = t.select("Colonnes étudiants nettoyées", [("CodeEtudiant", None), ("LibelleEtudiant", None), ("CodeFiliere", None),
                                                    ("Ville", None), ("TypeBac", None), ("DateEntreeISO", "DateEntree")], 5, 7)
    w = t.cube_out("Écrire étudiants nettoyés", WORK + "etudiants.ser", 6, 7)
    t.chain(u, out, w)
    flag_branches(t, "Etudiants", u, [
        ("F_Attribut", "F_Attribut", "(String) null", ["ATTRIBUT_MANQUANT"]),
        ("F_Date", '"DateEntree"', "DateEntree_Brut", ["DATE_INVALIDE"])], 7, 7)
    t.note("Référence : la filière doit exister dans les filières nettoyées (REF_FILIERE_INCONNUE = rejet). "
           "DateEntree invalide -> NULL + DATE_INVALIDE.", 1, 6.35, 700, 40, GREEN)
    return t


def tr_qual_modules():
    t = Q("TR_24_QUAL_Modules", "Nettoyage et validation des modules (plan d'etudes).", STD)
    d = qual_common(t, "Modules")
    fil = t.cube_in("Lire filières nettoyées", WORK + "filieres.ser", 1, 8)
    per = t.cube_in("Lire périodes nettoyées", WORK + "periodes.ser", 2, 8)
    lk = t.stream_lookup("Rechercher la filière", fil, [("CodeFiliere", "CodeFiliere")],
                         [("CodeFiliere", "RefFiliere", None, "String")], 1, 7)
    lk2 = t.stream_lookup("Rechercher le semestre", per, [("CodeSemestre", "CodeSemestre")],
                          [("CodeSemestre", "RefSemestre", None, "String")], 2, 7)
    t.chain(d, lk, lk2)
    t.hop(fil, lk)
    t.hop(per, lk2)
    coef_ok = f"({isint('Coefficient')} && {bd('Coefficient')}.signum() > 0)"
    r = t.udje("Valider références et coefficient", [
        ("Rejet", 'RefFiliere == null ? "REF_FILIERE_INCONNUE" : RefSemestre == null ? "REF_SEMESTRE_INCONNU" : '
                  f'!{coef_ok} ? "COEFFICIENT_INVALIDE" : null', "String"),
        ("RejetColonne", '"REF_FILIERE_INCONNUE".equals(Rejet) ? "CodeFiliere" : "REF_SEMESTRE_INCONNU".equals(Rejet) ? '
                         '"CodeSemestre" : "Coefficient"', "String"),
        ("RejetValeur", '"REF_FILIERE_INCONNUE".equals(Rejet) ? CodeFiliere : "REF_SEMESTRE_INCONNU".equals(Rejet) ? '
                        'CodeSemestre : Coefficient_Brut', "String"),
    ], 3, 7)
    t.hop(lk2, r)
    f = t.filter("Module valide ?", cond_null("Rejet"), "Typer coefficient et crédits", "Préparer rejet module", 4, 7)
    t.hop(r, f)
    t.reject("module", "Modules", "Rejet", "RejetColonne", "RejetValeur", bk_expr("Modules"), 4, 9,
             rules=["REF_FILIERE_INCONNUE", "REF_SEMESTRE_INCONNU", "COEFFICIENT_INVALIDE"])
    cred_ok = f"({isint('Credits')} && {bd('Credits')}.signum() > 0)"
    opt = [c for c in SOURCES["Modules"]["cols"] if c not in SOURCES["Modules"]["required"]]
    u = t.udje("Typer coefficient et crédits", [
        ("CoefficientVal", f"Long.valueOf({bd('Coefficient')}.longValue())", "Integer"),
        ("CreditsVal", f"{cred_ok} ? Long.valueOf({bd('Credits')}.longValue()) : null", "Integer"),
        ("F_Credits", f'{cred_ok} ? null : "CREDITS_INVALIDES"', "String"),
        ("F_Code", '(CodeModule.matches("M_.+_S[0-9]+_[0-9]+") && CodeModule.startsWith("M_" + CodeFiliere + "_" + CodeSemestre + "_")) '
                   '? null : "CODE_MODULE_INCOHERENT"', "String"),
        ("F_Attribut", concat_list([(blank(c), c) for c in opt]), "String"),
    ], 6, 7, copy=True)
    t.hop(f, u)
    out = t.select("Colonnes modules nettoyées", [("CodeModule", None), ("LibelleModule", None), ("CodeFiliere", None),
                                                  ("CodeSemestre", None), ("CoefficientVal", "Coefficient"),
                                                  ("CreditsVal", "Credits")], 7, 7)
    w = t.cube_out("Écrire modules nettoyés", WORK + "modules.ser", 8, 7)
    t.chain(u, out, w)
    flag_branches(t, "Modules", u, [
        ("F_Credits", '"Credits"', "Credits_Brut", ["CREDITS_INVALIDES"]),
        ("F_Code", '"CodeModule"', "CodeModule", ["CODE_MODULE_INCOHERENT"]),
        ("F_Attribut", "F_Attribut", "(String) null", ["ATTRIBUT_MANQUANT"])], 9, 7)
    t.note("Plan d'études : filière et semestre connus, coefficient entier > 0 (sinon rejet), crédits entiers > 0 "
           "(sinon NULL + CREDITS_INVALIDES), cohérence du code module (indicateur).", 1, 6.35, 760, 40, GREEN)
    return t


# =================================================================== QUAL transactionnel
def tr_qual_inscriptions():
    t = Q("TR_25_QUAL_Inscriptions", "Nettoyage et validation des inscriptions.", STD)
    d = qual_common(t, "Inscriptions")
    etu = t.cube_in("Lire étudiants nettoyés", WORK + "etudiants.ser", 1, 8)
    per = t.cube_in("Lire périodes nettoyées", WORK + "periodes.ser", 2, 8)
    lk = t.stream_lookup("Rechercher l'étudiant", etu, [("CodeEtudiant", "CodeEtudiant")],
                         [("CodeEtudiant", "RefEtudiant", None, "String"), ("CodeFiliere", "CodeFiliere", None, "String"),
                          ("DateEntree", "EtuDateEntree", None, "String")], 1, 7)
    lk2 = t.stream_lookup("Rechercher la période", per, [("CodePeriode", "CodePeriode")],
                          [("CodePeriode", "RefPeriode", None, "String"), ("CodeSemestre", "CodeSemestre", None, "String"),
                           ("DateDebut", "PerDebut", None, "String"), ("DateFin", "PerFin", None, "String"),
                           ("IsCloturee", "IsCloturee", None, "Integer")], 2, 7)
    t.chain(d, lk, lk2)
    t.hop(etu, lk)
    t.hop(per, lk2)
    r = t.udje("Valider étudiant et période", [
        ("Rejet", 'RefEtudiant == null ? "REF_ETUDIANT_INCONNU" : RefPeriode == null ? "REF_PERIODE_INCONNUE" : null', "String"),
        ("RejetColonne", '"REF_ETUDIANT_INCONNU".equals(Rejet) ? "CodeEtudiant" : "CodePeriode"', "String"),
        ("RejetValeur", '"REF_ETUDIANT_INCONNU".equals(Rejet) ? CodeEtudiant : CodePeriode', "String"),
    ], 3, 7, copy=True)
    t.hop(lk2, r)
    f = t.filter("Inscription valide ?", cond_null("Rejet"), "Contrôler statut et dates", "Préparer rejet inscription", 4, 7)
    t.hop(r, f)
    t.reject("inscription", "Inscriptions", "Rejet", "RejetColonne", "RejetValeur", bk_expr("Inscriptions"), 4, 9,
             rules=["REF_ETUDIANT_INCONNU", "REF_PERIODE_INCONNUE"])
    # inscriptions rejetees par reference: necessaires pour REF_INSCRIPTION_REJETEE en cascade
    fr = t.filter("Rejet référentiel ?", cond_null("Rejet", negate=True), "Colonnes inscriptions rejetées", None, 3, 11)
    t.hop(r, fr)
    so = t.select("Colonnes inscriptions rejetées", [("IDInscription", None)], 4, 11)
    wr = t.cube_out("Écrire inscriptions rejetées", WORK + "inscriptions_rejetees.ser", 5, 11)
    t.chain(fr, so, wr)
    di = "DateInscription"
    u = t.udje("Contrôler statut et dates", [
        ("F_Statut", '"Inscrit".equals(StatutInscription) ? null : "STATUT_INSCRIPTION_INVALIDE"', "String"),
        ("F_Date", f'{blank(di)} ? null : !{isdate(di)} ? "DATE_INVALIDE" : '
                   f'({di}.compareTo(PerDebut) < 0 || {di}.compareTo(PerFin) > 0) ? "DATE_HORS_PERIODE" : null', "String"),
        ("F_Entree", f'(!{blank(di)} && {isdate(di)} && EtuDateEntree != null && {di}.compareTo(EtuDateEntree) < 0) '
                     '? "DATE_AVANT_ENTREE" : null', "String"),
    ], 6, 7, copy=True)
    t.hop(f, u)
    out = t.select("Colonnes inscriptions retenues", [("IDInscription", None), ("CodeEtudiant", None), ("CodePeriode", None),
                                                      ("CodeFiliere", None), ("CodeSemestre", None), ("IsCloturee", None),
                                                      ("PerDebut", None), ("PerFin", None)], 7, 7)
    w = t.cube_out("Écrire inscriptions retenues", WORK + "inscriptions.ser", 8, 7)
    t.chain(u, out, w)
    flag_branches(t, "Inscriptions", u, [
        ("F_Statut", '"StatutInscription"', "StatutInscription_Brut", ["STATUT_INSCRIPTION_INVALIDE"]),
        ("F_Date", '"DateInscription"', "DateInscription_Brut", ["DATE_INVALIDE", "DATE_HORS_PERIODE"]),
        ("F_Entree", '"DateInscription"', "DateInscription_Brut", ["DATE_AVANT_ENTREE"])], 9, 7)
    t.note("Inscriptions retenues = dédoublonnées, étudiant et période connus (sinon rejet REF_*). "
           "La filière vient de l'étudiant et le semestre de la période. DATE_AVANT_ENTREE et DATE_HORS_PERIODE "
           "sont des indicateurs : la ligne est conservée.", 1, 6.35, 900, 40, GREEN)
    return t


def measure_prelude(t, src, examen=False):
    """Recherche inscription et module, controle de rattachement. Retourne le pas filtre 'valide'."""
    d = qual_common(t, src)
    ins = t.cube_in("Lire inscriptions retenues", WORK + "inscriptions.ser", 1, 8)
    rj = t.cube_in("Lire inscriptions rejetées", WORK + "inscriptions_rejetees.ser", 2, 8)
    mod = t.cube_in("Lire modules nettoyés", WORK + "modules.ser", 3, 8)
    l1 = t.stream_lookup("Rechercher l'inscription retenue", ins, [("IDInscription", "IDInscription")],
                         [("IDInscription", "RefInscription", None, "String"), ("CodeFiliere", "InsFiliere", None, "String"),
                          ("CodeSemestre", "InsSemestre", None, "String"), ("IsCloturee", "InsCloturee", None, "Integer"),
                          ("PerDebut", "InsDebut", None, "String"), ("PerFin", "InsFin", None, "String")], 1, 7)
    l2 = t.stream_lookup("Rechercher l'inscription rejetée", rj, [("IDInscription", "IDInscription")],
                         [("IDInscription", "InsRejetee", None, "String")], 2, 7)
    l3 = t.stream_lookup("Rechercher le module", mod, [("CodeModule", "CodeModule")],
                         [("CodeModule", "RefModule", None, "String"), ("CodeFiliere", "ModFiliere", None, "String"),
                          ("CodeSemestre", "ModSemestre", None, "String")], 3, 7)
    t.chain(d, l1, l2, l3)
    t.hop(ins, l1)
    t.hop(rj, l2)
    t.hop(mod, l3)
    rules = ["REF_INSCRIPTION_REJETEE", "REF_INSCRIPTION_INCONNUE"] + (["EXAMEN_SEMESTRE_EN_COURS"] if examen else []) + \
        ["REF_MODULE_INCONNU", "MODULE_NON_ATTENDU"]
    ex = '(InsCloturee.longValue() != 1) ? "EXAMEN_SEMESTRE_EN_COURS" : ' if examen else ""
    r = t.udje("Valider inscription et module", [
        ("Rejet", 'RefInscription == null ? (InsRejetee != null ? "REF_INSCRIPTION_REJETEE" : "REF_INSCRIPTION_INCONNUE") : '
                  f'{ex}RefModule == null ? "REF_MODULE_INCONNU" : '
                  '(!ModFiliere.equals(InsFiliere) || !ModSemestre.equals(InsSemestre)) ? "MODULE_NON_ATTENDU" : null', "String"),
        ("RejetColonne", '(Rejet != null && (Rejet.startsWith("REF_INSCRIPTION") || Rejet.startsWith("EXAMEN"))) '
                         '? "IDInscription" : "CodeModule"', "String"),
        ("RejetValeur", '(Rejet != null && (Rejet.startsWith("REF_INSCRIPTION") || Rejet.startsWith("EXAMEN"))) '
                        '? IDInscription : CodeModule', "String"),
    ], 4, 7)
    t.hop(l3, r)
    f = t.filter("Rattachement valide ?", cond_null("Rejet"), "Qualifier les mesures", f"Préparer rejet rattachement", 5, 7)
    t.hop(r, f)
    t.reject("rattachement", src, "Rejet", "RejetColonne", "RejetValeur", bk_expr(src), 5, 9, rules=rules)
    t.note("Rattachement : l'inscription doit être retenue (sinon REF_INSCRIPTION_REJETEE en cascade ou "
           "REF_INSCRIPTION_INCONNUE), le module connu et au plan d'études (filière de l'étudiant x semestre de la période)."
           + (" Examen sur période En_cours interdit." if examen else ""), 1, 6.35, 900, 40, GREEN)
    return f


def note_quality(f):
    return (f'{blank(f)} ? "MANQUANT" : {f}.trim().equalsIgnoreCase("ABS") ? "ABS" : !{isnum(f)} ? "NON_NUMERIQUE" : '
            f'({bd(f)}.signum() < 0 || {bd(f)}.compareTo(new java.math.BigDecimal(20)) > 0) ? "HORS_BAREME" : "OK"')


NOTE_RULES = {"MANQUANT": "NOTE_MANQUANTE", "ABS": "NOTE_ABS", "NON_NUMERIQUE": "NOTE_NON_NUMERIQUE",
              "HORS_BAREME": "NOTE_HORS_BAREME"}


def date_flag(f):
    return (f'{blank(f)} ? null : !{isdate(f)} ? "DATE_INVALIDE" : '
            f'({f}.compareTo(InsDebut) < 0 || {f}.compareTo(InsFin) > 0) ? "DATE_HORS_PERIODE" : null')


def tr_qual_notes():
    t = Q("TR_26_QUAL_Notes_CC_TP", "Nettoyage des notes CC/TP: rattachement, ABS, manquants, hors bareme.", STD)
    f = measure_prelude(t, "Notes_CC_TP")
    u = t.udje("Qualifier les mesures", [
        ("QualiteCC", note_quality("NoteCC"), "String"),
        ("QualiteTP", note_quality("NoteTP"), "String"),
        ("NoteCCVal", f'"OK".equals(QualiteCC) ? {bd("NoteCC")} : null', "BigNumber"),
        ("NoteTPVal", f'"OK".equals(QualiteTP) ? {bd("NoteTP")} : null', "BigNumber"),
        ("F_CC", chain_map("QualiteCC", NOTE_RULES), "String"),
        ("F_TP", chain_map("QualiteTP", NOTE_RULES), "String"),
        ("F_Date", date_flag("DateSaisie"), "String"),
    ], 7, 7, copy=True)
    t.hop(f, u)
    out = t.select("Colonnes notes retenues", [("IDInscription", None), ("CodeModule", None), ("IDNote", None),
                                               ("NoteCCVal", "NoteCC"), ("QualiteCC", None), ("NoteTPVal", "NoteTP"),
                                               ("QualiteTP", None)], 8, 7)
    w = t.cube_out("Écrire notes retenues", WORK + "notes.ser", 9, 7)
    t.chain(u, out, w)
    nr = list(NOTE_RULES.values())
    flag_branches(t, "Notes_CC_TP", u, [
        ("F_CC", '"NoteCC"', "NoteCC_Brut", nr), ("F_TP", '"NoteTP"', "NoteTP_Brut", nr),
        ("F_Date", '"DateSaisie"', "DateSaisie_Brut", ["DATE_INVALIDE", "DATE_HORS_PERIODE"])], 10, 7)
    t.note("Mesures : nombre dans [0;20] -> OK ; vide -> NULL (MANQUANT, indicateur) ; ABS -> NULL, jamais 0 (NOTE_ABS) ; "
           "texte -> NULL (NON_NUMERIQUE) ; hors [0;20] -> NULL sans écrêtage (HORS_BAREME). Décimales en BigNumber, point décimal.",
           7, 8.4, 760, 45, GREEN)
    return t


def tr_qual_assiduite():
    t = Q("TR_27_QUAL_Assiduite", "Nettoyage de l'assiduite: seances, absences negatives ou superieures.", STD)
    f = measure_prelude(t, "Assiduite")
    seances_ok = f"({isint('NbSeances')} && {bd('NbSeances')}.signum() > 0)"
    na = "NbAbsences"
    u = t.udje("Qualifier les mesures", [
        ("QualiteSeances", f'{seances_ok} ? "OK" : "SEANCES_INVALIDE"', "String"),
        ("NbSeancesVal", f'"OK".equals(QualiteSeances) ? Long.valueOf({bd("NbSeances")}.longValue()) : null', "Integer"),
        ("QualiteAbsences", f'{blank(na)} ? "ABSENCES_MANQUANTES" : !{isint(na)} ? "ABSENCES_NON_ENTIERES" : '
                            f'{bd(na)}.signum() < 0 ? "ABSENCES_NEGATIVES" : '
                            f'(NbSeancesVal != null && {bd(na)}.longValue() > NbSeancesVal.longValue()) ? "ABSENCES_SUP_SEANCES" : "OK"',
         "String"),
        ("NbAbsencesVal", f'"OK".equals(QualiteAbsences) ? Long.valueOf({bd(na)}.longValue()) : null', "Integer"),
        ("QualiteAssiduite", '"OK".equals(QualiteSeances) ? QualiteAbsences : QualiteSeances', "String"),
        ("F_Seances", '"OK".equals(QualiteSeances) ? null : QualiteSeances', "String"),
        ("F_Absences", '"OK".equals(QualiteAbsences) ? null : QualiteAbsences', "String"),
        ("F_Date", date_flag("DateMAJ"), "String"),
    ], 7, 7, copy=True)
    t.hop(f, u)
    out = t.select("Colonnes assiduité retenue", [("IDInscription", None), ("CodeModule", None), ("IDAssiduite", None),
                                                  ("NbSeancesVal", "NbSeances"), ("NbAbsencesVal", "NbAbsences"),
                                                  ("QualiteAssiduite", None)], 8, 7)
    w = t.cube_out("Écrire assiduité retenue", WORK + "assiduite.ser", 9, 7)
    t.chain(u, out, w)
    flag_branches(t, "Assiduite", u, [
        ("F_Seances", '"NbSeances"', "NbSeances_Brut", ["SEANCES_INVALIDE"]),
        ("F_Absences", '"NbAbsences"', "NbAbsences_Brut",
         ["ABSENCES_MANQUANTES", "ABSENCES_NON_ENTIERES", "ABSENCES_NEGATIVES", "ABSENCES_SUP_SEANCES"]),
        ("F_Date", '"DateMAJ"', "DateMAJ_Brut", ["DATE_INVALIDE", "DATE_HORS_PERIODE"])], 10, 7)
    t.note("NbSeances entier > 0, sinon NULL. NbAbsences entier dans [0;NbSeances] ; vide = indicateur (jamais 0) ; "
           "négatif, non entier ou supérieur aux séances -> NULL, NbSeances conservé.", 7, 8.4, 760, 40, GREEN)
    return t


def tr_qual_examens():
    t = Q("TR_28_QUAL_Examens_Finaux", "Nettoyage des examens finaux (periodes cloturees uniquement).", STD)
    f = measure_prelude(t, "Examens_Finaux", examen=True)
    u = t.udje("Qualifier les mesures", [
        ("QualiteExamen", note_quality("NoteExamen"), "String"),
        ("NoteExamenVal", f'"OK".equals(QualiteExamen) ? {bd("NoteExamen")} : null', "BigNumber"),
        ("F_Examen", chain_map("QualiteExamen", NOTE_RULES), "String"),
        ("F_Date", date_flag("DateExamen"), "String"),
    ], 7, 7, copy=True)
    t.hop(f, u)
    out = t.select("Colonnes examens retenus", [("IDInscription", None), ("CodeModule", None), ("IDExamen", None),
                                                ("NoteExamenVal", "NoteExamen"), ("QualiteExamen", None)], 8, 7)
    w = t.cube_out("Écrire examens retenus", WORK + "examens.ser", 9, 7)
    t.chain(u, out, w)
    flag_branches(t, "Examens_Finaux", u, [
        ("F_Examen", '"NoteExamen"', "NoteExamen_Brut", list(NOTE_RULES.values())),
        ("F_Date", '"DateExamen"', "DateExamen_Brut", ["DATE_INVALIDE", "DATE_HORS_PERIODE"])], 10, 7)
    t.note("NoteExamen : mêmes règles que les notes CC/TP. ABS n'est jamais converti en 0.", 7, 8.4, 600, 30, GREEN)
    return t


# =================================================================== DIMENSIONS
def dim(name, desc, file, table, key, values, meta=(), note=""):
    t = Trans(name, desc, STD)
    i = t.cube_in("Lire référentiel nettoyé", WORK + file, 0, 1)
    g = t.get_vars("Paramètres du lot DW", [("LoadBatchID", "${DW_BATCH_ID}", "Integer")], 1, 1)
    last = g
    t.chain(i, g)
    if meta:
        m = t.select("Typer les colonnes", [(c, None) for c in [key] + values + ["LoadBatchID"]], 2, 1, meta=meta)
        t.hop(g, m)
        last = m
    up = t.insert_update(f"Insérer / mettre à jour dw.{table}", "dw", table, [(key, key)],
                         [(c, c, "Y") for c in values] + [("LoadBatchID", "LoadBatchID", "Y")], 3, 1)
    t.hop(last, up)
    t.note(f"Dimension dw.{table} (SCD type 1). Recherche sur la clé métier UNIQUE {key} : insertion si absente, "
           "mise à jour sinon. La clé substitut IDENTITY est générée par SQL Server ; un rejeu ne crée aucun doublon. "
           + note, 0, 0, 760, 45, BLUE)
    return t


def dims():
    return [
        dim("TR_31_DIM_Filiere", "Chargement de dw.DimFiliere.", "filieres.ser", "DimFiliere", "CodeFiliere",
            ["NomFiliere", "Departement"]),
        dim("TR_32_DIM_Periode", "Chargement de dw.DimPeriode.", "periodes.ser", "DimPeriode", "CodePeriode",
            ["AnneeUniversitaire", "CodeSemestre", "DateDebut", "DateFin", "Statut"],
            meta=[("DateDebut", "Date", "yyyy-MM-dd"), ("DateFin", "Date", "yyyy-MM-dd")],
            note="NumeroSemestre, IsCloturee et PeriodeOrdre sont calculés par SQL Server."),
        dim("TR_33_DIM_Etudiant", "Chargement de dw.DimEtudiant.", "etudiants.ser", "DimEtudiant", "CodeEtudiant",
            ["LibelleEtudiant", "CodeFiliere", "Ville", "TypeBac", "DateEntree"],
            meta=[("DateEntree", "Date", "yyyy-MM-dd")]),
        dim("TR_34_DIM_Module", "Chargement de dw.DimModule.", "modules.ser", "DimModule", "CodeModule",
            ["LibelleModule", "CodeFiliere", "CodeSemestre", "Coefficient", "Credits"],
            note="NumeroSemestre est calculé par SQL Server."),
    ]


# =================================================================== FAITS
def key_lookups(t, col, row, with_module=True):
    l1 = t.db_lookup("Clé DimEtudiant", "dw", "DimEtudiant", [("CodeEtudiant", "CodeEtudiant")],
                     [("EtudiantKey", "EtudiantKey", "Integer")], col, row)
    l2 = t.db_lookup("Clé DimFiliere", "dw", "DimFiliere", [("CodeFiliere", "CodeFiliere")],
                     [("FiliereKey", "FiliereKey", "Integer")], col + 1, row)
    l3 = t.db_lookup("Clé DimPeriode", "dw", "DimPeriode", [("CodePeriode", "CodePeriode")],
                     [("PeriodeKey", "PeriodeKey", "Integer")], col + 2, row)
    names = [l1, l2, l3]
    if with_module:
        names.append(t.db_lookup("Clé DimModule", "dw", "DimModule", [("CodeModule", "CodeModule")],
                                 [("ModuleKey", "ModuleKey", "Integer")], col + 3, row))
    t.chain(*names)
    keys = ["EtudiantKey", "FiliereKey", "PeriodeKey"] + (["ModuleKey"] if with_module else [])
    c = t.udje("Contrôler les clés substituts", [
        ("ClesOK", '(' + " && ".join(f"{k} != null" for k in keys) + ') ? "O" : "N"', "String")], col + len(names), row)
    t.hop(names[-1], c)
    return names[0], c


def tr_fact_perf():
    t = Q("TR_40_FAIT_Performance_Module",
          "Charge dw.FactPerformanceModule: 1 ligne par inscription x module du plan d'etudes.", STD)
    t.rejectlog_writer(9, 6)
    ins = t.cube_in("Lire inscriptions retenues", WORK + "inscriptions.ser", 0, 1)
    gv = t.get_vars("Paramètres du lot DW", [("DwBatchID", "${DW_BATCH_ID}", "Integer")], 1, 1)
    s1 = t.sort("Trier par filière et semestre", ["CodeFiliere", "CodeSemestre"], 2, 1)
    mod = t.cube_in("Lire modules du plan", WORK + "modules.ser", 0, 2)
    ms = t.select("Préparer le plan d'études", [("CodeModule", None), ("CodeFiliere", "ModFiliere"),
                                                ("CodeSemestre", "ModSemestre"), ("Coefficient", None), ("Credits", None)], 1, 2)
    s2 = t.sort("Trier plan par filière et semestre", ["ModFiliere", "ModSemestre"], 2, 2)
    t.chain(ins, gv, s1)
    t.chain(mod, ms, s2)
    mj = t.merge_join("Générer inscription x module attendu", s1, s2, ["CodeFiliere", "CodeSemestre"],
                      ["ModFiliere", "ModSemestre"], 3, 1)
    t.hop(s1, mj)
    t.hop(s2, mj)
    no = t.cube_in("Lire notes retenues", WORK + "notes.ser", 4, 0)
    asd = t.cube_in("Lire assiduité retenue", WORK + "assiduite.ser", 5, 0)
    ex = t.cube_in("Lire examens retenus", WORK + "examens.ser", 6, 0)
    k = [("IDInscription", "IDInscription"), ("CodeModule", "CodeModule")]
    l1 = t.stream_lookup("Joindre les notes CC/TP", no, k, [
        ("IDNote", "IDNote", None, "String"), ("NoteCC", "NoteCC", None, "BigNumber"),
        ("QualiteCC", "QualiteCC", "LIGNE_ABSENTE", "String"), ("NoteTP", "NoteTP", None, "BigNumber"),
        ("QualiteTP", "QualiteTP", "LIGNE_ABSENTE", "String")], 4, 1)
    l2 = t.stream_lookup("Joindre l'assiduité", asd, k, [
        ("IDAssiduite", "IDAssiduite", None, "String"), ("NbSeances", "NbSeances", None, "Integer"),
        ("NbAbsences", "NbAbsences", None, "Integer"), ("QualiteAssiduite", "QualiteAssiduite", "LIGNE_ABSENTE", "String")],
        5, 1)
    l3 = t.stream_lookup("Joindre l'examen final", ex, k, [
        ("IDExamen", "IDExamen", None, "String"), ("NoteExamen", "NoteExamen", None, "BigNumber"),
        ("QualiteExamen", "QualiteExamenSource", "LIGNE_ABSENTE", "String")], 6, 1)
    t.chain(mj, l1, l2, l3)
    t.hop(no, l1)
    t.hop(asd, l2)
    t.hop(ex, l3)
    nf = ('(InsCloturee && NoteCC != null && NoteTP != null && NoteExamen != null) ? '
          'new java.math.BigDecimal("0.30").multiply(NoteCC).add(new java.math.BigDecimal("0.20").multiply(NoteTP))'
          '.add(new java.math.BigDecimal("0.50").multiply(NoteExamen)) : null')
    u = t.udje("Calculer la note finale du module", [
        ("InsCloturee", "Boolean.valueOf(IsCloturee.longValue() == 1)", "Boolean"),
        ("QualiteExamen", 'InsCloturee.booleanValue() ? QualiteExamenSource : "NON_APPLICABLE"', "String"),
        ("NoteFinaleModule", nf.replace("(InsCloturee &&", "(InsCloturee.booleanValue() &&"), "BigNumber"),
        ("F_LigneNote", 'IDNote == null ? "LIGNE_ATTENDUE_ABSENTE" : null', "String"),
        ("F_LigneAssiduite", 'IDAssiduite == null ? "LIGNE_ATTENDUE_ABSENTE" : null', "String"),
        ("F_LigneExamen", '(InsCloturee.booleanValue() && IDExamen == null) ? "LIGNE_ATTENDUE_ABSENTE" : null', "String"),
        ("CleAttendue", 'IDInscription + "|" + CodeModule', "String"),
    ], 7, 1, copy=True)
    t.hop(l3, u)
    for i, (fld, srcn) in enumerate([("F_LigneNote", "Notes_CC_TP"), ("F_LigneAssiduite", "Assiduite"),
                                     ("F_LigneExamen", "Examens_Finaux")]):
        f = t.filter(f"Ligne {srcn} absente ?", cond_null(fld, negate=True), f"Préparer rejet {fld}", None, 3 + 2 * i, 6)
        t.hop(u, f)
        t.reject(fld, srcn, fld, '"*"', "(String) null", "CleAttendue", 3 + 2 * i, 7, rownum="null", file="null",
                 rules=["LIGNE_ATTENDUE_ABSENTE"])
    w = t.cube_out("Écrire performances pour l'agrégation", WORK + "performance.ser", 8, 0)
    t.hop(u, w)
    first, ck = key_lookups(t, 8, 1)
    t.hop(u, first)
    f = t.filter("Clés substituts trouvées ?", cond_eq("ClesOK", "O"), "Insérer / mettre à jour dw.FactPerformanceModule",
                 "Arrêter : clé substitut manquante", 13, 1)
    t.hop(ck, f)
    t.abort("Arrêter : clé substitut manquante", "Clé substitut introuvable pour une ligne de fait", 13, 3)
    cols = ["EtudiantKey", "FiliereKey", "PeriodeKey", "IDNote", "IDAssiduite", "IDExamen", "Coefficient", "Credits",
            "NoteCC", "NoteTP", "NoteExamen", "QualiteCC", "QualiteTP", "QualiteExamen", "NoteFinaleModule",
            "NbSeances", "NbAbsences", "QualiteAssiduite"]
    up = t.insert_update("Insérer / mettre à jour dw.FactPerformanceModule", "dw", "FactPerformanceModule",
                         [("IDInscription", "IDInscription"), ("ModuleKey", "ModuleKey")],
                         [(c, c, "Y") for c in cols] + [("LoadBatchID", "DwBatchID", "Y")], 14, 1)
    t.hop(f, up)
    t.note("Grain : inscription retenue x module du plan d'études (filière de l'étudiant, semestre de la période), "
           "jointure gauche (Stream lookup) sur les notes, l'assiduité et les examens nettoyés. Source absente -> mesures NULL "
           "et qualité LIGNE_ABSENTE.", 0, -0.6, 760, 45, BLUE)
    t.note("NoteFinaleModule = 0.30 x CC + 0.20 x TP + 0.50 x Examen, en BigNumber sans arrondi, uniquement pour une période "
           "clôturée et trois notes valides. S5 : QualiteExamen = NON_APPLICABLE, aucune note finale.", 7, 2.3, 640, 45, GREEN)
    t.note("Insert/Update sur la clé UNIQUE (IDInscription, ModuleKey) : un rejeu ou une reprise met à jour sans dupliquer.",
           12, 2.3, 520, 35, GREY)
    return t


def tr_fact_res():
    t = Q("TR_41_FAIT_Resultat_Semestre",
          "Charge dw.FactResultatSemestre: 1 ligne par inscription retenue, moyenne ponderee et decision.", STD)
    t.rejectlog_writer(9, 6)
    p = t.cube_in("Lire performances par module", WORK + "performance.ser", 0, 2)
    z = "java.math.BigDecimal.ZERO"
    coef = "java.math.BigDecimal.valueOf(Coefficient.longValue())"
    u = t.udje("Préparer les agrégats", [
        ("Un", "Long.valueOf(1)", "Integer"),
        ("PNF", f"NoteFinaleModule != null ? NoteFinaleModule.multiply({coef}) : {z}", "BigNumber"),
        ("NNF", "Long.valueOf(NoteFinaleModule != null ? 1 : 0)", "Integer"),
        ("PCC", f"NoteCC != null ? NoteCC.multiply({coef}) : {z}", "BigNumber"),
        ("CCC", "Long.valueOf(NoteCC != null ? Coefficient.longValue() : 0)", "Integer"),
        ("NCC", "Long.valueOf(NoteCC != null ? 1 : 0)", "Integer"),
        ("PTP", f"NoteTP != null ? NoteTP.multiply({coef}) : {z}", "BigNumber"),
        ("CTP", "Long.valueOf(NoteTP != null ? Coefficient.longValue() : 0)", "Integer"),
        ("NTP", "Long.valueOf(NoteTP != null ? 1 : 0)", "Integer"),
        ("NEX", "Long.valueOf(NoteExamen != null ? 1 : 0)", "Integer"),
        ("NAS", "Long.valueOf((NbSeances != null && NbAbsences != null) ? 1 : 0)", "Integer"),
        ("SAB", "Long.valueOf((NbSeances != null && NbAbsences != null) ? NbAbsences.longValue() : 0)", "Integer"),
        ("SSE", "Long.valueOf((NbSeances != null && NbAbsences != null) ? NbSeances.longValue() : 0)", "Integer"),
        ("Raison", '(InsCloturee.booleanValue() && NoteFinaleModule == null) ? CodeModule + "(CC:" + QualiteCC + ",TP:" + '
                   'QualiteTP + ",EX:" + QualiteExamen + ")" : null', "String"),
    ], 1, 2)
    so = t.sort("Trier par inscription", ["IDInscription"], 2, 2)
    gb = t.group_by("Agréger par inscription", ["IDInscription"], [
        ("NbModulesAttendus", "Un", "SUM", ""), ("CoefficientTotalAttendu", "Coefficient", "SUM", ""),
        ("NbModulesNoteFinale", "NNF", "SUM", ""), ("SommeNF", "PNF", "SUM", ""),
        ("SommeCC", "PCC", "SUM", ""), ("CoefCC", "CCC", "SUM", ""), ("NbModulesCC", "NCC", "SUM", ""),
        ("SommeTP", "PTP", "SUM", ""), ("CoefTP", "CTP", "SUM", ""), ("NbModulesTP", "NTP", "SUM", ""),
        ("NbModulesExamen", "NEX", "SUM", ""), ("NbModulesAssiduite", "NAS", "SUM", ""),
        ("SommeAbsences", "SAB", "SUM", ""), ("SommeSeances", "SSE", "SUM", ""),
        ("Raisons", "Raison", "CONCAT_STRING", "; ")], 3, 2)
    t.chain(p, u, so, gb)
    ins = t.cube_in("Lire inscriptions retenues", WORK + "inscriptions.ser", 0, 1)
    gv = t.get_vars("Paramètres du lot DW", [("DwBatchID", "${DW_BATCH_ID}", "Integer")], 1, 1)
    t.hop(ins, gv)
    vals = [("NbModulesAttendus", "Integer", "0"), ("CoefficientTotalAttendu", "Integer", "0"),
            ("NbModulesNoteFinale", "Integer", "0"), ("SommeNF", "BigNumber", "0"), ("SommeCC", "BigNumber", "0"),
            ("CoefCC", "Integer", "0"), ("NbModulesCC", "Integer", "0"), ("SommeTP", "BigNumber", "0"),
            ("CoefTP", "Integer", "0"), ("NbModulesTP", "Integer", "0"), ("NbModulesExamen", "Integer", "0"),
            ("NbModulesAssiduite", "Integer", "0"), ("SommeAbsences", "Integer", "0"), ("SommeSeances", "Integer", "0"),
            ("Raisons", "String", None)]
    lk = t.stream_lookup("Joindre les agrégats à l'inscription", gb, [("IDInscription", "IDInscription")],
                         [(n, n, d, ty) for n, ty, d in vals], 4, 1)
    t.hop(gv, lk)
    t.hop(gb, lk)
    hu = "java.math.RoundingMode.HALF_UP"
    c = t.udje("Calculer moyenne et décision", [
        ("IsHistorique", "Long.valueOf(IsCloturee.longValue() == 1 ? 1 : 0)", "Integer"),
        ("CibleEligible", "Long.valueOf((IsHistorique.longValue() == 1 && NbModulesAttendus.longValue() > 0 && "
                          "NbModulesNoteFinale.longValue() == NbModulesAttendus.longValue()) ? 1 : 0)", "Integer"),
        ("SommeNotesPonderees", "(CibleEligible.longValue() == 1) ? SommeNF : null", "BigNumber"),
        ("SommeCoefficients", "(CibleEligible.longValue() == 1) ? CoefficientTotalAttendu : null", "Integer"),
        ("MoyenneSemestre", f"(CibleEligible.longValue() == 1) ? SommeNF.divide(java.math.BigDecimal.valueOf("
                            f"CoefficientTotalAttendu.longValue()), 8, {hu}) : null", "BigNumber"),
        ("DecisionHistorique", "(CibleEligible.longValue() == 1) ? (SommeNF.compareTo(java.math.BigDecimal.valueOf(12L * "
                               'CoefficientTotalAttendu.longValue())) >= 0 ? "Admis" : "Non admis") : null', "String"),
        ("MoyenneCC", f"CoefCC.longValue() > 0 ? SommeCC.divide(java.math.BigDecimal.valueOf(CoefCC.longValue()), 6, {hu}) : null",
         "BigNumber"),
        ("MoyenneTP", f"CoefTP.longValue() > 0 ? SommeTP.divide(java.math.BigDecimal.valueOf(CoefTP.longValue()), 6, {hu}) : null",
         "BigNumber"),
        ("TauxAbsence", f"SommeSeances.longValue() > 0 ? java.math.BigDecimal.valueOf(SommeAbsences.longValue()).divide("
                        f"java.math.BigDecimal.valueOf(SommeSeances.longValue()), 6, {hu}) : null", "BigNumber"),
        ("F_Cible", '((IsHistorique.longValue() == 1) && !(CibleEligible.longValue() == 1)) ? "CIBLE_NON_CALCULABLE" : null', "String"),
        ("F_Plan", 'NbModulesAttendus.longValue() == 0 ? "AUCUN_MODULE_ATTENDU" : null', "String"),
        ("RaisonCible", 'NbModulesAttendus.longValue() == 0 ? "aucun module attendu" : Raisons', "String"),
    ], 5, 1, copy=True)
    t.hop(lk, c)
    f1 = t.filter("Cible non calculable ?", cond_null("F_Cible", negate=True), "Préparer rejet cible", None, 3, 6)
    t.hop(c, f1)
    t.reject("cible", "DW", "F_Cible", '"MoyenneSemestre"', "(String) null", "IDInscription", 3, 7, rownum="null",
             file="null", rules=["CIBLE_NON_CALCULABLE"], extra="RaisonCible")
    f2 = t.filter("Aucun module attendu ?", cond_null("F_Plan", negate=True), "Préparer rejet plan", None, 5, 6)
    t.hop(c, f2)
    t.reject("plan", "DW", "F_Plan", '"CodeModule"', "(String) null", "IDInscription", 5, 7, rownum="null", file="null",
             rules=["AUCUN_MODULE_ATTENDU"])
    first, ck = key_lookups(t, 6, 1, with_module=False)
    t.hop(c, first)
    f = t.filter("Clés substituts trouvées ?", cond_eq("ClesOK", "O"), "Insérer / mettre à jour dw.FactResultatSemestre",
                 "Arrêter : clé substitut manquante", 10, 1)
    t.hop(ck, f)
    t.abort("Arrêter : clé substitut manquante", "Clé substitut introuvable pour un résultat", 10, 3)
    cols = ["EtudiantKey", "FiliereKey", "PeriodeKey", "IsHistorique", "NbModulesAttendus", "NbModulesNoteFinale",
            "CoefficientTotalAttendu", "SommeNotesPonderees", "SommeCoefficients", "MoyenneSemestre", "DecisionHistorique",
            "CibleEligible", "MoyenneCC", "MoyenneTP", "NbModulesCC", "NbModulesTP", "NbModulesExamen",
            "NbModulesAssiduite", "TauxAbsence"]
    up = t.insert_update("Insérer / mettre à jour dw.FactResultatSemestre", "dw", "FactResultatSemestre",
                         [("IDInscription", "IDInscription")], [(x, x, "Y") for x in cols] + [("LoadBatchID", "DwBatchID", "Y")],
                         11, 1)
    t.hop(f, up)
    t.note("Grain : 1 ligne par inscription retenue. MoyenneSemestre = SUM(NoteFinale x Coef) / SUM(Coef), "
           "calculée seulement si tous les modules attendus ont une note finale (CibleEligible). Décision : "
           "Admis si SUM(NoteFinale x Coef) >= 12 x SUM(Coef), comparaison exacte sur les sommes, avant tout arrondi.",
           0, -0.6, 900, 45, BLUE)
    t.note("Période En_cours (S5) : IsHistorique = 0, aucune moyenne ni décision, inscription conservée avec ses "
           "variables explicatives (MoyenneCC, MoyenneTP, TauxAbsence). Aucune imputation de cible : "
           "CIBLE_NON_CALCULABLE -> EXCLURE_APPRENTISSAGE.", 5, 2.3, 760, 45, GREEN)
    return t


# =================================================================== LOT, CONTROLES
LOT_SQL = r"""
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @action varchar(10)=?, @stg int=?, @dw int=?, @detail nvarchar(400)=?;
DECLARE @job nvarchar(100)=N'P3.3_DW_COMPLET', @canon char(64), @dwHash char(64), @status varchar(10), @batch int=@dw;
SELECT @canon = SUBSTRING(Message, CHARINDEX('SourceSetSHA256=', Message) + 16, 64)
FROM etl.BatchExecution
WHERE BatchID=@stg AND JobName=N'P3.2_STAGING_COMPLET' AND Status=N'SUCCESS' AND Message LIKE 'SourceSetSHA256=%';
IF @canon IS NULL THROW 51020, 'STG_BATCH_ID ne designe pas un lot staging complet SUCCESS.', 1;
SET @dwHash = LOWER(CONVERT(char(64), HASHBYTES('SHA2_256', 'CampusPulse/DW/v1:' + @canon), 2));
BEGIN TRANSACTION;
IF @action='INIT'
BEGIN
    SET @batch=NULL;
    SELECT @batch=BatchID FROM etl.BatchExecution WITH (UPDLOCK, HOLDLOCK)
    WHERE BatchType=N'SOURCES_DW' AND SourceSetHash=@dwHash AND Status=N'SUCCESS';
    IF @batch IS NOT NULL SET @status='SKIPPED';
    ELSE
    BEGIN
        INSERT etl.BatchExecution (JobName, BatchType, SourceSetHash, Status, Message)
        VALUES (@job, N'SOURCES_DW', @dwHash, N'RUNNING', CONCAT('STAGING_BATCH_ID=', @stg, '; SourceSetSHA256=', @canon, '; DW en cours'));
        SET @batch=CONVERT(int, SCOPE_IDENTITY());
        SET @status='RUNNING';
    END
END
ELSE IF @action IN ('COMPLETE','FAILED')
BEGIN
    IF NOT EXISTS (SELECT 1 FROM etl.BatchExecution WITH (UPDLOCK, HOLDLOCK)
                   WHERE BatchID=@batch AND JobName=@job AND SourceSetHash=@dwHash AND Status=N'RUNNING')
        THROW 51021, 'Le lot DW n''est pas RUNNING.', 1;
    DECLARE @nqc int=(SELECT COUNT(*) FROM etl.QualityControl WHERE BatchID=@batch),
            @nfail int=(SELECT COUNT(*) FROM etl.QualityControl WHERE BatchID=@batch AND Status=N'FAIL');
    SET @status = CASE WHEN @action='COMPLETE' AND @nqc>0 AND @nfail=0 THEN 'SUCCESS' ELSE 'FAILED' END;
    UPDATE etl.BatchExecution SET Status=@status, EndedAt=SYSUTCDATETIME(),
        Message=LEFT(CONCAT('STAGING_BATCH_ID=', @stg, '; SourceSetSHA256=', @canon, '; controles=', @nqc, '; echecs=', @nfail,
                            CASE WHEN @status='FAILED' THEN '; ECHEC: ' + ISNULL(NULLIF(@detail,''), 'voir journal Kitchen') ELSE '; DW charge' END), 1000)
    WHERE BatchID=@batch;
END
ELSE THROW 51022, 'Action de lot DW inconnue.', 1;
COMMIT TRANSACTION;
SELECT @batch AS DwBatchID, CAST(@status AS varchar(10)) AS DwStatus, @stg AS StgBatchID,
       CAST(CONCAT('DW_RESULT=', @status, '|', @batch, '|STG=', @stg) AS varchar(100)) AS DwResult;
"""


def tr_lot():
    t = Trans("TR_10_DW_Lot", "Ouvre, clot ou met en echec le lot DW; controle le rejeu par empreinte DW distincte du staging.",
              [("ACTION", "INIT", "INIT, COMPLETE ou FAILED"), P_STG, P_DW,
               ("DETAIL", "", "Motif d'echec eventuel")])
    g = t.get_vars("Lire les paramètres du lot", [("Action", "${ACTION}", "String"), ("StgBatchID", "${STG_BATCH_ID}", "Integer"),
                                                  ("DwBatchIn", "${DW_BATCH_ID}", "Integer"), ("Detail", "${DETAIL}", "String")],
                   0, 1)
    q = t.table_input("Gérer le lot DW", LOT_SQL, 1, 1, lookup=g, each_row=True)
    lg = t.log("Journaliser le résultat", ["DwResult"], 2, 1)
    sv = t.set_vars("Publier DW_BATCH_ID et DW_STATUS", [("DwBatchID", "DW_BATCH_ID"), ("DwStatus", "DW_STATUS")], 3, 1)
    f = t.filter("Clôture en échec ?", cond_eq("DwStatus", "FAILED"), "Signaler l'échec du lot", None, 4, 1)
    t.chain(g, q, lg, sv)
    t.hop(sv, f)
    t.abort("Signaler l'échec du lot", "Lot DW clos en FAILED", 4, 2)
    t.note("Clé de rejeu DW = SHA-256('CampusPulse/DW/v1:' + empreinte canonique des 8 sources), distincte de celle du "
           "staging : un staging déjà réussi n'empêche pas le premier chargement du DW. Un lot DW SUCCESS existant -> "
           "SKIPPED (rien n'est rechargé). Un lot FAILED est relancé dans un nouveau lot.", 0, 0, 860, 45, BLUE)
    return t


STG_RESOLVE_SQL = r"""
SET NOCOUNT ON;
DECLARE @h nvarchar(600) = CONCAT(?, ?, ?, ?, ?, ?, ?, ?);
DECLARE @canon char(64) = LOWER(CONVERT(char(64), HASHBYTES('SHA2_256', CAST(@h AS varchar(600))), 2));
DECLARE @stageHash char(64) = LOWER(CONVERT(char(64), HASHBYTES('SHA2_256', 'CampusPulse/STAGING/v1:' + @canon), 2));
DECLARE @batch int, @status varchar(10);
SELECT TOP 1 @batch=BatchID, @status=Status FROM etl.BatchExecution
WHERE JobName=N'P3.2_STAGING_COMPLET' AND BatchType=N'SOURCES_DW' AND SourceSetHash=@stageHash AND Status IN (N'SUCCESS', N'RUNNING')
ORDER BY CASE Status WHEN N'SUCCESS' THEN 0 ELSE 1 END, BatchID DESC;
IF @status='SUCCESS' AND (
     (SELECT COUNT(*) FROM etl.SourceFileLog WHERE BatchID=@batch) <> 8
  OR (SELECT SUM(RowsRead) FROM etl.SourceFileLog WHERE BatchID=@batch) <> 14985
  OR EXISTS (SELECT 1 FROM etl.QualityControl WHERE BatchID=@batch AND Status<>N'PASS')
  OR @h NOT LIKE '%' + (SELECT FileSHA256 FROM etl.SourceFileLog WHERE BatchID=@batch AND SourceName=N'Examens_Finaux') + '%')
    SET @status='INVALID';
SELECT ISNULL(@batch, 0) AS StgBatchID, ISNULL(@status, 'ABSENT') AS StgStatus,
       CAST(CONCAT('STG_RESOLVED=', ISNULL(@status, 'ABSENT'), '|', ISNULL(@batch, 0)) AS varchar(100)) AS StgResult;
"""


def tr_stg_hash():
    t = Trans("TR_09_STG_Empreintes_Sources", "Calcule nativement le SHA-256 des huit classeurs sources et publie HASH_01..HASH_08.",
              [("SRC_DIR", "${Internal.Transformation.Filename.Directory}/../../00_sources", "Dossier des 8 sources")])
    names = ["01_Filieres", "02_Etudiants", "03_Modules", "04_Periodes", "05_Inscriptions", "06_Notes_CC_TP",
             "07_Assiduite", "08_Examens_Finaux"]
    files = "".join(f"<name>{e('${SRC_DIR}/' + n + '.xlsx')}</name><filemask/><exclude_filemask/><file_required>Y</file_required>"
                    "<include_subfolders>N</include_subfolders>" for n in names)
    body = ("    <include>N</include><include_field/><rownum>N</rownum><addresultfile>N</addresultfile>"
            "<IsIgnoreEmptyFile>N</IsIgnoreEmptyFile><IsIgnoreMissingPath>N</IsIgnoreMissingPath><rownum_field/><encoding/>"
            f"<file>{files}</file><fields><field><name>Contenu</name><element_type>content</element_type><type>Binary</type>"
            "<format/><currency/><decimal/><group/><length>-1</length><precision>-1</precision><trim_type>none</trim_type>"
            "<repeat>N</repeat></field></fields><limit>0</limit><IsInFields>N</IsInFields><DynamicFilenameField/>"
            "<shortFileFieldName>NomFichier</shortFileFieldName><pathFieldName/><hiddenFieldName/>"
            "<lastModificationTimeFieldName/><uriNameFieldName/><rootUriNameFieldName/><extensionFieldName/>")
    a = t.step("Lire les 8 classeurs (octets)", "LoadFileInput", body, 0, 1)
    b = t.step("Calculer SHA-256", "CheckSum",
               "    <checksumtype>SHA-256</checksumtype><resultfieldName>Empreinte</resultfieldName><resultType>hexadecimal</resultType>"
               "<compatibilityMode>N</compatibilityMode><oldChecksumBehaviour>N</oldChecksumBehaviour><fieldSeparatorString/>"
               "<fields><field><name>Contenu</name></field></fields>", 1, 1)
    c = t.udje("Nommer la variable", [("Cle", '"HASH_" + NomFichier.substring(0, 2)', "String")], 2, 1)
    den = ("    <key_field>Cle</key_field><group></group><fields>" + "".join(
        f"<field><field_name>Empreinte</field_name><key_value>HASH_{i:02d}</key_value><target_name>HASH_{i:02d}</target_name>"
        "<target_type>String</target_type><target_format/><target_length>-1</target_length><target_precision>-1</target_precision>"
        "<target_decimal_symbol/><target_grouping_symbol/><target_currency_symbol/><target_null_string/>"
        "<target_aggregation_type>-</target_aggregation_type></field>" for i in range(1, 9)) + "</fields>")
    d = t.step("Pivoter les 8 empreintes", "Denormaliser", den, 3, 1)
    hs = [f"HASH_{i:02d}" for i in range(1, 9)]
    v = t.udje("Vérifier les 8 empreintes", [
        ("NbEmpreintes", "Long.valueOf(" + " + ".join(f"({h} != null && {h}.length() == 64 ? 1 : 0)" for h in hs) + ")", "Integer")],
        4, 1)
    f = t.filter("8 sources présentes ?", cond_eq("NbEmpreintes", "8", "Integer"), "Publier HASH_01..HASH_08",
                 "Arrêter : source manquante", 5, 1)
    sv = t.set_vars("Publier HASH_01..HASH_08", [(h, h) for h in hs], 6, 1)
    t.abort("Arrêter : source manquante", "Les huit sources Excel ne sont pas toutes présentes", 5, 2)
    t.chain(a, b, c, d, v, f)
    t.hop(f, sv)
    t.note("Présence et empreinte des huit sources : lecture binaire en lecture seule (Load file content), SHA-256 "
           "natif (Add a checksum), pivot en une ligne et publication des variables pour le contrôle de rejeu.", 0, 0, 760, 40, BLUE)
    return t


def tr_stg_resolve():
    hs = [f"HASH_{i:02d}" for i in range(1, 9)]
    t = Trans("TR_09B_STG_Resoudre_Lot", "Identifie le lot staging (RUNNING ou SUCCESS valide) des sources courantes.",
              [(h, "", f"SHA-256 source {h[-2:]}") for h in hs])
    g = t.get_vars("Lire les empreintes", [(h, "${" + h + "}", "String") for h in hs], 0, 1)
    q = t.table_input("Rechercher le lot staging", STG_RESOLVE_SQL, 1, 1, lookup=g, each_row=True)
    lg = t.log("Journaliser le lot staging", ["StgResult"], 2, 1)
    sv = t.set_vars("Publier STG_BATCH_ID et STG_STATUS", [("StgBatchID", "STG_BATCH_ID"), ("StgStatus", "STG_STATUS")], 3, 1)
    t.chain(g, q, lg, sv)
    t.note("Un lot staging SUCCESS n'est réutilisé que si ses 8 empreintes, ses 14 985 lignes et tous ses contrôles "
           "sont confirmés ; sinon INVALID. Le pilote P3.1 n'est jamais sélectionné (JobName distinct).", 0, 0, 760, 40, BLUE)
    return t


PRE_SQL = r"""
SET NOCOUNT ON;
DECLARE @stg int = ${STG_BATCH_ID}, @dw int = ${DW_BATCH_ID};
SELECT @dw AS BatchID, c.Code AS ControlCode, c.Name AS ControlName, c.Tbl AS TargetTable,
       CAST(c.Expected AS decimal(18,4)) AS ExpectedValue, CAST(c.Actual AS decimal(18,4)) AS ActualValue,
       CAST(CASE WHEN c.Expected = c.Actual THEN 'PASS' ELSE 'FAIL' END AS nvarchar(10)) AS Status,
       CAST(CONCAT('STAGING_BATCH_ID=', @stg) AS nvarchar(1000)) AS Details
FROM (VALUES
 ('PRE01_STG_SUCCESS', 'Lot staging complet SUCCESS selectionne', 'etl.BatchExecution', 1,
   (SELECT COUNT(*) FROM etl.BatchExecution WHERE BatchID=@stg AND JobName=N'P3.2_STAGING_COMPLET' AND Status=N'SUCCESS')),
 ('PRE02_DW_RUNNING', 'Lot DW RUNNING', 'etl.BatchExecution', 1,
   (SELECT COUNT(*) FROM etl.BatchExecution WHERE BatchID=@dw AND JobName=N'P3.3_DW_COMPLET' AND Status=N'RUNNING')),
 ('PRE03_SOURCES_8', 'Huit sources journalisees pour le lot staging', 'etl.SourceFileLog', 8,
   (SELECT COUNT(*) FROM etl.SourceFileLog WHERE BatchID=@stg)),
 ('PRE04_STG_ROWS', 'Lignes staging du lot = 14985', 'stg.*', 14985,
   (SELECT (SELECT COUNT(*) FROM stg.Filieres WHERE BatchID=@stg) + (SELECT COUNT(*) FROM stg.Etudiants WHERE BatchID=@stg)
         + (SELECT COUNT(*) FROM stg.Modules WHERE BatchID=@stg) + (SELECT COUNT(*) FROM stg.Periodes WHERE BatchID=@stg)
         + (SELECT COUNT(*) FROM stg.Inscriptions WHERE BatchID=@stg) + (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@stg)
         + (SELECT COUNT(*) FROM stg.Assiduite WHERE BatchID=@stg) + (SELECT COUNT(*) FROM stg.Examens_Finaux WHERE BatchID=@stg))),
 ('PRE05_ROWSREAD', 'RowsRead de SourceFileLog = lignes staging', 'etl.SourceFileLog', 14985,
   (SELECT SUM(RowsRead) FROM etl.SourceFileLog WHERE BatchID=@stg)),
 ('PRE06_STG_QC_FAIL', 'Controles staging en echec', 'etl.QualityControl', 0,
   (SELECT COUNT(*) FROM etl.QualityControl WHERE BatchID=@stg AND Status<>N'PASS')),
 ('PRE07_PILOTE_EXCLU', 'Le lot selectionne n''est pas le pilote P3.1', 'etl.BatchExecution', 0,
   (SELECT COUNT(*) FROM etl.BatchExecution WHERE BatchID=@stg AND JobName LIKE N'P3.1%'))
) c(Code, Name, Tbl, Expected, Actual);
"""


def tr_ctrl_pre():
    t = Trans("TR_20_CTRL_Staging", "Controles prealables du lot staging selectionne avant nettoyage.", [P_STG, P_DW])
    q = t.table_input("Calculer les contrôles préalables", PRE_SQL, 0, 1)
    w = t.table_output("Écrire etl.QualityControl", "etl", "QualityControl",
                       [(c, c) for c in ["BatchID", "ControlCode", "ControlName", "TargetTable", "ExpectedValue", "ActualValue",
                                         "Status", "Details"]], 1, 1)
    t.chain(q, w)
    f = t.filter("Contrôle en échec ?", cond_eq("Status", "FAIL"), "Arrêter : staging non conforme", None, 2, 1)
    t.hop(w, f)
    t.abort("Arrêter : staging non conforme", "Contrôle préalable du staging en échec", 3, 1)
    t.note("Avant tout nettoyage : le lot staging doit être le lot complet SUCCESS (jamais le pilote), avec 8 sources, "
           "14 985 lignes et aucun contrôle staging en échec. Toutes les lectures aval filtrent sur STG_BATCH_ID.",
           0, 0, 760, 40, BLUE)
    return t


def ctrl_sql():
    exp = {
        "RC03_DimFiliere": 4, "RC03_DimEtudiant": 240, "RC03_DimModule": 80, "RC03_DimPeriode": 5,
    }
    rules = {"DUP_EXACT": 13, "REF_ETUDIANT_INCONNU": 2, "REF_INSCRIPTION_REJETEE": 1, "NOTE_MANQUANTE": 11, "NOTE_ABS": 9,
             "NOTE_HORS_BAREME": 7, "ABSENCES_MANQUANTES": 3, "ABSENCES_SUP_SEANCES": 4, "ABSENCES_NEGATIVES": 2,
             "DATE_AVANT_ENTREE": 26, "CIBLE_NON_CALCULABLE": 25}
    rule_rows = ",\n".join(
        f" ('RC07_{r}', 'RejectLog {r} = audit', 'etl.RejectLog', {n}, (SELECT COUNT(*) FROM etl.RejectLog WHERE BatchID=@dw AND RuleCode=N'{r}'))"
        for r, n in rules.items())
    src_rows = []
    kept_sql = {
        "Filieres": "SELECT COUNT(*) FROM dw.DimFiliere", "Etudiants": "SELECT COUNT(*) FROM dw.DimEtudiant",
        "Modules": "SELECT COUNT(*) FROM dw.DimModule", "Periodes": "SELECT COUNT(*) FROM dw.DimPeriode",
        "Inscriptions": "SELECT COUNT(*) FROM dw.FactResultatSemestre",
        "Notes_CC_TP": "SELECT COUNT(*) FROM dw.FactPerformanceModule WHERE IDNote IS NOT NULL",
        "Assiduite": "SELECT COUNT(*) FROM dw.FactPerformanceModule WHERE IDAssiduite IS NOT NULL",
        "Examens_Finaux": "SELECT COUNT(*) FROM dw.FactPerformanceModule WHERE IDExamen IS NOT NULL"}
    expected_kept = {"Inscriptions": 1200, "Notes_CC_TP": 4800, "Assiduite": 4800, "Examens_Finaux": 3840}
    for src, q in kept_sql.items():
        src_rows.append(
            f" ('RC02_{src}', 'Staging {src} = retenues DW + rejets de ligne', 'stg.{src}', (SELECT COUNT(*) FROM stg.{src} WHERE BatchID=@stg), "
            f"({q}) + (SELECT COUNT(*) FROM etl.RejectLog WHERE BatchID=@dw AND SourceName=N'{src}' AND Action IN (N'REJETER_LIGNE', N'REJETER_LIGNE_CASCADE')))")
        if src in expected_kept:
            src_rows.append(f" ('RC02_{src}_RETENUES', 'Lignes {src} retenues = audit', 'stg.{src}', {expected_kept[src]}, ({q}))")
    dim_rows = ",\n".join(
        f" ('{k}', 'Effectif dw.{k[5:]}', 'dw.{k[5:]}', {v}, (SELECT COUNT(*) FROM dw.{k[5:]}))" for k, v in exp.items())
    return r"""
SET NOCOUNT ON;
DECLARE @stg int = ${STG_BATCH_ID}, @dw int = ${DW_BATCH_ID};
WITH c(Code, Name, Tbl, Expected, Actual) AS (SELECT * FROM (VALUES
 ('RC01_ROWSREAD', 'Lignes staging = RowsRead (8 sources)', 'etl.SourceFileLog', (SELECT SUM(RowsRead) FROM etl.SourceFileLog WHERE BatchID=@stg),
   (SELECT (SELECT COUNT(*) FROM stg.Filieres WHERE BatchID=@stg) + (SELECT COUNT(*) FROM stg.Etudiants WHERE BatchID=@stg)
         + (SELECT COUNT(*) FROM stg.Modules WHERE BatchID=@stg) + (SELECT COUNT(*) FROM stg.Periodes WHERE BatchID=@stg)
         + (SELECT COUNT(*) FROM stg.Inscriptions WHERE BatchID=@stg) + (SELECT COUNT(*) FROM stg.Notes_CC_TP WHERE BatchID=@stg)
         + (SELECT COUNT(*) FROM stg.Assiduite WHERE BatchID=@stg) + (SELECT COUNT(*) FROM stg.Examens_Finaux WHERE BatchID=@stg))),
""" + ",\n".join(src_rows) + ",\n" + dim_rows + r""",
 ('RC04_FactResultat', 'FactResultatSemestre = inscriptions retenues', 'dw.FactResultatSemestre', 1200, (SELECT COUNT(*) FROM dw.FactResultatSemestre)),
 ('RC04_FactPerf', 'FactPerformanceModule = SUM(NbModulesAttendus)', 'dw.FactPerformanceModule', (SELECT SUM(NbModulesAttendus) FROM dw.FactResultatSemestre), (SELECT COUNT(*) FROM dw.FactPerformanceModule)),
 ('RC04_FactPerf_4800', 'FactPerformanceModule = 4800', 'dw.FactPerformanceModule', 4800, (SELECT COUNT(*) FROM dw.FactPerformanceModule)),
 ('RC04_LotFaits', 'Faits portant un autre LoadBatchID', 'dw.Fact*', 0, (SELECT COUNT(*) FROM dw.FactPerformanceModule WHERE LoadBatchID<>@dw) + (SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE LoadBatchID<>@dw)),
 ('RC05_SOMME', 'Recalcul SQL de SommeNotesPonderees (ecarts)', 'dw.FactResultatSemestre', 0,
   (SELECT COUNT(*) FROM dw.FactResultatSemestre r CROSS APPLY (SELECT SUM(p.NoteFinaleModule * p.Coefficient) s FROM dw.FactPerformanceModule p WHERE p.IDInscription=r.IDInscription) x
    WHERE r.CibleEligible=1 AND (x.s IS NULL OR ABS(x.s - r.SommeNotesPonderees) > 0.000001))),
 ('RC05_DECISION', 'Decision incoherente avec le seuil 12', 'dw.FactResultatSemestre', 0,
   (SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE CibleEligible=1 AND DecisionHistorique <> CASE WHEN SommeNotesPonderees >= 12 * SommeCoefficients THEN N'Admis' ELSE N'Non admis' END)),
 ('RC05_NOTEFINALE', 'Recalcul de NoteFinaleModule (ecarts)', 'dw.FactPerformanceModule', 0,
   (SELECT COUNT(*) FROM dw.FactPerformanceModule WHERE NoteFinaleModule IS NOT NULL AND NoteFinaleModule <> 0.30*NoteCC + 0.20*NoteTP + 0.50*NoteExamen)),
 ('RC06_S5', 'Periode en cours avec decision, moyenne, note examen ou note finale', 'dw.Fact*', 0,
   (SELECT COUNT(*) FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey WHERE p.IsCloturee=0 AND (r.DecisionHistorique IS NOT NULL OR r.MoyenneSemestre IS NOT NULL OR r.CibleEligible=1 OR r.IsHistorique=1))
 + (SELECT COUNT(*) FROM dw.FactPerformanceModule f JOIN dw.DimPeriode p ON p.PeriodeKey=f.PeriodeKey WHERE p.IsCloturee=0 AND (f.NoteExamen IS NOT NULL OR f.NoteFinaleModule IS NOT NULL OR f.QualiteExamen<>'NON_APPLICABLE'))),
 ('RC06_S5_240', 'Inscriptions S5 disponibles', 'dw.FactResultatSemestre', 240,
   (SELECT COUNT(*) FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey WHERE p.IsCloturee=0)),
 ('RC06_HIST_960', 'Inscriptions historiques', 'dw.FactResultatSemestre', 960, (SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE IsHistorique=1)),
 ('RC06_ELIGIBLES', 'Cibles eligibles (audit 935)', 'dw.FactResultatSemestre', 935, (SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE CibleEligible=1)),
 ('RC06_ADMIS', 'Admis (audit 358)', 'dw.FactResultatSemestre', 358, (SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE DecisionHistorique=N'Admis')),
 ('RC06_NON_ADMIS', 'Non admis (audit 577)', 'dw.FactResultatSemestre', 577, (SELECT COUNT(*) FROM dw.FactResultatSemestre WHERE DecisionHistorique=N'Non admis')),
 ('RC06_NOTES_FINALES', 'Notes finales non NULL (audit 3815)', 'dw.FactPerformanceModule', 3815, (SELECT COUNT(*) FROM dw.FactPerformanceModule WHERE NoteFinaleModule IS NOT NULL)),
""" + rule_rows + r""",
 ('RC07_TOTAL', 'RejectLog du lot DW = 103 anomalies de l''audit', 'etl.RejectLog', 103, (SELECT COUNT(*) FROM etl.RejectLog WHERE BatchID=@dw)),
 ('RC08_DOUBLON_PERF', 'Doublons de grain FactPerformanceModule', 'dw.FactPerformanceModule', 0, (SELECT COUNT(*) - COUNT(DISTINCT CONCAT(IDInscription, '|', ModuleKey)) FROM dw.FactPerformanceModule)),
 ('RC08_DOUBLON_RES', 'Doublons de grain FactResultatSemestre', 'dw.FactResultatSemestre', 0, (SELECT COUNT(*) - COUNT(DISTINCT IDInscription) FROM dw.FactResultatSemestre)),
 ('RC08_ORPHELINS', 'Faits orphelins (sans dimension)', 'dw.Fact*', 0,
   (SELECT COUNT(*) FROM dw.FactPerformanceModule f WHERE NOT EXISTS (SELECT 1 FROM dw.DimEtudiant d WHERE d.EtudiantKey=f.EtudiantKey) OR NOT EXISTS (SELECT 1 FROM dw.DimModule d WHERE d.ModuleKey=f.ModuleKey) OR NOT EXISTS (SELECT 1 FROM dw.DimPeriode d WHERE d.PeriodeKey=f.PeriodeKey) OR NOT EXISTS (SELECT 1 FROM dw.DimFiliere d WHERE d.FiliereKey=f.FiliereKey))
 + (SELECT COUNT(*) FROM dw.FactPerformanceModule f WHERE NOT EXISTS (SELECT 1 FROM dw.FactResultatSemestre r WHERE r.IDInscription=f.IDInscription))),
 ('RC08_PREDICTION_VIDE', 'Aucune prediction ecrite par le lot DW', 'dw.FactPrediction', 0, (SELECT COUNT(*) FROM dw.FactPrediction WHERE LoadBatchID=@dw))
) v(a,b,c,d,e))
SELECT @dw AS BatchID, CAST(Code AS nvarchar(60)) AS ControlCode, CAST(Name AS nvarchar(200)) AS ControlName,
       CAST(Tbl AS nvarchar(128)) AS TargetTable, CAST(Expected AS decimal(18,4)) AS ExpectedValue,
       CAST(Actual AS decimal(18,4)) AS ActualValue,
       CAST(CASE WHEN Expected = Actual THEN 'PASS' ELSE 'FAIL' END AS nvarchar(10)) AS Status,
       CAST(CONCAT('STAGING_BATCH_ID=', @stg) AS nvarchar(1000)) AS Details,
       CAST(CONCAT('CTRL=', Code, '|', CASE WHEN Expected = Actual THEN 'PASS' ELSE 'FAIL' END, '|', Expected, '|', Actual) AS nvarchar(300)) AS Trace
FROM c;
"""


def tr_ctrl_dw():
    t = Trans("TR_90_CTRL_Reconciliation", "Controles de reconciliation RC01-RC08 du lot DW (ecrits dans etl.QualityControl).",
              [P_STG, P_DW, ("CTRL_MODE", "LOAD", "LOAD: ecrit etl.QualityControl ; VERIFY: rejeu, lecture seule")])
    q = t.table_input("Calculer les contrôles RC01-RC08", ctrl_sql(), 0, 1)
    g = t.get_vars("Lire le mode", [("Mode", "${CTRL_MODE}", "String")], 1, 1, copy=True)
    lg = t.log("Journaliser les contrôles", ["Trace"], 2, 2)
    f = t.filter("Mode chargement ?", cond_eq("Mode", "LOAD"), "Écrire etl.QualityControl", "Rejeu : lecture seule", 2, 1)
    w = t.table_output("Écrire etl.QualityControl", "etl", "QualityControl",
                       [(c, c) for c in ["BatchID", "ControlCode", "ControlName", "TargetTable", "ExpectedValue", "ActualValue",
                                         "Status", "Details"]], 3, 1)
    d = t.dummy("Rejeu : lecture seule", 3, 0)
    t.chain(q, g)
    t.hop(g, lg)
    t.hop(g, f)
    fv = t.filter("Contrôle en échec (rejeu) ?", cond_eq("Status", "FAIL"), "Arrêter : DW incohérent", None, 4, 0)
    t.hop(d, fv)
    t.abort("Arrêter : DW incohérent", "Un contrôle de réconciliation échoue lors du rejeu", 5, 0)
    t.hop(f, w)
    t.note("Réconciliation : volumes staging/retenus/rejetés, dimensions, faits, recalcul indépendant SQL des notes finales, "
           "sommes et décisions, absence de résultat S5, rejets par règle = audit (103), unicité des grains, orphelins. "
           "Le lot n'est SUCCESS que si tous les contrôles sont PASS.", 0, -0.2, 860, 45, BLUE)
    return t


# =================================================================== JOBS
def job_staging():
    j = Job("JB_10_STAGING", "Staging natif des 8 sources: empreintes, lot P3.2, chargement, cloture et rejeu.",
            [("SRC_DIR", "${Internal.Job.Filename.Directory}/../../00_sources", "Dossier des 8 sources")])
    TR = "${Internal.Entry.Current.Directory}/../transformations/"
    hp = [(f"HASH_{i:02d}", "${HASH_%02d}" % i) for i in range(1, 9)]
    st = j.start(0, 1)
    h1 = j.trans("Empreintes des sources", TR + "TR_09_STG_Empreintes_Sources.ktr", [("SRC_DIR", "${SRC_DIR}")], 1, 1)
    ini = j.trans("Ouvrir ou vérifier le lot staging", TR + "TR_00_STG_Lot_Complet.ktr", [("ACTION", "INIT"), ("BATCH_ID", "0")] + hp,
                  2, 1)
    rs = j.trans("Résoudre le lot staging", TR + "TR_09B_STG_Resoudre_Lot.ktr", hp, 3, 1)
    ev = j.eval_var("Staging déjà réussi ?", "${STG_STATUS}", "SUCCESS", 4, 1)
    ok = j.success("Staging disponible", 5, 0)
    ev2 = j.eval_var("Lot staging ouvert ?", "${STG_STATUS}", "RUNNING", 4, 2)
    j.hop(st, h1, "always")
    j.hop(h1, ini)
    j.hop(ini, rs)
    j.hop(rs, ev)
    j.hop(ev, ok)
    j.hop(ev, ev2, "fail")
    srcs = ["01_Filieres", "02_Etudiants", "03_Modules", "04_Periodes", "05_Inscriptions", "06_Notes_CC_TP", "07_Assiduite",
            "08_Examens_Finaux"]
    prev = ev2
    fail = j.trans("Mettre le lot staging en échec", TR + "TR_00_STG_Lot_Complet.ktr",
                   [("ACTION", "FAILED"), ("BATCH_ID", "${STG_BATCH_ID}")] + hp, 6, 4)
    ab = j.abort("Arrêt : staging en échec", "Staging en echec", 8, 4)
    for i, sname in enumerate(srcs):
        n = j.trans(f"Charger stg {sname[3:]}", TR + f"TR_{sname[:2]}_STG_{sname[3:]}.ktr",
                    [("BATCH_ID", "${STG_BATCH_ID}"), ("SOURCE_XLSX", "${SRC_DIR}/" + sname + ".xlsx")], 5 + (i % 4), 2 + i // 4)
        j.hop(prev, n)
        j.hop(n, fail, "fail")
        prev = n
    h2 = j.trans("Revérifier les empreintes", TR + "TR_09_STG_Empreintes_Sources.ktr", [("SRC_DIR", "${SRC_DIR}")], 9, 3)
    cl = j.trans("Clore le lot staging", TR + "TR_00_STG_Lot_Complet.ktr", [("ACTION", "COMPLETE"), ("BATCH_ID", "${STG_BATCH_ID}")] + hp,
                 10, 3)
    rs2 = j.trans("Résoudre le lot staging clos", TR + "TR_09B_STG_Resoudre_Lot.ktr", hp, 11, 3)
    ev3 = j.eval_var("Staging SUCCESS ?", "${STG_STATUS}", "SUCCESS", 12, 3)
    ok2 = j.success("Staging chargé", 13, 3)
    ab2 = j.abort("Arrêt : staging non validé", "Lot staging non SUCCESS ou sources modifiees", 12, 5)
    j.hop(prev, h2)
    j.hop(h2, cl)
    j.hop(cl, rs2)
    j.hop(rs2, ev3)
    j.hop(ev3, ok2)
    j.hop(ev3, ab2, "fail")
    j.hop(h2, fail, "fail")
    j.hop(cl, ab2, "fail")
    j.hop(fail, ab, "always")
    j.hop(ev2, ab2, "fail")
    for x in (h1, ini, rs):
        j.hop(x, ab2, "fail")
    j.note("Staging P3.2 réutilisé tel quel (TR_00 à TR_08). Rejeu : si un lot SUCCESS existe pour les mêmes empreintes, "
           "aucun chargement. Sinon un nouveau lot est chargé, les empreintes sont recalculées avant la clôture "
           "(détection d'une source modifiée), et tout échec met le lot en FAILED.", 0, 0, 900, 45)
    return j


def job_master():
    j = Job("JB_00_CampusPulse_ETL", "Job maitre CampusPulse: staging, controles, nettoyage, dimensions, faits, validation, cloture.",
            [("SRC_DIR", "${Internal.Job.Filename.Directory}/../../00_sources", "Dossier des 8 sources Excel"),
             ("WORK_DIR", "${Internal.Job.Filename.Directory}/../work", "Fichiers intermediaires du nettoyage"),
             ("SIMULATE_FAILURE", "N", "Y = incident simule apres les faits (test de reprise)")])
    TR = "${Internal.Entry.Current.Directory}/../transformations/"
    std = [("STG_BATCH_ID", "${STG_BATCH_ID}"), ("DW_BATCH_ID", "${DW_BATCH_ID}"), ("WORK_DIR", "${WORK_DIR}")]
    st = j.start(0, 1)
    lg = j.write_log("Initialisation", "CampusPulse ETL", "Demarrage du job maitre. Sources=${SRC_DIR} Travail=${WORK_DIR}", 1, 1)
    mk = j.create_folder("Préparer le dossier de travail", "${WORK_DIR}", 2, 1)
    sg = j.job("Staging des 8 sources", "${Internal.Entry.Current.Directory}/JB_10_STAGING.kjb", [("SRC_DIR", "${SRC_DIR}")], 3, 1)
    ini = j.trans("Ouvrir le lot DW", TR + "TR_10_DW_Lot.ktr",
                  [("ACTION", "INIT"), ("STG_BATCH_ID", "${STG_BATCH_ID}"), ("DW_BATCH_ID", "0")], 4, 1)
    ev = j.eval_var("DW déjà chargé ?", "${DW_STATUS}", "SKIPPED", 5, 1)
    vr = j.trans("Vérifier le DW existant (rejeu)", TR + "TR_90_CTRL_Reconciliation.ktr",
                 [("STG_BATCH_ID", "${STG_BATCH_ID}"), ("DW_BATCH_ID", "${DW_BATCH_ID}"), ("CTRL_MODE", "VERIFY")], 6, 0)
    lgs = j.write_log("Rejeu ignoré", "CampusPulse ETL", "Lot DW ${DW_BATCH_ID} deja SUCCESS pour ces sources: aucun chargement.", 7, 0)
    oks = j.success("Fin : rejeu sans chargement", 8, 0)
    j.hop(st, lg, "always")
    for a, b in [(lg, mk), (mk, sg), (sg, ini), (ini, ev)]:
        j.hop(a, b)
    j.hop(ev, vr)
    j.hop(vr, lgs)
    j.hop(lgs, oks)
    steps = [
        ("Contrôles préalables", "TR_20_CTRL_Staging.ktr", [("STG_BATCH_ID", "${STG_BATCH_ID}"), ("DW_BATCH_ID", "${DW_BATCH_ID}")]),
        ("Nettoyer Filières", "TR_21_QUAL_Filieres.ktr", std),
        ("Nettoyer Périodes", "TR_22_QUAL_Periodes.ktr", std),
        ("Nettoyer Étudiants", "TR_23_QUAL_Etudiants.ktr", std),
        ("Nettoyer Modules", "TR_24_QUAL_Modules.ktr", std),
        ("Nettoyer Inscriptions", "TR_25_QUAL_Inscriptions.ktr", std),
        ("Nettoyer Notes CC/TP", "TR_26_QUAL_Notes_CC_TP.ktr", std),
        ("Nettoyer Assiduité", "TR_27_QUAL_Assiduite.ktr", std),
        ("Nettoyer Examens", "TR_28_QUAL_Examens_Finaux.ktr", std),
        ("Dimension Filière", "TR_31_DIM_Filiere.ktr", std),
        ("Dimension Période", "TR_32_DIM_Periode.ktr", std),
        ("Dimension Étudiant", "TR_33_DIM_Etudiant.ktr", std),
        ("Dimension Module", "TR_34_DIM_Module.ktr", std),
        ("Fait Performance Module", "TR_40_FAIT_Performance_Module.ktr", std),
        ("Fait Résultat Semestre", "TR_41_FAIT_Resultat_Semestre.ktr", std),
    ]
    fail = j.trans("Clore le lot DW en échec", TR + "TR_10_DW_Lot.ktr",
                   [("ACTION", "FAILED"), ("STG_BATCH_ID", "${STG_BATCH_ID}"), ("DW_BATCH_ID", "${DW_BATCH_ID}"),
                    ("DETAIL", "echec d'une etape du job maitre (voir journal Kitchen)")], 6, 7)
    ab = j.abort("Arrêt : chargement DW en échec", "Chargement DW en echec: lot FAILED, relancer le job (nouveau lot, upserts)", 8, 7)
    j.hop(fail, ab, "always")
    prev = ev
    pos = [(5, 2), (6, 2), (7, 2), (8, 2), (9, 2), (5, 3), (6, 3), (7, 3), (8, 3), (5, 4), (6, 4), (7, 4), (8, 4), (5, 5), (6, 5)]
    for (name, f, p), (c, r) in zip(steps, pos):
        n = j.trans(name, TR + f, p, c, r)
        j.hop(prev, n, "fail" if prev == ev else "ok")
        j.hop(n, fail, "fail")
        prev = n
    sim = j.eval_var("Incident simulé ?", "${SIMULATE_FAILURE}", "Y", 7, 5)
    j.hop(prev, sim)
    fsim = j.trans("Clore le lot DW (incident simulé)", TR + "TR_10_DW_Lot.ktr",
                   [("ACTION", "FAILED"), ("STG_BATCH_ID", "${STG_BATCH_ID}"), ("DW_BATCH_ID", "${DW_BATCH_ID}"),
                    ("DETAIL", "incident simule (SIMULATE_FAILURE=Y) apres chargement des faits")], 7, 6)
    j.hop(sim, fsim)
    j.hop(fsim, ab, "always")
    val = j.trans("Contrôles de réconciliation", TR + "TR_90_CTRL_Reconciliation.ktr",
                  [("STG_BATCH_ID", "${STG_BATCH_ID}"), ("DW_BATCH_ID", "${DW_BATCH_ID}"), ("CTRL_MODE", "LOAD")], 8, 5)
    cl = j.trans("Clore le lot DW", TR + "TR_10_DW_Lot.ktr",
                 [("ACTION", "COMPLETE"), ("STG_BATCH_ID", "${STG_BATCH_ID}"), ("DW_BATCH_ID", "${DW_BATCH_ID}")], 9, 5)
    lgf = j.write_log("Journal de clôture", "CampusPulse ETL", "Lot DW ${DW_BATCH_ID} (staging ${STG_BATCH_ID}) clos: ${DW_STATUS}", 10, 5)
    ok = j.success("Fin : DW chargé", 11, 5)
    j.hop(sim, val, "fail")
    j.hop(val, cl)
    j.hop(val, fail, "fail")
    j.hop(cl, lgf)
    j.hop(lgf, ok)
    ab0 = j.abort("Arrêt : initialisation", "Echec du staging ou de l'ouverture du lot DW", 4, 3)
    for x in (mk, sg, ini):
        j.hop(x, ab0, "fail")
    j.hop(cl, ab, "fail")
    j.note("Ordre : initialisation -> staging (rejouable seul) -> lot DW -> contrôles préalables -> nettoyage des 8 sources "
           "-> dimensions -> faits -> réconciliation -> clôture. Le rejeu du staging (lot P3.2) et celui du DW (lot P3.3) "
           "sont indépendants.", 0, -0.1, 900, 45)
    j.note("Gestion des erreurs : toute étape en échec met le lot DW en FAILED puis arrête le job. La relance ouvre un "
           "nouveau lot ; dimensions et faits sont chargés par Insert/Update sur les clés UNIQUE : aucun doublon.",
           0, 6.6, 760, 45, (255, 228, 225))
    return j


# =================================================================== MAIN
def main():
    TR_DIR.mkdir(parents=True, exist_ok=True)
    JOB_DIR.mkdir(parents=True, exist_ok=True)
    trans = [tr_stg_hash(), tr_stg_resolve(), tr_lot(), tr_ctrl_pre(), tr_qual_filieres(), tr_qual_periodes(),
             tr_qual_etudiants(), tr_qual_modules(), tr_qual_inscriptions(), tr_qual_notes(), tr_qual_assiduite(),
             tr_qual_examens(), *dims(), tr_fact_perf(), tr_fact_res(), tr_ctrl_dw()]
    for t in trans:
        (TR_DIR / f"{t.name}.ktr").write_text(t.xml(), encoding="utf-8")
    for j in (job_staging(), job_master()):
        (JOB_DIR / f"{j.name}.kjb").write_text(j.xml(), encoding="utf-8")
    print(f"{len(trans)} transformations et 2 jobs generes.")


if __name__ == "__main__":
    main()
