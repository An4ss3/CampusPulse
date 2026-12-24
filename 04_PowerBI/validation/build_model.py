"""Build the editable, SQL-backed semantic model in TMDL."""

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
DEFINITION = ROOT / "CampusPulse.SemanticModel" / "definition"
INTEGER, TEXT, DECIMAL, DATE, BOOLEAN = "int64", "string", "double", "dateTime", "boolean"
COUNT, NOTE, RATE = "#,0", "0.00", "0.0%"


def stable_id(kind, name):
    return str(uuid5(NAMESPACE_URL, f"CampusPulse/{kind}/{name}"))


def ident(name):
    return "'" + name.replace("'", "''") + "'"


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def metadata(path, schema, **properties):
    prefix = "https://developer.microsoft.com/json-schemas/fabric/"
    write(path, json.dumps({"$schema": prefix + schema, **properties}, ensure_ascii=False, indent=2))


def col(name, source, kind=TEXT, *, hidden=False, key=False, fmt=None, order=None):
    return name, source, kind, hidden, key, fmt, order


def fk(name, key=False):
    return col(name, name, INTEGER, hidden=True, key=key)


def scalar(name, source, kind=DECIMAL, fmt=NOTE):
    return col(name, source, kind, hidden=True, fmt=fmt)


STUDENT, PROGRAM, MODULE, PERIOD = "Étudiants", "Filières", "Modules", "Périodes"
RESULT, PERFORMANCE, PREDICTION = "Résultats semestriels", "Performance module", "Prévisions"
STUDENT_KEY, PROGRAM_KEY, MODULE_KEY, PERIOD_KEY = "EtudiantKey", "FiliereKey", "ModuleKey", "PeriodeKey"
INSCRIPTION = col("IDInscription", "IDInscription", hidden=True)

TABLES = {
    STUDENT: ("DimEtudiant", [
        fk(STUDENT_KEY, True), col("Code étudiant", "CodeEtudiant"),
        col("Ville", "Ville"), col("Type de bac", "TypeBac"),
        col("Date d’entrée", "DateEntree", DATE, fmt="dd/MM/yyyy"),
    ]),
    PROGRAM: ("DimFiliere", [
        fk(PROGRAM_KEY, True), col("Code filière", "CodeFiliere"),
        col("Filière", "NomFiliere"), col("Département", "Departement"),
    ]),
    MODULE: ("DimModule", [
        fk(MODULE_KEY, True), col("Code module", "CodeModule"),
        col("Module", "ModuleAffiche"),
        col("Coefficient", "Coefficient", INTEGER, fmt=COUNT), col("Crédits", "Credits", INTEGER, fmt=COUNT),
    ]),
    PERIOD: ("DimPeriode", [
        fk(PERIOD_KEY, True), col("Année universitaire", "AnneeUniversitaire"),
        col("Semestre", "CodeSemestre", order="Ordre du semestre"),
        col("Période", "CodePeriode", order="Ordre de la période"),
        col("Début de période", "DateDebut", DATE, fmt="dd/MM/yyyy"),
        col("Fin de période", "DateFin", DATE, fmt="dd/MM/yyyy"),
        scalar("Clôturée", "IsCloturee", BOOLEAN, None),
        scalar("Ordre du semestre", "NumeroSemestre", INTEGER, COUNT),
        scalar("Ordre de la période", "PeriodeOrdre", INTEGER, COUNT),
    ]),
    RESULT: ("FactResultatSemestre", [
        INSCRIPTION, fk(STUDENT_KEY), fk(PROGRAM_KEY), fk(PERIOD_KEY),
        scalar("Historique", "IsHistorique", BOOLEAN, None), scalar("Calculable", "CibleEligible", BOOLEAN, None),
        scalar("Moyenne semestrielle", "MoyenneSemestre"),
        col("Décision historique", "DecisionHistorique", hidden=True),
        col("Décision observée", "DecisionAffichee"),
    ]),
    PERFORMANCE: ("FactPerformanceModule", [
        INSCRIPTION, fk(STUDENT_KEY), fk(PROGRAM_KEY), fk(PERIOD_KEY), fk(MODULE_KEY),
        scalar("Note CC", "NoteCC"), scalar("Note TP", "NoteTP"), scalar("Note examen", "NoteExamen"),
        scalar("Note finale", "NoteFinaleModule"),
        scalar("Séances", "NbSeances", INTEGER, COUNT), scalar("Absences", "NbAbsences", INTEGER, COUNT),
        col("Qualité assiduité", "QualiteAssiduite", hidden=True),
    ]),
    PREDICTION: ("vw_Predictions_Courantes", [
        INSCRIPTION, fk(STUDENT_KEY), fk(PROGRAM_KEY), fk(PERIOD_KEY),
        col("Classe prédite", "ClassePredite"),
        scalar("Moyenne estimée", "MoyennePredite"),
        col("Tranche de moyenne estimée", "TrancheMoyenne", order="Ordre de tranche"),
        scalar("Ordre de tranche", "OrdreTranche", INTEGER, COUNT),
        col("Modèle", "ModelName"), col("Version du modèle", "ModelVersion"),
        col("Date de prévision", "DatePrediction", DATE, fmt="dd/MM/yyyy HH:mm"),
        col("Exécution du modèle", "PredictionRunID", hidden=True),
    ]),
}

HIERARCHIES = {
    PERIOD: ("Calendrier universitaire", ["Année universitaire", "Semestre", "Période"]),
    PROGRAM: ("Organisation académique", ["Département", "Filière"]),
}

R, O, P = map(ident, (RESULT, PERFORMANCE, PREDICTION))
ENROLLED = f"COUNTROWS({R})"
HISTORY = f"KEEPFILTERS({R}[Historique] = TRUE())"
ELIGIBLE = f"KEEPFILTERS({R}[Calculable] = TRUE())"
VALID = f'KEEPFILTERS({O}[Qualité assiduité] = "OK")'
PAIRED = f"KEEPFILTERS(NOT ISBLANK({O}[Note finale]))"


def enrolment(*filters):
    return "CALCULATE(" + ", ".join((ENROLLED, *filters)) + ")"


def observed_sum(column, *filters):
    return f"CALCULATE(SUM({O}[{column}]), " + ", ".join((VALID, *filters)) + ")"


MEASURES = {RESULT: [], PERFORMANCE: [], PREDICTION: []}


def measure(table, folder, name, formula, description, fmt=COUNT):
    MEASURES[table].append((name, formula, fmt, folder, description))


measure(RESULT, "Inscriptions", "Nombre distinct d’étudiants", f"COALESCE(DISTINCTCOUNT({R}[{STUDENT_KEY}]), 0)",
        "Étudiants ayant au moins une inscription dans le contexte courant.")
measure(RESULT, "Inscriptions", "Nombre d’inscriptions", f"COALESCE({ENROLLED}, 0)", "Une ligne par inscription.")
measure(RESULT, "Inscriptions", "Inscriptions historiques", enrolment(HISTORY), "Inscriptions des périodes historiques.")
measure(RESULT, "Décisions historiques", "Résultats calculables", enrolment(HISTORY, ELIGIBLE),
        "Inscriptions historiques dont la décision est calculable.")
measure(RESULT, "Décisions historiques", "Résultats non calculables",
        enrolment(HISTORY, f"KEEPFILTERS({R}[Calculable] = FALSE())"), "Inscriptions historiques sans décision calculable.")
for label, name, rate in [
    ("Admis", "Nombre d’admis", "Taux de réussite historique"),
    ("Non admis", "Nombre de non admis", "Taux d’échec historique"),
]:
    measure(RESULT, "Décisions historiques", name,
            enrolment(HISTORY, ELIGIBLE, f'KEEPFILTERS({R}[Décision historique] = "{label}")'),
            f"Inscriptions historiques calculables ayant la décision « {label} ».")
    measure(RESULT, "Décisions historiques", rate, f"DIVIDE(COALESCE([{name}], 0), [Résultats calculables])",
            "Part des résultats historiques calculables dans le contexte courant.", RATE)
measure(RESULT, "Décisions historiques", "Décisions et statuts historiques", enrolment(HISTORY),
        "Effectif par statut de décision observée, y compris les historiques non calculables.")
measure(RESULT, "Notes historiques", "Moyenne générale semestrielle",
        f"CALCULATE(AVERAGE({R}[Moyenne semestrielle]), {HISTORY}, {ELIGIBLE})",
        "Moyenne des moyennes semestrielles calculables, à poids égal par inscription.", NOTE)
for name, column in [("Moyenne CC", "Note CC"), ("Moyenne TP", "Note TP"),
                     ("Moyenne examen", "Note examen"), ("Moyenne finale module", "Note finale")]:
    measure(PERFORMANCE, "Notes observées", name, f"AVERAGE({O}[{column}])",
            "Moyenne des valeurs disponibles, à poids égal par observation inscription-module.", NOTE)
measure(PERFORMANCE, "Assiduité", "Total des absences", observed_sum("Absences"),
        "Absences additionnées sur les observations d’assiduité valides.")
measure(PERFORMANCE, "Assiduité", "Total des séances éligibles", observed_sum("Séances"),
        "Séances additionnées sur le même périmètre valide que les absences.")
measure(PERFORMANCE, "Assiduité", "Taux d’absentéisme", "DIVIDE([Total des absences], [Total des séances éligibles])",
        "Rapport des sommes des absences et des séances éligibles.", RATE)
measure(PERFORMANCE, "Assiduité", "Absentéisme sur notes finales",
        f'DIVIDE({observed_sum("Absences", PAIRED)}, {observed_sum("Séances", PAIRED)})',
        "Absentéisme mesuré sur les observations où la note finale et l’assiduité sont disponibles.", RATE)
measure(PERFORMANCE, "Assiduité", "Note finale sur assiduité valide",
        f"CALCULATE(AVERAGE({O}[Note finale]), {VALID}, {PAIRED})",
        "Moyenne finale sur les mêmes observations que l’axe d’absentéisme du nuage.", NOTE)
measure(PERFORMANCE, "Volumétrie", "Nombre de modules", f"DISTINCTCOUNT({O}[{MODULE_KEY}])",
        "Modules distincts ayant des observations dans le contexte courant.")
measure(PERFORMANCE, "Volumétrie", "Observations inscription-module", f"COUNTROWS({O})",
        "Une ligne par couple inscription et module.")
measure(PREDICTION, "Effectifs", "Nombre de prédictions courantes", f"COALESCE(COUNTROWS({P}), 0)",
        "Prédictions courantes, une par inscription conformément à la vue SQL.")
for label in ("Admis", "Non admis"):
    measure(PREDICTION, "Effectifs", f"{label} prédits",
            f'CALCULATE([Nombre de prédictions courantes], KEEPFILTERS({P}[Classe prédite] = "{label}"))',
            f"Prédictions courantes ayant la classe « {label} ».")
measure(PREDICTION, "Scores", "Taux de réussite prévisionnel",
        "DIVIDE([Admis prédits], [Nombre de prédictions courantes])", "Part prédite dans la classe Admis.", RATE)
measure(PREDICTION, "Scores", "Moyenne finale prédite", f"AVERAGE({P}[Moyenne estimée])",
        "Moyenne des estimations disponibles, à poids égal par inscription.", NOTE)
measure(PREDICTION, "Scores", "Estimations numériques", f"COUNT({P}[Moyenne estimée])",
        "Nombre d’estimations non vides dans la tranche affichée.")


def power_query(table, source, columns):
    db = "Sql.Database(ServeurSQL, BaseSQL, [CreateNavigationProperties = false])"
    if table == PREDICTION:
        steps = [f"Source = {db}", f'Courantes = Source{{[Schema = "dw", Item = "{source}"]}}[Data]',
                 'Fait = Source{[Schema = "dw", Item = "FactPrediction"]}[Data]',
                 'Cles = Table.SelectColumns(Fait, {"PredictionKey", "EtudiantKey", "FiliereKey", "PeriodeKey"})',
                 'Jointure = Table.NestedJoin(Courantes, {"PredictionKey"}, Cles, {"PredictionKey"}, "ClesDW", JoinKind.Inner)',
                 'RelationsDW = Table.ExpandTableColumn(Jointure, "ClesDW", {"EtudiantKey", "FiliereKey", "PeriodeKey"})',
                 'Ordre = Table.AddColumn(RelationsDW, "OrdreTranche", each if [MoyennePredite] = null then null '
                 'else List.Min({9, Number.RoundDown([MoyennePredite] / 2)}), Int64.Type)',
                 'Libelles = {"[0 ; 2[", "[2 ; 4[", "[4 ; 6[", "[6 ; 8[", "[8 ; 10[", "[10 ; 12[", "[12 ; 14[", "[14 ; 16[", "[16 ; 18[", "[18 ; 20]"}',
                 'Enrichi = Table.AddColumn(Ordre, "TrancheMoyenne", each if [OrdreTranche] = null then null '
                 'else Libelles{[OrdreTranche]}, type text)']
    else:
        steps = [f"Source = {db}", f'RelationsDW = Source{{[Schema = "dw", Item = "{source}"]}}[Data]']
        if table == MODULE:
            steps.append('Enrichi = Table.AddColumn(RelationsDW, "ModuleAffiche", '
                         'each Text.Combine({[CodeModule], [LibelleModule]}, " · "), type text)')
        if table == RESULT:
            steps.append('Enrichi = Table.AddColumn(RelationsDW, "DecisionAffichee", '
                         'each if not [IsHistorique] then null else if [CibleEligible] '
                         'then [DecisionHistorique] else "Non calculable", type text)')
    input_step = "Enrichi" if len(steps) > 2 else "RelationsDW"
    names = ", ".join(json.dumps(c[1]) for c in columns)
    steps.append(f"Projection = Table.SelectColumns({input_step}, {{{names}}})")
    return "let\n    " + ",\n    ".join(steps) + "\nin\n    Projection"


def render_table(table, source, columns):
    lines = [f"table {ident(table)}", f"\tlineageTag: {stable_id('table', table)}"]
    for name, formula, fmt, folder, description in MEASURES.get(table, []):
        lines.extend(["", f"\t/// {description}", f"\tmeasure {ident(name)} = {formula}",
                      f"\t\tformatString: {fmt}", f"\t\tdisplayFolder: {folder}",
                      f"\t\tlineageTag: {stable_id(table, name)}"])
    for name, source_column, kind, hidden, key, fmt, order in columns:
        lines.extend(["", f"\tcolumn {ident(name)}", f"\t\tdataType: {kind}"])
        if key:
            lines.append("\t\tisKey")
        if hidden:
            lines.append("\t\tisHidden")
        if fmt:
            lines.append(f"\t\tformatString: {fmt}")
        if order:
            lines.append(f"\t\tsortByColumn: {ident(order)}")
        lines.extend([f"\t\tlineageTag: {stable_id(table, name)}", "\t\tsummarizeBy: none",
                      f"\t\tsourceColumn: {source_column}"])
    if table in HIERARCHIES:
        name, levels = HIERARCHIES[table]
        lines.extend(["", f"\thierarchy {ident(name)}", f"\t\tlineageTag: {stable_id(table, name)}"])
        for ordinal, level in enumerate(levels):
            lines.extend(["", f"\t\tlevel {ident(level)}", f"\t\t\tordinal: {ordinal}",
                          f"\t\t\tcolumn: {ident(level)}",
                          f"\t\t\tlineageTag: {stable_id(table + '/' + name, level)}"])
    lines.extend(["", f"\tpartition {ident(table)} = m", "\t\tmode: import", "\t\tsource ="])
    lines.extend("\t\t\t\t" + line for line in power_query(table, source, columns).splitlines())
    lines.extend(["", "\tannotation PBI_ResultType = Table"])
    return "\n".join(lines)


def document_measures():
    tick = chr(96)
    lines = ["# Mesures DAX", "",
             "Les mesures explicites suivent les filtres des dimensions. Les dossiers distinguent les inscriptions, "
             "les décisions et notes observées, l’assiduité et les scores prévisionnels.", "",
             "Les comptes d’inscriptions et de prédictions des cartes affichent zéro lorsque leur population est vide. "
             "Un taux ou une moyenne sans dénominateur ou valeur disponible reste vide. "
             "Le calcul du taux d’absentéisme pondère chaque observation par son nombre de séances éligibles.", ""]
    for table, entries in MEASURES.items():
        lines.extend([f"## {table}", "",
                      "| Mesure | Dossier | Définition métier et expression |",
                      "| --- | --- | --- |"])
        for name, expression, _, folder, description in entries:
            lines.append(f"| {name} | {folder} | {description}<br>{tick}{expression}{tick} |")
        lines.append("")
    write(ROOT / "mesures_dax.md", "\n".join(lines))


def build():
    metadata(DEFINITION.parent / "definition.pbism", "item/semanticModel/definitionProperties/1.0.0/schema.json",
             version="4.0", settings={})
    write(DEFINITION / "database.tmdl", "database\n\tcompatibilityLevel: 1604")
    query_order = json.dumps(["ServeurSQL", "BaseSQL", *TABLES], ensure_ascii=False)
    model = ["model Model", "\tculture: fr-FR", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
             "\tsourceQueryCulture: fr-FR", "\tdataAccessOptions", "\t\tlegacyRedirects",
             "\t\treturnErrorValuesAsNull", "", "\tannotation __PBI_TimeIntelligenceEnabled = 0",
             f"\tannotation PBI_QueryOrder = {query_order}", ""]
    model.extend(f"ref table {ident(table)}" for table in TABLES)
    write(DEFINITION / "model.tmdl", "\n".join(model))
    expressions = []
    for name, value in [("ServeurSQL", "localhost,1433"), ("BaseSQL", "CampusPulseDW")]:
        expressions.extend([f'expression {name} = "{value}" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]',
                            f"\tlineageTag: {stable_id('expression', name)}", "\tannotation PBI_ResultType = Text", ""])
    write(DEFINITION / "expressions.tmdl", "\n".join(expressions))
    for name, (source, columns) in TABLES.items():
        write(DEFINITION / "tables" / f"{name}.tmdl", render_table(name, source, columns))
    relations = []
    for fact in (RESULT, PERFORMANCE, PREDICTION):
        dims = [(STUDENT, STUDENT_KEY), (PROGRAM, PROGRAM_KEY), (PERIOD, PERIOD_KEY)]
        if fact == PERFORMANCE:
            dims.append((MODULE, MODULE_KEY))
        for dimension, key in dims:
            rid = stable_id("relationship", f"{fact}/{dimension}")
            relations.extend([f"relationship {rid}", f"\tfromColumn: {ident(fact)}.{key}",
                              f"\ttoColumn: {ident(dimension)}.{key}", ""])
    write(DEFINITION / "relationships.tmdl", "\n".join(relations))
    document_measures()


if __name__ == "__main__":
    build()
