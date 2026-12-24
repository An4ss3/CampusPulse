"""Read-only adapters and shared pre-exam feature engineering."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import runpy

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
ID = "IDInscription"
PERIOD = "NumeroSemestre"
STUDENT = "CodeEtudiant"
TARGET = "DecisionHistorique"
AVERAGE = "MoyenneSemestre"
ELIGIBLE = "CibleEligible"
CATEGORICAL = ["CodeFiliere", "TypeBac"]
NUMERIC = [
    "MoyenneCC", "MoyenneTP", "MinCC", "MaxCC", "DispersionCC",
    "MinTP", "MaxTP", "DispersionTP", "TauxAbsence", "NbModules",
    "CCManquants", "TPManquants", "AssiduiteManquante",
]
FEATURES = NUMERIC + CATEGORICAL
KEYS = [ID, STUDENT, "CodePeriode", PERIOD]
MODULES = [ID, "CodePeriode", "CodeModule", "Coefficient", "NoteCC", "NoteTP", "NbSeances", "NbAbsences"]
CLASSES = ["Non admis", "Admis"]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_inputs():
    audit_path = ROOT / "01_Analyse" / "audit_sources.py"
    rules = runpy.run_path(str(audit_path))
    source_paths = [ROOT / "00_sources" / spec["file"] for spec in rules["SOURCES"].values()]
    hashes = {p.name: sha256(p) for p in source_paths}
    sources = rules["load_all"]()
    sim = rules["simulate"]({name: sources[name]["rows"] for name in rules["ORDER"]})
    if hashes != {p.name: sha256(p) for p in source_paths}:
        raise ValueError("Un classeur a changé pendant l’extraction locale.")
    rows = pd.DataFrame(sim["results"])
    rows[PERIOD] = rows["CodeSemestre"].str.removeprefix("S").astype(int)
    rows["TypeBac"] = rows[STUDENT].map(
        {key: val.get("TypeBac") for key, val in sim["dims"]["etudiants"].items()}
    )
    base = rows[KEYS + CATEGORICAL + ["NbModulesAttendus"]]
    modules = pd.DataFrame(sim["perf"])[MODULES]
    labels = rows.loc[rows["Historique"], [ID, ELIGIBLE, TARGET, AVERAGE]]

    # Check the source timestamps independently of the predictors.
    period_by_id = rows.set_index(ID)[PERIOD].to_dict()
    grouped_dates = {}
    for source, field in [("Notes_CC_TP", "DateSaisie"), ("Assiduite", "DateMAJ"),
                          ("Examens_Finaux", "DateExamen")]:
        by_period = {}
        for row in sources[source]["rows"]:
            period = period_by_id.get(row[ID])
            if period is not None:
                date = rules["to_date"](row[field])
                if date is None:
                    raise ValueError(f"Date source inutilisable: {source} / {row[ID]}.")
                by_period.setdefault(period, []).append(date)
        grouped_dates[source] = by_period
    exams = grouped_dates["Examens_Finaux"]
    snapshots = {}
    for p in range(1, 6):
        latest = max(grouped_dates["Notes_CC_TP"][p] + grouped_dates["Assiduite"][p])
        if (p < 5 and latest >= min(exams[p])) or (p == 5 and p in exams):
            raise ValueError(f"Chronologie pré-examen non confirmée pour S{p}.")
        snapshots[f"S{p}"] = latest.isoformat()
    meta = {"mode": "local", "workbooks_sha256": hashes, "audit_sha256": sha256(audit_path),
            "latest_pre_exam_source_date": snapshots}
    return base, modules, labels, meta


def sql_inputs(server):
    import pyodbc

    if not re.fullmatch(r"[A-Za-z0-9_.\\,:-]+", server):
        raise ValueError("Nom du serveur SQL non valide.")
    connection_string = (
        f"Driver={{ODBC Driver 18 for SQL Server}};Server={server};Database=CampusPulseDW;"
        "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;APP=CampusPulse Data Mining;"
    )
    cols = ", ".join(KEYS + CATEGORICAL + ["NbModulesAttendus"])
    conn = pyodbc.connect(connection_string, timeout=10, autocommit=True)
    try:
        conn.timeout = 60
        cursor = conn.cursor()

        def read(query):
            cursor.execute(query)
            return pd.DataFrame.from_records(
                [tuple(row) for row in cursor.fetchall()], columns=[d[0] for d in cursor.description]
            )

        history = read(f"SELECT {cols} FROM dw.vw_ML_Historique_Features")
        s5 = read(f"SELECT {cols} FROM dw.vw_ML_S5_Features")
        if not history[PERIOD].isin([1, 2, 3, 4]).all() or not s5[PERIOD].eq(5).all():
            raise ValueError("Les vues historiques et S5 ne respectent pas le découpage temporel.")
        base = pd.concat([history, s5], ignore_index=True)
        modules = read(f"SELECT {', '.join(MODULES)} FROM dw.vw_ML_Modules_PreExamen")
        labels = read(f"""SELECT {ID}, Cible_Eligible AS {ELIGIBLE},
                         Cible_Decision AS {TARGET}, Cible_MoyenneSemestre AS {AVERAGE}
                         FROM dw.vw_ML_Historique_Cibles""")
    finally:
        conn.close()
    extracts = {
        name: hashlib.sha256(frame.sort_values(order).to_csv(index=False).encode("utf-8")).hexdigest()
        for name, frame, order in [("base", base, [ID]), ("modules", modules, [ID, "CodeModule"]),
                                   ("targets", labels, [ID])]
    }
    return base, modules, labels, {"mode": "sql", "server": server, "extract_sha256": extracts}


def _feature_row(group):
    """Aggregate observed values without imputation or inputs from the targets."""
    row = {"NbModules": len(group)}
    for mark in ["CC", "TP"]:
        notes = group[f"Note{mark}"]
        weights = group.loc[notes.notna(), "Coefficient"]
        observed = notes.dropna()
        row.update({
            f"Moyenne{mark}": np.average(observed, weights=weights) if len(observed) else np.nan,
            f"Min{mark}": observed.min(), f"Max{mark}": observed.max(),
            f"Dispersion{mark}": observed.std(ddof=0),
            f"{mark}Manquants": int(notes.isna().sum()),
        })
    valid = group.dropna(subset=["NbSeances", "NbAbsences"])
    row["TauxAbsence"] = valid["NbAbsences"].sum() / valid["NbSeances"].sum() if len(valid) else np.nan
    row["AssiduiteManquante"] = len(group) - len(valid)
    return row


def build_dataset(base, modules, targets):
    """Validate source grain, eligibility and coverage before constructing splits."""
    if (base[KEYS].isna().any().any() or base[ID].duplicated().any()
            or base.duplicated([STUDENT, "CodePeriode"]).any()):
        raise ValueError("Le grain attendu est une inscription unique par étudiant-période.")
    if base.groupby(PERIOD).size().to_dict() != dict.fromkeys(range(1, 6), 240):
        raise ValueError("DW incomplet ou source inattendue: 240 inscriptions attendues par semestre.")
    if base.groupby(PERIOD)["CodePeriode"].nunique().ne(1).any() or base["CodePeriode"].nunique() != 5:
        raise ValueError("Correspondance ambiguë entre les codes période et S1 à S5.")
    mod = modules[MODULES].copy()
    if (mod[[ID, "CodePeriode", "CodeModule"]].isna().any().any()
            or mod.duplicated([ID, "CodeModule"]).any() or set(mod[ID]) != set(base[ID])
            or not mod["CodePeriode"].eq(mod[ID].map(base.set_index(ID)["CodePeriode"])).all()):
        raise ValueError("Couverture, période ou unicité des modules non conforme.")
    for col in MODULES[3:]:
        mod[col] = pd.to_numeric(mod[col], errors="raise").astype(float)
        if np.isinf(mod[col]).any():
            raise ValueError(f"Valeur infinie: {col}.")
    if (not mod["Coefficient"].gt(0).all()
            or any(not mod[c].dropna().between(0, 20).all() for c in ["NoteCC", "NoteTP"])
            or not mod["NbSeances"].dropna().gt(0).all() or not mod["NbAbsences"].dropna().ge(0).all()
            or mod["NbAbsences"].gt(mod["NbSeances"]).any()):
        raise ValueError("Coefficient, note ou assiduité hors limites après application des règles ETL.")
    grouped = pd.DataFrame.from_dict(
        {iid: _feature_row(group) for iid, group in mod.groupby(ID)}, orient="index"
    ).rename_axis(ID).reset_index()
    features = base.merge(grouped, on=ID, validate="one_to_one")
    if not features["NbModules"].eq(features["NbModulesAttendus"]).all():
        raise ValueError("Des modules attendus sont absents de l’extraction.")
    for col in CATEGORICAL:
        features[col] = features[col].astype(object).where(features[col].notna(), np.nan)
    hist_ids = set(features.loc[features[PERIOD].lt(5), ID])
    if targets[ID].duplicated().any() or set(targets[ID]) != hist_ids or not targets[ELIGIBLE].isin([0, 1]).all():
        raise ValueError("Cibles historiques incomplètes, non uniques ou présentes en S5.")
    target = targets.copy()
    target[AVERAGE] = pd.to_numeric(target[AVERAGE], errors="raise").astype(float)
    eligible = target[ELIGIBLE].eq(1)
    valid = target.loc[eligible]
    incoherent = valid[TARGET].ne(np.where(valid[AVERAGE].ge(12), "Admis", "Non admis"))
    # SQL stores the numeric target rounded to eight decimals; the class uses exact weighted sums.
    at_rounding_boundary = valid[AVERAGE].eq(12) & valid[TARGET].eq("Non admis")
    if (target.loc[~eligible, [TARGET, AVERAGE]].notna().any().any()
            or not valid[AVERAGE].between(0, 20).all()
            or not valid[TARGET].isin(CLASSES).all()
            or (incoherent & ~at_rounding_boundary).any()):
        raise ValueError("Moyenne, décision ou éligibilité incompatible avec la cible du DW.")
    return features[KEYS + FEATURES].merge(target, on=ID, how="left", validate="one_to_one").sort_values(
        [PERIOD, ID], ignore_index=True
    )


def compare_datasets(local, dw):
    """Return field-level disagreements including absent inscriptions and values."""
    left, right = local.set_index(ID), dw.set_index(ID)
    diff = [(str(i), "IDInscription", side, "présent/absent")
            for side, ids in [("local", left.index.difference(right.index)), ("sql", right.index.difference(left.index))]
            for i in ids]
    common = left.index.intersection(right.index)
    for col in left.columns:
        a, b = left.loc[common, col], right.loc[common, col]
        if col in NUMERIC + [AVERAGE]:
            equal = np.isclose(a.astype(float), b.astype(float), atol=5.1e-9, rtol=0, equal_nan=True)
        else:
            equal = a.astype(object).fillna("").eq(b.astype(object).fillna("")).to_numpy()
        diff.extend((str(i), col, a.loc[i], b.loc[i]) for i in common[~equal])
    return pd.DataFrame(diff, columns=[ID, "Champ", "Local", "DW"])
