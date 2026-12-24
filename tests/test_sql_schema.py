"""Tests du schema CampusPulseDW (necessitent sqlcmd et la base creee par run_ddl.ps1).
Aucune donnee n'est ecrite: uniquement des lectures de catalogues."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "02_SQL_Server"
pytestmark = pytest.mark.skipif(shutil.which("sqlcmd") is None, reason="sqlcmd absent")


def q(sql, db="CampusPulseDW"):
    out = subprocess.run(["sqlcmd", "-S", "localhost", "-d", db, "-E", "-C", "-b", "-h", "-1", "-W", "-s", "|", "-Q",
                          "SET NOCOUNT ON; " + sql], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    return [l for l in out.stdout.splitlines() if l.strip()]


def scalar(sql, db="CampusPulseDW"):
    return q(sql, db)[0].strip()


@pytest.fixture(scope="module", autouse=True)
def db_exists():
    if scalar("SELECT COUNT(*) FROM sys.databases WHERE name='CampusPulseDW'", "master") != "1":
        pytest.skip("CampusPulseDW non creee")


def test_object_counts():
    assert scalar("SELECT COUNT(*) FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id WHERE s.name IN ('stg','dw','etl')") == "19"
    assert scalar("SELECT COUNT(*) FROM sys.views v JOIN sys.schemas s ON s.schema_id=v.schema_id WHERE s.name='dw'") == "9"
    assert scalar("SELECT COUNT(*) FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id WHERE s.name='stg'") == "8"


def test_every_table_has_pk_and_business_tables_empty():
    assert scalar("SELECT COUNT(*) FROM sys.tables t WHERE SCHEMA_NAME(t.schema_id) IN ('stg','dw','etl') AND NOT EXISTS "
                  "(SELECT 1 FROM sys.key_constraints k WHERE k.parent_object_id=t.object_id AND k.type='PK')") == "0"
    rows = q("SELECT SCHEMA_NAME(t.schema_id)+'.'+t.name+'|'+CONVERT(varchar(20),SUM(p.rows)) FROM sys.tables t "
             "JOIN sys.partitions p ON p.object_id=t.object_id AND p.index_id IN (0,1) "
             "WHERE SCHEMA_NAME(t.schema_id) IN ('stg','dw','etl') GROUP BY t.schema_id, t.name")
    assert len(rows) == 19
    # Avant chargement Pentaho toutes les tables sont vides. Apres chargement, seules stg/dw/etl peuvent contenir des lignes.
    if all(r.endswith("|0") for r in rows):
        return
    pytest.skip("Des donnees ont ete chargees (Pentaho): test d'etat initial non applicable")


def test_constraints_trusted_and_enabled():
    assert scalar("SELECT COUNT(*) FROM (SELECT is_disabled d, is_not_trusted t FROM sys.check_constraints UNION ALL "
                  "SELECT is_disabled, is_not_trusted FROM sys.foreign_keys) c WHERE d=1 OR t=1") == "0"


def test_grain_and_replay_protection_exist():
    names = {r.strip() for r in q("SELECT name FROM sys.key_constraints WHERE type='UQ' UNION SELECT name FROM sys.indexes WHERE is_unique=1")}
    for n in ("UQ_FactPerf_Grain", "UQ_FactRes_Inscription", "UQ_FactPred_Grain", "UQ_DimEtudiant_Code",
              "UQ_DimModule_Code", "UQ_DimFiliere_Code", "UQ_DimPeriode_Code", "UX_BatchExec_SuccessSourceSet"):
        assert n in names, n


def test_ten_fact_to_dimension_foreign_keys():
    assert scalar("SELECT COUNT(*) FROM sys.foreign_keys f JOIN sys.tables t ON t.object_id=f.parent_object_id AND t.name LIKE 'Fact%' "
                  "JOIN sys.tables r ON r.object_id=f.referenced_object_id AND r.name LIKE 'Dim%'") == "10"


def test_no_dimension_to_dimension_foreign_key():
    assert scalar("SELECT COUNT(*) FROM sys.foreign_keys f JOIN sys.tables t ON t.object_id=f.parent_object_id AND t.name LIKE 'Dim%' "
                  "JOIN sys.tables r ON r.object_id=f.referenced_object_id AND r.name LIKE 'Dim%'") == "0"


def test_all_views_selectable_and_ml_views_have_no_leakage():
    for v in ("vw_PerformanceModule", "vw_ResultatSemestre", "vw_Assiduite", "vw_ML_Historique_Features", "vw_ML_Historique_Cibles",
              "vw_ML_Modules_PreExamen", "vw_ML_S5_Features", "vw_Predictions", "vw_Predictions_Courantes"):
        q(f"SELECT TOP 0 * FROM dw.{v}")
    forbidden = ("NoteExamen", "NoteFinale", "MoyenneSemestre", "Decision", "Cible", "SommeNotes")
    for v in ("vw_ML_Historique_Features", "vw_ML_Modules_PreExamen", "vw_ML_S5_Features"):
        cols = q(f"SELECT name FROM sys.columns WHERE object_id=OBJECT_ID('dw.{v}')")
        assert cols and not [c for c in cols if any(f.lower() in c.lower() for f in forbidden)], v
    cols = {c.strip() for c in q("SELECT name FROM sys.columns WHERE object_id=OBJECT_ID('dw.vw_ML_Historique_Cibles')")}
    assert {"IDInscription", "Cible_Eligible", "Cible_Decision", "Cible_MoyenneSemestre"} == cols
    f = {c.strip() for c in q("SELECT name FROM sys.columns WHERE object_id=OBJECT_ID('dw.vw_ML_Historique_Features')")}
    s5 = {c.strip() for c in q("SELECT name FROM sys.columns WHERE object_id=OBJECT_ID('dw.vw_ML_S5_Features')")}
    assert f == s5


def test_ddl_scripts_rerunnable_and_safe():
    text = {p.name: p.read_text(encoding="ascii") for p in SQL_DIR.glob("*.sql")}
    assert len(text) == 9
    for name, t in text.items():
        body = re.sub(r"--.*", "", t)
        assert not re.search(r"\bDROP\s+DATABASE\b", body, re.I), name
        assert not re.search(r"\bTRUNCATE\b", body, re.I), name
        assert not re.search(r"\bINSERT\s+(INTO\s+)?\[?(stg|dw)\b", body, re.I), name
        assert not re.search(r"password|pwd\s*=", body, re.I), name
        assert not re.search(r"\bDROP\s+(TABLE|VIEW|SCHEMA)\b", body, re.I), name
    ps = (SQL_DIR / "run_ddl.ps1").read_text(encoding="utf-8")
    assert not re.search(r"-P\s", ps) and "-E" in ps and "-b" in ps


def test_validation_script_second_run_ok():
    r = subprocess.run(["sqlcmd", "-S", "localhost", "-d", "CampusPulseDW", "-E", "-C", "-b", "-v", "ExpectEmpty=0",
                        "-i", str(SQL_DIR / "09_validation_schema.sql")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout
    assert "FAIL" not in r.stdout
