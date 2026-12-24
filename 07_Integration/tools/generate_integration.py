"""Genere les fichiers Pentaho de reintegration des predictions (07_Integration).

Reutilise la bibliotheque XML et la connexion JDBC Windows validees en B1 (03_Pentaho_ETL/tools/kettle_xml.py).
Execution: .venv\\Scripts\\python.exe 07_Integration\\tools\\generate_integration.py
"""
from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "03_Pentaho_ETL" / "tools"))
from kettle_xml import Job, Trans, cond_eq, cond_null, e  # noqa: E402

OUT = ROOT / "07_Integration"
BLUE, GREEN, RED = (220, 235, 255), (225, 245, 225), (255, 228, 225)
COLS = ["IDInscription", "PredictionRunID", "ModelName", "ModelVersion", "DatePrediction", "ClassePredite",
        "ProbabiliteAdmis", "ScoreConfiance", "MoyennePredite", "IsPredit"]
HEADER = ",".join(COLS)
P_CSV = ("CSV_FILE", "${Internal.Transformation.Filename.Directory}/../06_DataMining/predictions/sql/predictions_s5.csv",
         "Export definitif des predictions S5 (mode SQL)")
P_LOT = ("PRED_BATCH_ID", "0", "BatchID du lot PREDICTIONS RUNNING")
REJ = ["BatchID", "SourceName", "SourceFile", "SourceRowNumber", "BusinessKey", "ColumnName", "RawValue", "RuleCode",
       "Action", "Description"]


def s(x):
    return '"' + x.replace("\\", "\\\\").replace('"', '\\"') + '"'


def blank(f):
    return f"({f} == null || {f}.trim().length() == 0)"


NUM = r'"[0-9]+(\\.[0-9]+)?"'


def num(f):
    return f"(!{blank(f)} && {f}.trim().matches({NUM}))"


def bd(f):
    return f"new java.math.BigDecimal({f}.trim())"


def in01(f):
    return f"({num(f)} && {bd(f)}.compareTo(java.math.BigDecimal.ONE) <= 0)"


# ---------------------------------------------------------------- TR_31 empreinte
def tr_hash():
    t = Trans("TR_31_Pred_Empreinte_Export", "SHA-256 natif de l'export CSV des predictions; publie PRED_CSV_SHA256.", [P_CSV])
    body = ("    <include>N</include><include_field/><rownum>N</rownum><addresultfile>N</addresultfile>"
            "<IsIgnoreEmptyFile>N</IsIgnoreEmptyFile><IsIgnoreMissingPath>N</IsIgnoreMissingPath><rownum_field/><encoding/>"
            f"<file><name>{e('${CSV_FILE}')}</name><filemask/><exclude_filemask/><file_required>Y</file_required>"
            "<include_subfolders>N</include_subfolders></file><fields><field><name>Contenu</name><element_type>content</element_type>"
            "<type>Binary</type><format/><currency/><decimal/><group/><length>-1</length><precision>-1</precision>"
            "<trim_type>none</trim_type><repeat>N</repeat></field></fields><limit>0</limit><IsInFields>N</IsInFields>"
            "<DynamicFilenameField/><shortFileFieldName>NomFichier</shortFileFieldName><pathFieldName/><hiddenFieldName/>"
            "<lastModificationTimeFieldName/><uriNameFieldName/><rootUriNameFieldName/><extensionFieldName/>")
    a = t.step("Lire l'export CSV (octets)", "LoadFileInput", body, 0, 1)
    b = t.step("Calculer SHA-256 de l'export", "CheckSum",
               "    <checksumtype>SHA-256</checksumtype><resultfieldName>Empreinte</resultfieldName><resultType>hexadecimal</resultType>"
               "<compatibilityMode>N</compatibilityMode><oldChecksumBehaviour>N</oldChecksumBehaviour><fieldSeparatorString/>"
               "<fields><field><name>Contenu</name></field></fields>", 1, 1)
    c = t.select("Garder l'empreinte", [("Empreinte", None), ("NomFichier", None)], 2, 1)
    lg = t.log("Journaliser l'empreinte", ["NomFichier", "Empreinte"], 3, 2)
    d = t.set_vars("Publier PRED_CSV_SHA256", [("Empreinte", "PRED_CSV_SHA256"), ("NomFichier", "PRED_CSV_NAME")], 3, 1)
    t.chain(a, b, c, d)
    t.hop(c, lg)
    t.note("Clé de rejeu des prédictions = empreinte SHA-256 du fichier exporté (et non la date d'exécution) : "
           "le même export n'est jamais chargé deux fois.", 0, 0, 700, 40, BLUE)
    return t


# ---------------------------------------------------------------- TR_32 lot
LOT_SQL = r"""
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @action varchar(10)=?, @csv varchar(128)=?, @file nvarchar(260)=?, @batch int=?, @detail nvarchar(400)=?;
DECLARE @job nvarchar(100)=N'P4_INTEGRATION_PREDICTIONS', @status varchar(10), @dw int, @hash char(64);
IF @csv IS NULL OR LEN(@csv)<>64 OR @csv COLLATE Latin1_General_100_BIN2 LIKE '%[^0-9a-f]%'
    THROW 51030, 'Empreinte de l''export invalide.', 1;
SET @hash = LOWER(CONVERT(char(64), HASHBYTES('SHA2_256', 'CampusPulse/PREDICTIONS/v1:' + @csv), 2));
SELECT @dw = MAX(BatchID) FROM etl.BatchExecution WHERE JobName=N'P3.3_DW_COMPLET' AND Status=N'SUCCESS';
IF @dw IS NULL THROW 51031, 'Aucun lot DW SUCCESS: chargement des predictions impossible.', 1;
DECLARE @histo varchar(40) = CONCAT((SELECT CHECKSUM_AGG(BINARY_CHECKSUM(*)) FROM dw.FactResultatSemestre), '/',
                                   (SELECT CHECKSUM_AGG(BINARY_CHECKSUM(*)) FROM dw.FactPerformanceModule));
BEGIN TRANSACTION;
IF @action='INIT'
BEGIN
    SET @batch=NULL;
    SELECT @batch=BatchID FROM etl.BatchExecution WITH (UPDLOCK, HOLDLOCK)
    WHERE BatchType=N'PREDICTIONS' AND SourceSetHash=@hash AND Status=N'SUCCESS';
    IF @batch IS NOT NULL SET @status='SKIPPED';
    ELSE
    BEGIN
        INSERT etl.BatchExecution (JobName, BatchType, SourceSetHash, Status, Message)
        VALUES (@job, N'PREDICTIONS', @hash, N'RUNNING',
                CONCAT('CSV_SHA256=', @csv, '; FICHIER=', @file, '; DW_BATCH_ID=', @dw, '; HISTO_CHECKSUM=', @histo, '; en cours'));
        SET @batch=CONVERT(int, SCOPE_IDENTITY());
        SET @status='RUNNING';
    END
END
ELSE IF @action IN ('COMPLETE','FAILED')
BEGIN
    IF NOT EXISTS (SELECT 1 FROM etl.BatchExecution WITH (UPDLOCK, HOLDLOCK)
                   WHERE BatchID=@batch AND JobName=@job AND SourceSetHash=@hash AND Status=N'RUNNING')
        THROW 51032, 'Le lot PREDICTIONS n''est pas RUNNING.', 1;
    DECLARE @nqc int=(SELECT COUNT(*) FROM etl.QualityControl WHERE BatchID=@batch),
            @nfail int=(SELECT COUNT(*) FROM etl.QualityControl WHERE BatchID=@batch AND Status=N'FAIL'),
            @n int=(SELECT COUNT(*) FROM dw.FactPrediction WHERE LoadBatchID=@batch);
    SET @status = CASE WHEN @action='COMPLETE' AND @nqc>0 AND @nfail=0 THEN 'SUCCESS' ELSE 'FAILED' END;
    UPDATE etl.BatchExecution SET Status=@status, EndedAt=SYSUTCDATETIME(),
        Message=LEFT(CONCAT(REPLACE(Message, '; en cours', ''), '; lignes=', @n, '; controles=', @nqc, '; echecs=', @nfail,
             CASE WHEN @status='FAILED' THEN '; ECHEC: ' + ISNULL(NULLIF(@detail, ''), 'voir journal Kitchen') ELSE '; predictions chargees' END), 1000)
    WHERE BatchID=@batch;
END
ELSE THROW 51033, 'Action inconnue.', 1;
COMMIT TRANSACTION;
SELECT @batch AS PredBatchID, CAST(@status AS varchar(10)) AS PredStatus,
       CAST(CONCAT('PRED_RESULT=', @status, '|', @batch, '|DW=', @dw) AS varchar(100)) AS PredResult;
"""


def tr_lot():
    t = Trans("TR_32_Pred_Lot", "Ouvre, clot ou met en echec le lot PREDICTIONS (rejeu par empreinte de l'export).",
              [("ACTION", "INIT", "INIT, COMPLETE ou FAILED"), ("PRED_CSV_SHA256", "", "SHA-256 de l'export"),
               ("PRED_CSV_NAME", "", "Nom du fichier"), P_LOT, ("DETAIL", "", "Motif d'echec")])
    g = t.get_vars("Lire les paramètres du lot", [("Action", "${ACTION}", "String"), ("Csv", "${PRED_CSV_SHA256}", "String"),
                                                  ("Fichier", "${PRED_CSV_NAME}", "String"),
                                                  ("BatchIn", "${PRED_BATCH_ID}", "Integer"), ("Detail", "${DETAIL}", "String")], 0, 1)
    q = t.table_input("Gérer le lot PREDICTIONS", LOT_SQL, 1, 1, lookup=g, each_row=True)
    lg = t.log("Journaliser le résultat", ["PredResult"], 2, 1)
    sv = t.set_vars("Publier PRED_BATCH_ID et PRED_STATUS", [("PredBatchID", "PRED_BATCH_ID"), ("PredStatus", "PRED_STATUS")], 3, 1)
    f = t.filter("Clôture en échec ?", cond_eq("PredStatus", "FAILED"), "Signaler l'échec du lot", None, 4, 1)
    t.chain(g, q, lg, sv)
    t.hop(sv, f)
    t.abort("Signaler l'échec du lot", "Lot PREDICTIONS clos en FAILED", 4, 2)
    t.note("Lot BatchType = PREDICTIONS, clé SHA-256('CampusPulse/PREDICTIONS/v1:' + empreinte de l'export). Même export déjà "
           "SUCCESS -> SKIPPED. Le lot mémorise le lot DW de référence et une empreinte des faits historiques, "
           "recontrôlée après chargement.", 0, 0, 860, 45, BLUE)
    return t


# ---------------------------------------------------------------- TR_30 chargement
def tr_load():
    t = Trans("TR_30_Load_Predictions",
              "Valide l'export CSV des predictions S5, resout les cles substituts et alimente dw.FactPrediction (tout ou rien).",
              [P_CSV, P_LOT])
    fields = "".join(f"<field><name>{c}</name><type>String</type><format/><currency/><decimal/><group/><length>-1</length>"
                     "<precision>-1</precision><trim_type>none</trim_type></field>" for c in COLS)
    body = (f"    <filename>{e('${CSV_FILE}')}</filename><filename_field/><rownum_field>NumLigne</rownum_field>"
            "<include_filename>N</include_filename><separator>,</separator><enclosure>\"</enclosure><header>Y</header>"
            "<buffer_size>50000</buffer_size><lazy_conversion>N</lazy_conversion><add_filename_result>N</add_filename_result>"
            f"<parallel>N</parallel><newline_possible>N</newline_possible><encoding>UTF-8</encoding><fields>{fields}</fields>")
    a = t.step("Lire l'export CSV", "CsvInput", body, 0, 1)
    gv = t.get_vars("Paramètres du lot", [("PredBatchID", "${PRED_BATCH_ID}", "Integer"), ("Fichier", "${CSV_FILE}", "String")], 1, 1)
    so = t.sort("Trier par inscription", ["IDInscription", "NumLigne"], 2, 1)
    gb = t.group_by("Repérer 1re occurrence", ["IDInscription"], [("Premiere", "NumLigne", "MIN", ""), ("NbOcc", "NumLigne", "COUNT_ANY", "")],
                    3, 1, all_rows=True)
    l1 = t.db_lookup("Rechercher l'inscription (FactResultatSemestre)", "dw", "FactResultatSemestre",
                     [("IDInscription", "IDInscription")],
                     [("EtudiantKey", "EtudiantKey", "Integer"), ("FiliereKey", "FiliereKey", "Integer"),
                      ("PeriodeKey", "PeriodeKey", "Integer")], 4, 1)
    l2 = t.db_lookup("Rechercher la période", "dw", "DimPeriode", [("PeriodeKey", "PeriodeKey")],
                     [("CodeSemestre", "CodeSemestre", "String"), ("Statut", "StatutPeriode", "String")], 5, 1)
    t.chain(a, gv, so, gb, l1, l2)
    p, sc, cl = "ProbabiliteAdmis", "ScoreConfiance", "ClassePredite"
    tol = 'new java.math.BigDecimal("0.0000015")'
    score_def = (f'({bd(sc)}.subtract("Admis".equals({cl}) ? {bd(p)} : java.math.BigDecimal.ONE.subtract({bd(p)})).abs()'
                 f'.compareTo({tol}) <= 0)')
    coh = (f'(("Admis".equals({cl}) && {bd(p)}.compareTo(new java.math.BigDecimal("0.5")) >= 0) || '
           f'("Non admis".equals({cl}) && {bd(p)}.compareTo(new java.math.BigDecimal("0.5")) <= 0))')
    rule = (
        f'NbOcc.longValue() > 1 && NumLigne.longValue() != Premiere.longValue() ? "PRED_DOUBLON" : '
        f'{" || ".join(blank(c) for c in COLS)} ? "PRED_CHAMP_OBLIGATOIRE" : '
        '!IDInscription.matches("INS_P[0-9]{4}S[0-9]+_[0-9]{4}") ? "PRED_ID_INVALIDE" : '
        'EtudiantKey == null ? "PRED_INSCRIPTION_INCONNUE" : '
        '(!"En_cours".equals(StatutPeriode) || !"S5".equals(CodeSemestre)) ? "PRED_HORS_S5" : '
        '!PredictionRunID.matches("[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}") ? "PRED_RUNID_INVALIDE" : '
        '!DatePrediction.matches("[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}") ? "PRED_DATE_INVALIDE" : '
        f'(!"Admis".equals({cl}) && !"Non admis".equals({cl})) ? "PRED_CLASSE_INVALIDE" : '
        f'!{in01(p)} ? "PRED_PROBABILITE_INVALIDE" : !{in01(sc)} ? "PRED_SCORE_INVALIDE" : '
        f'!{score_def} ? "PRED_SCORE_DEFINITION" : !{coh} ? "PRED_CLASSE_PROBABILITE" : '
        f'!({num("MoyennePredite")} && {bd("MoyennePredite")}.compareTo(new java.math.BigDecimal(20)) <= 0) ? "PRED_MOYENNE_HORS_BORNES" : '
        '!"1".equals(IsPredit.trim()) ? "PRED_ISPREDIT_INVALIDE" : null')
    col = ('Regle == null ? null : Regle.equals("PRED_DOUBLON") || Regle.startsWith("PRED_INSCRIPTION") || Regle.equals("PRED_HORS_S5") '
           '|| Regle.equals("PRED_ID_INVALIDE") ? "IDInscription" : Regle.equals("PRED_RUNID_INVALIDE") ? "PredictionRunID" : '
           'Regle.equals("PRED_DATE_INVALIDE") ? "DatePrediction" : Regle.equals("PRED_CLASSE_INVALIDE") || '
           'Regle.equals("PRED_CLASSE_PROBABILITE") ? "ClassePredite" : Regle.equals("PRED_PROBABILITE_INVALIDE") ? "ProbabiliteAdmis" : '
           'Regle.startsWith("PRED_SCORE") ? "ScoreConfiance" : Regle.equals("PRED_MOYENNE_HORS_BORNES") ? "MoyennePredite" : '
           'Regle.equals("PRED_ISPREDIT_INVALIDE") ? "IsPredit" : "*"')
    u = t.udje("Valider la ligne de prédiction", [
        ("Regle", rule, "String"), ("Colonne", col, "String"),
        ("Brut", 'IDInscription + "," + PredictionRunID + "," + ClassePredite + "," + ProbabiliteAdmis + "," + ScoreConfiance + "," + MoyennePredite',
         "String"),
    ], 6, 1)
    t.hop(l2, u)
    f = t.filter("Ligne valide ?", cond_null("Regle"), "Typer la prédiction", "Préparer le rejet", 7, 1)
    t.hop(u, f)
    # rejets
    r = t.udje("Préparer le rejet", [
        ("R_BatchID", "PredBatchID", "Integer"), ("R_SourceName", '"Predictions"', "String"),
        ("R_SourceFile", 'new java.io.File(Fichier).getName()', "String"),
        ("R_SourceRowNumber", "Long.valueOf(NumLigne.longValue() + 1)", "Integer"),
        ("R_BusinessKey", '(IDInscription == null ? "" : IDInscription) + "|" + (PredictionRunID == null ? "" : PredictionRunID)', "String"),
        ("R_ColumnName", "Colonne", "String"), ("R_RawValue", "Brut.length() > 500 ? Brut.substring(0, 500) : Brut", "String"),
        ("R_RuleCode", "Regle", "String"), ("R_Action", '"REJETER_LIGNE"', "String"),
        ("R_Description", '"Prediction rejetee par la validation de l\'export: " + Regle', "String"),
    ], 7, 3, copy=True)
    rs = t.select("Format RejectLog", [("R_" + c, c) for c in REJ], 8, 3)
    w = t.table_output("Écrire etl.RejectLog", "etl", "RejectLog", [(c, c) for c in REJ], 9, 3)
    t.chain(r, rs, w)
    cr = t.group_by("Compter les rejets", [], [("NbRejets", "R_RuleCode", "COUNT_ANY", "")], 8, 4, always_row=True)
    t.hop(r, cr)
    # lignes valides
    ty = t.udje("Typer la prédiction", [
        ("ProbVal", bd(p), "BigNumber"), ("ScoreVal", bd(sc), "BigNumber"), ("MoyenneVal", bd("MoyennePredite"), "BigNumber"),
        ("IsPreditVal", "Long.valueOf(1)", "Integer")], 8, 1, copy=True)
    cv = t.group_by("Compter les lignes valides", [], [("NbValides", "IDInscription", "COUNT_ANY", ""),
                                                      ("NbRuns", "PredictionRunID", "COUNT_DISTINCT", "")], 8, 2, always_row=True)
    t.hop(ty, cv)
    att = t.table_input("Compter les inscriptions S5 attendues",
                        "SELECT COUNT(*) AS NbS5 FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey = r.PeriodeKey "
                        "WHERE p.Statut = N'En_cours' AND r.IsHistorique = 0", 9, 5)
    hd = t.step("Lire l'en-tête du CSV", "LoadFileInput",
                "    <include>N</include><include_field/><rownum>N</rownum><addresultfile>N</addresultfile>"
                "<IsIgnoreEmptyFile>N</IsIgnoreEmptyFile><IsIgnoreMissingPath>N</IsIgnoreMissingPath><rownum_field/><encoding>UTF-8</encoding>"
                f"<file><name>{e('${CSV_FILE}')}</name><filemask/><exclude_filemask/><file_required>Y</file_required>"
                "<include_subfolders>N</include_subfolders></file><fields><field><name>Texte</name><element_type>content</element_type>"
                "<type>String</type><format/><currency/><decimal/><group/><length>-1</length><precision>-1</precision>"
                "<trim_type>none</trim_type><repeat>N</repeat></field></fields><limit>0</limit><IsInFields>N</IsInFields>"
                "<DynamicFilenameField/><shortFileFieldName/><pathFieldName/><hiddenFieldName/><lastModificationTimeFieldName/>"
                "<uriNameFieldName/><rootUriNameFieldName/><extensionFieldName/>", 10, 5)
    hu = t.udje("Contrôler l'en-tête", [("EnteteOK", f'Texte.split("\\\\r?\\\\n")[0].equals({s(HEADER)}) ? "O" : "N"', "String"),
                                        ("NbLignesFichier", 'Long.valueOf(Texte.trim().split("\\\\r?\\\\n").length - 1)', "Integer")],
                11, 5)
    hs = t.select("Garder le contrôle d'en-tête", [("EnteteOK", None), ("NbLignesFichier", None)], 12, 5)
    t.chain(hd, hu, hs)
    jg = t.step("Assembler les compteurs", "JoinRows",
                "    <directory>%%java.io.tmpdir%%</directory><prefix>gate</prefix><cache_size>500</cache_size><main/>"
                "<compare><condition><negated>N</negated><leftvalue/><function>=</function><rightvalue/></condition></compare>",
                10, 3)
    for x in (cr, cv, att, hs):
        t.hop(x, jg)
    gate = t.udje("Décider tout ou rien", [
        ("Verdict", '((NbRejets == null || NbRejets.longValue() == 0) && NbValides != null && NbValides.longValue() == NbS5.longValue() && NbRuns.longValue() == 1 && '
                    '"O".equals(EnteteOK) && NbLignesFichier.longValue() == NbValides.longValue()) ? "CHARGER" : "REFUSER"', "String"),
        ("Bilan", '"PRED_GATE=" + "rejets=" + NbRejets + "|valides=" + NbValides + "|attendues=" + NbS5 + "|runs=" + NbRuns + '
                  '"|entete=" + EnteteOK + "|lignes_fichier=" + NbLignesFichier', "String")], 11, 3, copy=True)
    t.hop(jg, gate)
    lgg = t.log("Journaliser le bilan", ["Bilan"], 12, 4)
    t.hop(gate, lgg)
    jm = t.step("Appliquer la décision", "JoinRows",
                "    <directory>%%java.io.tmpdir%%</directory><prefix>apply</prefix><cache_size>500</cache_size>"
                f"<main>{e('Typer la prédiction')}</main>"
                "<compare><condition><negated>N</negated><leftvalue/><function>=</function><rightvalue/></condition></compare>",
                11, 1)
    t.hop(ty, jm)
    gs = t.select("Garder le verdict", [("Verdict", None)], 12, 3)
    t.hop(gate, gs)
    t.hop(gs, jm)
    fv = t.filter("Export accepté ?", cond_eq("Verdict", "CHARGER"), "Convertir la date", "Refuser l'export", 12, 1)
    t.hop(jm, fv)
    t.abort("Refuser l'export", "Export de predictions refuse (rejets, effectif, en-tete ou RunID non conformes)", 12, 2)
    dt = t.select("Convertir la date", [(c, None) for c in ["IDInscription", "EtudiantKey", "FiliereKey", "PeriodeKey",
                                                            "PredictionRunID", "ModelName", "ModelVersion", "DatePrediction",
                                                            "ClassePredite", "ProbVal", "ScoreVal", "MoyenneVal", "IsPreditVal",
                                                            "PredBatchID"]],
                  13, 1, meta=[("DatePrediction", "Date", "yyyy-MM-dd HH:mm:ss")])
    up = t.insert_update("Insérer / mettre à jour dw.FactPrediction", "dw", "FactPrediction",
                         [("IDInscription", "IDInscription"), ("ModelVersion", "ModelVersion"), ("PredictionRunID", "PredictionRunID")],
                         [("EtudiantKey", "EtudiantKey", "Y"), ("FiliereKey", "FiliereKey", "Y"), ("PeriodeKey", "PeriodeKey", "Y"),
                          ("ModelName", "ModelName", "Y"), ("DatePrediction", "DatePrediction", "Y"),
                          ("ClassePredite", "ClassePredite", "Y"), ("ProbabiliteAdmis", "ProbVal", "Y"),
                          ("ScoreConfiance", "ScoreVal", "Y"), ("MoyennePredite", "MoyenneVal", "Y"),
                          ("IsPredit", "IsPreditVal", "Y"), ("LoadBatchID", "PredBatchID", "Y")], 14, 1)
    t.chain(fv, dt, up)
    t.note("Validation ligne à ligne : champs obligatoires, identifiant, doublon, inscription connue et ouverte en S5 "
           "(jamais historique), RunID et date, classe dans {Admis, Non admis}, probabilité et score dans [0;1], "
           "ScoreConfiance = P(Admis) si Admis sinon 1 - P(Admis), classe cohérente avec P(Admis) (seuil 0,5), moyenne dans [0;20].",
           0, -0.6, 980, 45, BLUE)
    t.note("Tout ou rien : les lignes valides ne sont chargées que si aucun rejet, effectif = inscriptions S5 du DW, "
           "un seul RunID et en-tête conforme. Sinon arrêt du job et rejets tracés dans etl.RejectLog.", 8, 5.6, 760, 40, RED)
    t.note("Insert/Update sur la clé UNIQUE (IDInscription, ModelVersion, PredictionRunID) : un rejeu ne duplique rien ; "
           "un nouvel export (autre RunID) est conservé comme nouvelle version.", 12, -0.6, 560, 45, GREEN)
    return t


# ---------------------------------------------------------------- TR_33 controles
CTRL_SQL = r"""
SET NOCOUNT ON;
DECLARE @b int = ${PRED_BATCH_ID};
DECLARE @run nvarchar(40) = (SELECT MAX(PredictionRunID) FROM dw.FactPrediction WHERE LoadBatchID=@b);
DECLARE @msg nvarchar(1000) = (SELECT Message FROM etl.BatchExecution WHERE BatchID=@b);
DECLARE @histo varchar(40) = CONCAT((SELECT CHECKSUM_AGG(BINARY_CHECKSUM(*)) FROM dw.FactResultatSemestre), '/',
                                   (SELECT CHECKSUM_AGG(BINARY_CHECKSUM(*)) FROM dw.FactPerformanceModule));
DECLARE @s5 int = (SELECT COUNT(*) FROM dw.FactResultatSemestre r JOIN dw.DimPeriode p ON p.PeriodeKey=r.PeriodeKey WHERE p.Statut=N'En_cours');
WITH c(Code, Name, Expected, Actual) AS (SELECT * FROM (VALUES
 ('PR01_LIGNES_LOT', 'Predictions du lot = inscriptions S5', @s5, (SELECT COUNT(*) FROM dw.FactPrediction WHERE PredictionRunID=@run)),
 ('PR02_UN_RUN', 'Un seul RunID dans le lot', 1, (SELECT COUNT(DISTINCT PredictionRunID) FROM dw.FactPrediction WHERE PredictionRunID=@run)),
 ('PR03_COURANTES', 'Predictions courantes = 240', 240, (SELECT COUNT(*) FROM dw.vw_Predictions_Courantes)),
 ('PR04_UNE_PAR_INSCRIPTION', 'Une prediction courante par inscription', 0, (SELECT COUNT(*) - COUNT(DISTINCT IDInscription) FROM dw.vw_Predictions_Courantes)),
 ('PR05_COURANTES_RUN', 'Predictions courantes issues du run charge', 240, (SELECT COUNT(*) FROM dw.vw_Predictions_Courantes WHERE PredictionRunID=@run)),
 ('PR06_HISTORIQUE_PREDIT', 'Inscriptions historiques predites', 0, (SELECT COUNT(*) FROM dw.FactPrediction x JOIN dw.DimPeriode p ON p.PeriodeKey=x.PeriodeKey WHERE p.IsCloturee=1)),
 ('PR07_ORPHELINS', 'Predictions orphelines (inscription ou cle)', 0, (SELECT COUNT(*) FROM dw.FactPrediction x WHERE NOT EXISTS (SELECT 1 FROM dw.FactResultatSemestre r WHERE r.IDInscription=x.IDInscription AND r.EtudiantKey=x.EtudiantKey AND r.FiliereKey=x.FiliereKey AND r.PeriodeKey=x.PeriodeKey))),
 ('PR08_CLASSES', 'Classes invalides', 0, (SELECT COUNT(*) FROM dw.FactPrediction WHERE ClassePredite NOT IN (N'Admis', N'Non admis'))),
 ('PR09_SCORES', 'Probabilites ou scores invalides', 0, (SELECT COUNT(*) FROM dw.FactPrediction WHERE ProbabiliteAdmis IS NULL OR ScoreConfiance IS NULL OR ProbabiliteAdmis NOT BETWEEN 0 AND 1 OR ScoreConfiance NOT BETWEEN 0 AND 1)),
 ('PR10_SCORE_DEFINITION', 'ScoreConfiance different de P(classe predite)', 0, (SELECT COUNT(*) FROM dw.FactPrediction WHERE ABS(ScoreConfiance - CASE WHEN ClassePredite=N'Admis' THEN ProbabiliteAdmis ELSE 1 - ProbabiliteAdmis END) > 0.0000015)),
 ('PR11_MOYENNE', 'Moyennes predites NULL ou hors [0;20]', 0, (SELECT COUNT(*) FROM dw.FactPrediction WHERE MoyennePredite IS NULL OR MoyennePredite NOT BETWEEN 0 AND 20)),
 ('PR12_HISTO_INCHANGE', 'Faits historiques inchanges par la reintegration', 1, CASE WHEN @msg LIKE '%HISTO_CHECKSUM=' + @histo + ';%' THEN 1 ELSE 0 END),
 ('PR13_REJETS', 'Rejets de l''export', 0, (SELECT COUNT(*) FROM etl.RejectLog WHERE BatchID=@b)),
 ('PR14_DOUBLONS_GRAIN', 'Doublons (IDInscription, ModelVersion, PredictionRunID)', 0, (SELECT COUNT(*) - COUNT(DISTINCT CONCAT(IDInscription,'|',ModelVersion,'|',PredictionRunID)) FROM dw.FactPrediction)),
 ('PR15_VUES', 'vw_Predictions = FactPrediction', (SELECT COUNT(*) FROM dw.FactPrediction), (SELECT COUNT(*) FROM dw.vw_Predictions))
) v(a,b,c,d))
SELECT @b AS BatchID, CAST(Code AS nvarchar(60)) AS ControlCode, CAST(Name AS nvarchar(200)) AS ControlName,
       CAST(N'dw.FactPrediction' AS nvarchar(128)) AS TargetTable, CAST(Expected AS decimal(18,4)) AS ExpectedValue,
       CAST(Actual AS decimal(18,4)) AS ActualValue, CAST(CASE WHEN Expected=Actual THEN 'PASS' ELSE 'FAIL' END AS nvarchar(10)) AS Status,
       CAST(CONCAT('RUN=', @run) AS nvarchar(1000)) AS Details,
       CAST(CONCAT('CTRL=', Code, '|', CASE WHEN Expected=Actual THEN 'PASS' ELSE 'FAIL' END, '|', Expected, '|', Actual) AS nvarchar(300)) AS Trace
FROM c;
"""


def tr_ctrl():
    t = Trans("TR_33_Pred_Controles", "Controles de reintegration des predictions (etl.QualityControl).",
              [P_LOT, ("CTRL_MODE", "LOAD", "LOAD: ecrit etl.QualityControl ; VERIFY: rejeu, lecture seule")])
    q = t.table_input("Calculer les contrôles PR01-PR15", CTRL_SQL, 0, 1)
    g = t.get_vars("Lire le mode", [("Mode", "${CTRL_MODE}", "String")], 1, 1, copy=True)
    lg = t.log("Journaliser les contrôles", ["Trace"], 2, 2)
    f = t.filter("Mode chargement ?", cond_eq("Mode", "LOAD"), "Écrire etl.QualityControl", "Rejeu : lecture seule", 2, 1)
    w = t.table_output("Écrire etl.QualityControl", "etl", "QualityControl",
                       [(c, c) for c in ["BatchID", "ControlCode", "ControlName", "TargetTable", "ExpectedValue", "ActualValue",
                                         "Status", "Details"]], 3, 1)
    d = t.dummy("Rejeu : lecture seule", 3, 0)
    fv = t.filter("Contrôle en échec (rejeu) ?", cond_eq("Status", "FAIL"), "Arrêter : prédictions incohérentes", None, 4, 0)
    t.abort("Arrêter : prédictions incohérentes", "Controle des predictions en echec lors du rejeu", 5, 0)
    t.chain(q, g)
    t.hop(g, lg)
    t.hop(g, f)
    t.hop(d, fv)
    t.note("PR12 compare l'empreinte des faits historiques prise à l'ouverture du lot avec l'empreinte après chargement. "
           "PR12 n'a de sens qu'en mode LOAD (lot RUNNING).", 0, -0.2, 760, 40, BLUE)
    return t, w


# ---------------------------------------------------------------- JOBS
def job_integration():
    j = Job("JB_20_Integration_Predictions", "Reintegration native des predictions S5 dans dw.FactPrediction.",
            [("CSV_FILE", "${Internal.Job.Filename.Directory}/../06_DataMining/predictions/sql/predictions_s5.csv", "Export definitif")])
    D = "${Internal.Entry.Current.Directory}/"
    st = j.start(0, 1)
    h = j.trans("Empreinte de l'export", D + "TR_31_Pred_Empreinte_Export.ktr", [("CSV_FILE", "${CSV_FILE}")], 1, 1)
    lot = [("PRED_CSV_SHA256", "${PRED_CSV_SHA256}"), ("PRED_CSV_NAME", "${PRED_CSV_NAME}")]
    ini = j.trans("Ouvrir le lot PREDICTIONS", D + "TR_32_Pred_Lot.ktr", [("ACTION", "INIT"), ("PRED_BATCH_ID", "0")] + lot, 2, 1)
    ev = j.eval_var("Export déjà chargé ?", "${PRED_STATUS}", "SKIPPED", 3, 1)
    vr = j.trans("Vérifier les prédictions (rejeu)", D + "TR_33_Pred_Controles.ktr",
                 [("PRED_BATCH_ID", "${PRED_BATCH_ID}"), ("CTRL_MODE", "VERIFY")], 4, 0)
    oks = j.success("Fin : rejeu sans chargement", 5, 0)
    ld = j.trans("Charger dw.FactPrediction", D + "TR_30_Load_Predictions.ktr",
                 [("CSV_FILE", "${CSV_FILE}"), ("PRED_BATCH_ID", "${PRED_BATCH_ID}")], 4, 2)
    ct = j.trans("Contrôler la réintégration", D + "TR_33_Pred_Controles.ktr",
                 [("PRED_BATCH_ID", "${PRED_BATCH_ID}"), ("CTRL_MODE", "LOAD")], 5, 2)
    cl = j.trans("Clore le lot PREDICTIONS", D + "TR_32_Pred_Lot.ktr",
                 [("ACTION", "COMPLETE"), ("PRED_BATCH_ID", "${PRED_BATCH_ID}")] + lot, 6, 2)
    lg = j.write_log("Journal de clôture", "CampusPulse Predictions", "Lot PREDICTIONS ${PRED_BATCH_ID} : ${PRED_STATUS}", 7, 2)
    ok = j.success("Fin : prédictions chargées", 8, 2)
    fl = j.trans("Mettre le lot en échec", D + "TR_32_Pred_Lot.ktr",
                 [("ACTION", "FAILED"), ("PRED_BATCH_ID", "${PRED_BATCH_ID}"), ("DETAIL", "echec du chargement ou des controles")] + lot, 5, 4)
    ab = j.abort("Arrêt : réintégration en échec", "Reintegration des predictions en echec", 7, 4)
    ab0 = j.abort("Arrêt : initialisation", "Export introuvable, aucun lot DW SUCCESS ou rejeu incoherent", 3, 3)
    j.hop(st, h, "always")
    j.hop(h, ini)
    j.hop(ini, ev)
    j.hop(ev, vr)
    j.hop(vr, oks)
    j.hop(ev, ld, "fail")
    j.hop(ld, ct)
    j.hop(ct, cl)
    j.hop(cl, lg)
    j.hop(lg, ok)
    for x in (ld, ct):
        j.hop(x, fl, "fail")
    j.hop(cl, ab, "fail")
    j.hop(fl, ab, "always")
    for x in (h, ini, vr):
        j.hop(x, ab0, "fail")
    j.note("Rejeu : un export déjà chargé avec succès (même SHA-256) n'est pas rechargé ; ses contrôles sont rejoués en lecture "
           "seule. Un nouvel export crée un nouveau lot et une nouvelle version (RunID). Prédictions courantes : "
           "vw_Predictions_Courantes (DatePrediction puis PredictionKey les plus récents, ordre déterministe).", 0, -0.1, 900, 45)
    return j


def shell(j, name, project, args, col, row):
    a = "".join(f"<argument{i}>{e(x)}</argument{i}>" for i, x in enumerate(args))
    body = (f"      <filename>{e(project + '/.venv/Scripts/python.exe')}</filename><work_directory>{e(project)}</work_directory>"
            "<arg_from_previous>N</arg_from_previous><exec_per_row>N</exec_per_row><set_logfile>N</set_logfile><logfile/>"
            "<set_append_logfile>N</set_append_logfile><logext/><add_date>N</add_date><add_time>N</add_time>"
            f"<insertScript>N</insertScript><script/><loglevel>Basic</loglevel>{a}")
    return j._entry(name, "SHELL", body, col, row)


def job_complete():
    P = "${PROJECT_DIR}"
    j = Job("JB_99_CampusPulse_Complete", "Chaine complete: prerequis, ETL, DW, ML (SQL), controle CSV, reintegration, validation.",
            [("PROJECT_DIR", "${Internal.Job.Filename.Directory}/..", "Racine du projet"),
             ("SRC_DIR", "${Internal.Job.Filename.Directory}/../00_sources", "Sources Excel"),
             ("WORK_DIR", "${Internal.Job.Filename.Directory}/../03_Pentaho_ETL/work", "Fichiers de travail ETL"),
             ("ML_MODE", "auto", "auto: reentraine seulement si le DW a change ; retrain ; reuse"),
             ("RUN_TAG", "manuel", "Etiquette d'execution pour les journaux")])
    tool = P + "/07_Integration/tools/campuspulse_steps.py"
    st = j.start(0, 1)
    s1 = shell(j, "1. Vérifier les prérequis", P, ["-B", tool, "prereq"], 1, 1)
    s2 = j.job("2. Job ETL existant (JB_00)", P + "/03_Pentaho_ETL/jobs/JB_00_CampusPulse_ETL.kjb",
               [("SRC_DIR", "${SRC_DIR}"), ("WORK_DIR", "${WORK_DIR}"), ("SIMULATE_FAILURE", "N")], 2, 1)
    s3 = shell(j, "3. Vérifier le DW", P, ["-B", P + "/03_Pentaho_ETL/validation/run_validation.py"], 3, 1)
    s4 = shell(j, "4. Pipeline ML (mode SQL)", P, ["-B", tool, "ml", "--mode", "${ML_MODE}"], 4, 1)
    s5 = shell(j, "5. Contrôler le CSV", P, ["-B", tool, "check-csv"], 5, 1)
    s6 = j.job("6. Réintégration Pentaho (JB_20)", "${Internal.Entry.Current.Directory}/JB_20_Integration_Predictions.kjb",
               [("CSV_FILE", P + "/06_DataMining/predictions/sql/predictions_s5.csv")], 6, 1)
    s7 = shell(j, "7. Validation finale", P, ["-B", P + "/07_Integration/validation/run_integration_validation.py", "--tag", "${RUN_TAG}",
                                              "--skip-regression"],
               7, 1)
    s8 = j.write_log("8. Journalisation", "CampusPulse", "Chaine complete terminee (ML_MODE=${ML_MODE}, lot PREDICTIONS ${PRED_BATCH_ID}).",
                     8, 1)
    ok = j.success("Fin : chaîne complète validée", 9, 1)
    ab = j.abort("Arrêt : chaîne en échec", "Une etape de la chaine complete a echoue (voir journal)", 5, 3)
    j.hop(st, s1, "always")
    seq = [s1, s2, s3, s4, s5, s6, s7, s8, ok]
    for a, b in zip(seq, seq[1:]):
        j.hop(a, b)
    for x in seq[:7]:
        j.hop(x, ab, "fail")
    j.note("Chaîne complète en une commande (Run-CampusPulse.ps1). Les jobs B1 (JB_00) et de réintégration (JB_20) sont "
           "réutilisés tels quels. Le pipeline ML existant est appelé en mode SQL ; ML_MODE=auto évite de réentraîner "
           "si les extractions du DW sont identiques à celles de l'export déjà produit.", 0, -0.1, 900, 45)
    return j


def main():
    trans = [tr_hash(), tr_lot(), tr_load()]
    ctrl, w = tr_ctrl()
    ctrl.hop("Mode chargement ?", w)
    trans.append(ctrl)
    for t in trans:
        (OUT / f"{t.name}.ktr").write_text(t.xml(), encoding="utf-8")
    for jb in (job_integration(), job_complete()):
        (OUT / f"{jb.name}.kjb").write_text(jb.xml(), encoding="utf-8")
    print(f"{len(trans)} transformations et 2 jobs generes dans 07_Integration.")


if __name__ == "__main__":
    main()
