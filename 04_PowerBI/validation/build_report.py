"""Build the native PBIR report, preserving stable page and visual IDs."""

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from build_model import MODULE, PERFORMANCE, PERIOD, PREDICTION, PROGRAM, RESULT, ROOT, metadata, write

REPORT = ROOT / "CampusPulse.Report"
DEFINITION = REPORT / "definition"
NAVY, BLUE, SKY, TEAL, CANVAS, INK, RED = "#102A43", "#1769AA", "#3B82F6", "#0891B2", "#F3F6FA", "#243B53", "#DC2626"
WHITE, BORDER, MUTED = "#FFFFFF", "#D9E4EF", "#526A80"
WIDTH, HEIGHT = 1600, 900
THEME_NAME = "CampusPulse.json"


def id_for(key):
    return uuid5(NAMESPACE_URL, "CampusPulse/report/" + key).hex[:20]


def report_json(path, schema, schema_version, **properties):
    metadata(DEFINITION / path, f"item/report/definition/{schema}/{schema_version}/schema.json", **properties)


def lit(value):
    if isinstance(value, str):
        value = "'" + value.replace("'", "''") + "'"
    elif isinstance(value, bool):
        value = str(value).lower()
    else:
        value = f"{value}D"
    return {"expr": {"Literal": {"Value": value}}}


def fill(value):
    return {"solid": {"color": lit(value)}}


def obj(**properties):
    return [{"properties": properties}]


def col(table, name, active=True, alias=None):
    return projection("Column", table, name, active=active, alias=alias)


def msr(table, name, alias=None):
    return projection("Measure", table, name, alias=alias)


def projection(kind, table, name, active=None, alias=None):
    data = {"field": {kind: {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}},
            "queryRef": f"{table}.{name}", "nativeQueryRef": name}
    if active is not None:
        data["active"] = active
    if alias:
        data["displayName"] = alias
    return data


def hierarchy(table, name, *levels):
    ref = {"SourceRef": {"Entity": table}}
    h = {"Hierarchy": {"Expression": ref, "Hierarchy": name}}
    return [{"field": {"HierarchyLevel": {"Expression": h, "Level": level}},
             "queryRef": f"{table}.{name}.{level}", "nativeQueryRef": level, "active": True}
            for level in levels]


def exact_filter(key, table, column, value, hidden=True):
    current = col(table, column)["field"]
    by_source = {"Column": {"Expression": {"SourceRef": {"Source": "p"}}, "Property": column}}
    return {"name": id_for(key), "field": current, "type": "Categorical", "howCreated": "User",
            "isHiddenInViewMode": hidden, "isLockedInViewMode": True,
            "filter": {"Version": 2, "From": [{"Name": "p", "Entity": table, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [by_source],
                                                       "Values": [[lit(value)["expr"]]]}}}]}}


def title_style(title):
    return obj(show=lit(True), text=lit(title), fontSize=lit(14),
               fontColor=fill(NAVY), fontFamily=lit("Segoe UI Semibold"))


def surface(title=None):
    style = {
        "background": obj(show=lit(True), color=fill(WHITE), transparency=lit(0)),
        "border": obj(show=lit(True), color=fill(BORDER), radius=lit(8)),
        "padding": obj(top=lit(8), bottom=lit(8), left=lit(10), right=lit(10)),
    }
    if title:
        style["title"] = title_style(title)
    return style


def series_colors(projections, colors):
    return [{"selector": {"metadata": p["queryRef"]}, "properties": {"fill": fill(color)}}
            for p, color in zip(projections, colors, strict=True)]


def note_gradient(projection):
    def stop(color, value):
        return {"color": lit(color)["expr"], "value": lit(value)["expr"]}

    gradient = {"linearGradient2": {"min": stop("#982929", 0), "max": stop("#104876", 20),
                                   "nullColoringStrategy": {"strategy": lit("asBlank")["expr"]}}}
    expr = {"FillRule": {"Input": projection["field"], "FillRule": gradient}}
    return [{"selector": {"data": [{"dataViewWildcard": {"matchingOption": 0}}],
                          "metadata": projection["queryRef"]},
             "properties": {"fontColor": {"solid": {"color": {"expr": expr}}}}}]


class Page:
    def __init__(self, key, title, qualifier=None, filters=None):
        self.key = key
        self.id = id_for(key)
        self.title = title
        self.filters = filters or []
        self.visuals = []
        self.text("brand", (32, 17, 190, 31), "CAMPUSPULSE", 21, BLUE, bold=True)
        self.text("identity", (234, 20, 630, 28), "Pilotage de la performance académique", 17, MUTED)
        self.text("heading", (32, 53, 852, 45), qualifier or title, 32, NAVY, bold=True)
        self.visual("navigation", "pageNavigator", (900, 40, 668, 51), container=surface())

    def visual(self, key, visual_type, box, *, title=None, roles=None, objects=None, container=None,
               sort=None, drill=False, filters=None):
        name = id_for(f"{self.key}/{key}")
        x, y, w, h = box
        pos = {"x": x, "y": y, "width": w, "height": h, "z": len(self.visuals) * 100,
               "tabOrder": len(self.visuals) * 100}
        visual = {"visualType": visual_type}
        if roles:
            visual["query"] = {"queryState": {role: {"projections": items} for role, items in roles.items()}}
            if sort:
                projection, direction = sort
                visual["query"]["sortDefinition"] = {
                    "sort": [{"field": projection["field"], "direction": direction}], "isDefaultSort": False}
            visual["drillFilterOtherVisuals"] = drill
        if objects:
            visual["objects"] = objects
        visual["visualContainerObjects"] = container if container is not None else surface(title)
        extra = {"filterConfig": {"filters": filters}} if filters else {}
        report_json(Path("pages") / self.id / "visuals" / name / "visual.json", "visualContainer", "2.7.0",
                    name=name, position=pos, visual=visual, **extra)
        self.visuals.append((name, visual_type))

    def text(self, key, box, text, size, color, *, bold=False, panel=None):
        style = {"fontFamily": "Segoe UI Semibold" if bold else "Segoe UI",
                 "fontSize": f"{size}px", "color": color}
        paragraphs = [{"textRuns": [{"value": line, "textStyle": style}], "horizontalTextAlignment": "left"}
                      for line in text.split("\n")]
        container = surface() if panel else {
            "background": obj(show=lit(False)),
            "padding": obj(top=lit(0), bottom=lit(0), left=lit(0), right=lit(0)),
        }
        if panel:
            container["background"] = obj(show=lit(True), color=fill(panel), transparency=lit(0))
        self.visual(key, "textbox", box, objects={"general": obj(paragraphs=paragraphs)},
                    container=container)

    def slicer(self, key, x, table, field, width=368):
        self.visual(key, "slicer", (x, 112, width, 80),
                    roles={"Values": [col(table, field)]},
                    objects={"data": obj(mode=lit("Dropdown")),
                             "header": obj(show=lit(True), textSize=lit(11), fontColor=fill(NAVY)),
                             "selection": obj(singleSelect=lit(False))})

    def cards(self, values):
        x, gap = 32, 16
        width, remainder = divmod(WIDTH - 2 * x - gap * (len(values) - 1), len(values))
        for i, (table, name, label) in enumerate(values):
            card_width = width + int(i < remainder)
            self.visual(f"kpi-{i + 1}", "card", (x, 208, card_width, 88), title=label,
                        roles={"Values": [msr(table, name)]},
                        objects={"categoryLabels": obj(show=lit(False)),
                                 "labels": obj(color=fill(NAVY), fontSize=lit(27), labelDisplayUnits=lit(1))})
            x += card_width + gap

    def finish(self):
        slicers = [name for name, kind in self.visuals if kind == "slicer"]
        interactions = [{"source": source, "target": target, "type": "DataFilter"}
                        for source in slicers for target, kind in self.visuals
                        if kind not in {"slicer", "textbox", "pageNavigator"}]
        filters = {"filterConfig": {"filters": self.filters}} if self.filters else {}
        report_json(Path("pages") / self.id / "page.json", "page", "2.0.0", name=self.id,
                    displayName=self.title, displayOption="FitToPage", width=WIDTH, height=HEIGHT,
                    objects={"background": obj(color=fill(CANVAS), transparency=lit(0))},
                    visualInteractions=interactions, **filters)


def overview():
    page = Page("academique", "Vue d’ensemble académique")
    page.slicer("annee", 32, PERIOD, "Année universitaire")
    page.slicer("semestre", 416, PERIOD, "Semestre")
    page.slicer("filiere", 800, PROGRAM, "Filière")
    page.cards([(RESULT, "Nombre distinct d’étudiants", "Étudiants distincts"),
                (RESULT, "Nombre d’inscriptions", "Inscriptions"),
                (RESULT, "Taux de réussite historique", "Réussite historique"),
                (RESULT, "Moyenne générale semestrielle", "Moyenne semestrielle / 20")])
    semester = col(PERIOD, "Semestre")
    rate = msr(RESULT, "Taux de réussite historique", "Réussite")
    eligible = msr(RESULT, "Résultats calculables", "Calculables")
    page.visual("tendance", "lineChart", (32, 312, 760, 252), title="Évolution de la réussite par semestre",
                roles={"Category": [semester], "Y": [rate], "Tooltips": [eligible]},
                objects={"categoryAxis": obj(showAxisTitle=lit(False)),
                         "valueAxis": obj(showAxisTitle=lit(False), start=lit(0), end=lit(1)),
                         "lineStyles": obj(showMarker=lit(True))},
                sort=(semester, "Ascending"))
    program = col(PROGRAM, "Filière")
    classes = [msr(RESULT, "Nombre d’admis", "Admis"), msr(RESULT, "Nombre de non admis", "Non admis")]
    page.visual("comparaison", "barChart", (808, 312, 760, 252), title="Décisions calculables par filière",
                roles={"Category": [program], "Y": classes},
                objects={"dataPoint": series_colors(classes, [TEAL, RED]), "legend": obj(show=lit(True))},
                sort=(program, "Ascending"))
    page.visual("repartition", "donutChart", (32, 580, 500, 288), title="Répartition des statuts historiques",
                roles={"Category": [col(RESULT, "Décision observée")],
                       "Y": [msr(RESULT, "Décisions et statuts historiques", "Inscriptions historiques")]},
                objects={"legend": obj(show=lit(True), position=lit("Bottom"))})
    programs = hierarchy(PROGRAM, "Organisation académique", "Département", "Filière")
    periods = hierarchy(PERIOD, "Calendrier universitaire", "Année universitaire", "Semestre", "Période")
    page.visual("croisement", "pivotTable", (548, 580, 1020, 288), title="Réussite et effectifs par organisation et période",
                roles={"Rows": programs, "Columns": periods, "Values": [rate, eligible]},
                objects={"rowHeaders": obj(showExpandCollapseButtons=lit(True))}, drill=True,
                filters=[exact_filter("historique-matrice", PERIOD, "Clôturée", True)])
    return page


def attendance():
    page = Page("assiduite", "Modules et assiduité")
    page.slicer("annee", 32, PERIOD, "Année universitaire")
    page.slicer("semestre", 416, PERIOD, "Semestre")
    page.slicer("filiere", 800, PROGRAM, "Filière")
    page.cards([(PERFORMANCE, "Taux d’absentéisme", "Taux d’absentéisme"),
                (PERFORMANCE, "Moyenne CC", "Moyenne CC / 20"),
                (PERFORMANCE, "Moyenne TP", "Moyenne TP / 20"),
                (PERFORMANCE, "Moyenne examen", "Moyenne examen / 20")])
    module = col(MODULE, "Module")
    notes = [msr(PERFORMANCE, "Moyenne CC", "CC"), msr(PERFORMANCE, "Moyenne TP", "TP"),
             msr(PERFORMANCE, "Moyenne examen", "Examen")]
    final = msr(PERFORMANCE, "Moyenne finale module", "Finale")
    rate = msr(PERFORMANCE, "Taux d’absentéisme", "Absentéisme")
    page.visual("notes", "clusteredBarChart", (32, 312, 912, 252), title="Moyennes par module · notes sur 20",
                roles={"Category": [module], "Y": notes},
                objects={"legend": obj(show=lit(True)), "dataPoint": series_colors(notes, [BLUE, TEAL, SKY]),
                         "valueAxis": obj(start=lit(0), end=lit(20), showAxisTitle=lit(False))},
                sort=(module, "Ascending"))
    page.visual("absences", "clusteredBarChart", (960, 312, 608, 252), title="Absentéisme par filière",
                roles={"Category": [col(PROGRAM, "Filière")], "Y": [rate],
                       "Tooltips": [msr(PERFORMANCE, "Total des absences"), msr(PERFORMANCE, "Total des séances éligibles")]},
                sort=(rate, "Descending"))
    page.visual("assiduite-performance", "scatterChart", (32, 580, 648, 288),
                title="Absentéisme et note finale · un point par module",
                roles={"Category": [module], "X": [msr(PERFORMANCE, "Absentéisme sur notes finales", "Absentéisme")],
                       "Y": [msr(PERFORMANCE, "Note finale sur assiduité valide", "Note finale / 20")]})
    page.visual("detail-module", "pivotTable", (696, 580, 872, 288), title="Détail par module",
                roles={"Rows": [module], "Values": [*notes, final, rate,
                                                   msr(PERFORMANCE, "Observations inscription-module", "Observations")]},
                objects={"values": note_gradient(final)}, sort=(module, "Ascending"))
    return page


def forecast():
    page = Page("previsions", "Prévisions S5", "Prévisions S5 · 2026–2027",
                filters=[exact_filter("page-s5", PERIOD, "Période", "P2627S5", hidden=False)])
    page.slicer("filiere", 32, PROGRAM, "Filière")
    page.text("notice", (416, 112, 1152, 80),
              "Prévisions sur données fictives.\nRésultats non observés et probabilités non calibrées.",
              18, NAVY, panel="#E8F2FF")
    page.cards([(PREDICTION, "Nombre de prédictions courantes", "Prédictions courantes"),
                (PREDICTION, "Admis prédits", "Admis prédits"), (PREDICTION, "Non admis prédits", "Non admis prédits"),
                (PREDICTION, "Taux de réussite prévisionnel", "Réussite prévisionnelle"),
                (PREDICTION, "Moyenne finale prédite", "Moyenne prédite / 20")])
    program = col(PROGRAM, "Filière")
    estimates = col(PREDICTION, "Tranche de moyenne estimée", alias="Tranche de moyenne / 20")
    classes = [msr(PREDICTION, "Admis prédits", "Admis"), msr(PREDICTION, "Non admis prédits", "Non admis")]
    page.visual("classe-filiere", "barChart", (32, 312, 760, 376), title="Classes prédites par filière",
                roles={"Category": [program], "Y": classes},
                objects={"legend": obj(show=lit(True)), "dataPoint": series_colors(classes, [TEAL, RED])},
                sort=(program, "Ascending"))
    page.visual("distribution", "clusteredColumnChart", (808, 312, 760, 376),
                title="Distribution des moyennes estimées · tranches de 2 points",
                roles={"Category": [estimates], "Y": [msr(PREDICTION, "Estimations numériques", "Inscriptions")]},
                objects={"categoryAxis": obj(showAxisTitle=lit(False)), "valueAxis": obj(showAxisTitle=lit(False))},
                sort=(estimates, "Ascending"))
    page.visual("detail-previsions", "pivotTable", (32, 700, 1536, 188), title="Synthèse par filière",
                roles={"Rows": [program],
                       "Values": [*classes, msr(PREDICTION, "Taux de réussite prévisionnel", "Réussite estimée"),
                                  msr(PREDICTION, "Moyenne finale prédite", "Moyenne estimée / 20")]},
                sort=(program, "Ascending"))
    return page


def build():
    metadata(ROOT / "CampusPulse.pbip", "pbip/pbipProperties/1.0.0/schema.json", version="1.0",
             artifacts=[{"report": {"path": REPORT.name}}], settings={"enableAutoRecovery": True})
    metadata(REPORT / "definition.pbir", "item/report/definitionProperties/2.0.0/schema.json", version="4.0",
             datasetReference={"byPath": {"path": "../CampusPulse.SemanticModel"}})
    report_json("version.json", "versionMetadata", "1.0.0", version="2.0.0")
    theme = {
        "name": "CampusPulse",
        "dataColors": [TEAL, RED, BLUE, SKY, NAVY, INK, "#647B91", "#1D4D78"],
        "background": WHITE, "secondaryBackground": CANVAS, "foreground": INK,
        "tableAccent": BLUE, "good": TEAL, "neutral": MUTED, "bad": RED,
        "textClasses": {
            "title": {"fontFace": "Segoe UI Semibold", "fontSize": 14, "color": NAVY},
            "header": {"fontFace": "Segoe UI Semibold", "fontSize": 11, "color": NAVY},
            "label": {"fontFace": "Segoe UI", "fontSize": 10, "color": INK},
            "callout": {"fontFace": "Segoe UI Semibold", "fontSize": 26, "color": NAVY},
        },
    }
    theme_json = json.dumps(theme, ensure_ascii=False, indent=2)
    write(ROOT / "theme" / THEME_NAME, theme_json)
    write(REPORT / "StaticResources" / "RegisteredResources" / THEME_NAME, theme_json)
    report_json("report.json", "report", "2.0.0",
                themeCollection={
                    "baseTheme": {"name": "CY24SU02", "reportVersionAtImport": "5.55", "type": "SharedResources"},
                    "customTheme": {"name": THEME_NAME, "reportVersionAtImport": "5.55", "type": "RegisteredResources"},
                },
                resourcePackages=[{"name": "RegisteredResources", "type": "RegisteredResources",
                                   "items": [{"name": THEME_NAME, "path": THEME_NAME, "type": "CustomTheme"}]}])
    pages = [overview(), attendance(), forecast()]
    for page in pages:
        page.finish()
    report_json(Path("pages") / "pages.json", "pagesMetadata", "1.0.0",
                pageOrder=[page.id for page in pages], activePageName=pages[0].id)


if __name__ == "__main__":
    build()
