"""Validate the native project against Microsoft schemas and actual TOM metadata."""

from itertools import combinations
import json
from pathlib import Path
import re
import sys
from uuid import UUID

try:
    from jsonschema import Draft7Validator
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT7
except ImportError as exc:
    raise SystemExit("Le module Python jsonschema est requis.") from exc

from build_model import MODULE, PERFORMANCE, PERIOD, PREDICTION, PROGRAM, RESULT, ROOT, STUDENT, write

REPORT = ROOT / "CampusPulse.Report"
DEFINITION = REPORT / "definition"
SCHEMAS = ROOT / "validation" / "schemas"
SCHEMA_URL = "https://developer.microsoft.com/json-schemas/"
NATIVE_ROLES = {
    "textbox": set(), "pageNavigator": set(), "card": {"Values"}, "slicer": {"Values"},
    "lineChart": {"Category", "Y", "Tooltips"}, "barChart": {"Category", "Y"},
    "clusteredBarChart": {"Category", "Y", "Tooltips"}, "donutChart": {"Category", "Y"},
    "pivotTable": {"Rows", "Columns", "Values"}, "scatterChart": {"Category", "X", "Y"},
    "clusteredColumnChart": {"Category", "Y"}, "tableEx": {"Values"},
}
REQUIRED_PAGES = ["Vue d’ensemble académique", "Modules et assiduité", "Prévisions S5"]
REQUIRED_HIERARCHIES = {
    (PERIOD, "Calendrier universitaire"): ["Année universitaire", "Semestre", "Période"],
    (PROGRAM, "Organisation académique"): ["Département", "Filière"],
}
EXPECTED_MEASURES = {
    "Nombre distinct d’étudiants", "Nombre d’inscriptions", "Inscriptions historiques",
    "Résultats calculables", "Résultats non calculables", "Nombre d’admis", "Nombre de non admis",
    "Taux de réussite historique", "Taux d’échec historique", "Moyenne générale semestrielle",
    "Moyenne CC", "Moyenne TP", "Moyenne examen", "Moyenne finale module",
    "Total des absences", "Total des séances éligibles", "Taux d’absentéisme", "Nombre de modules",
    "Nombre de prédictions courantes", "Admis prédits", "Non admis prédits",
    "Taux de réussite prévisionnel", "Moyenne finale prédite",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_json(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Propriété JSON dupliquée : {key}")
        result[key] = value
    return result


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_json)


def relative(path):
    return path.relative_to(ROOT).as_posix()


def nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from nodes(child)


def read_projects():
    paths = [ROOT / "CampusPulse.pbip", REPORT / "definition.pbir",
             ROOT / "CampusPulse.SemanticModel" / "definition.pbism"]
    paths.extend(sorted(REPORT.rglob("*.json")))
    paths.extend(sorted((ROOT / "theme").glob("*.json")))
    return {path: load(path) for path in paths if ".pbi" not in path.parts}


def structure(documents):
    pbip = documents[ROOT / "CampusPulse.pbip"]
    require(pbip["version"] == "1.0" and len(pbip["artifacts"]) == 1, "Raccourci PBIP")
    require((ROOT / pbip["artifacts"][0]["report"]["path"]).resolve() == REPORT, "Chemin PBIP vers le rapport")
    report = documents[REPORT / "definition.pbir"]
    model = ROOT / "CampusPulse.SemanticModel"
    require(report["version"] == "4.0", "Version du fichier PBIR")
    require((REPORT / report["datasetReference"]["byPath"]["path"]).resolve() == model, "Chemin PBIR vers le modèle")
    require(documents[model / "definition.pbism"]["version"] == "4.0", "Version du modèle TMDL")
    for name in ("database", "model", "expressions", "relationships"):
        require((model / "definition" / f"{name}.tmdl").is_file(), f"TMDL manquant : {name}")
    require(not (REPORT / "report.json").is_file(), "Définition PBIR-Legacy conflictuelle")
    require(documents[DEFINITION / "version.json"]["version"] == "2.0.0", "Version de la définition PBIR")
    theme = documents[DEFINITION / "report.json"]["themeCollection"]["customTheme"]
    package = next(p for p in documents[DEFINITION / "report.json"]["resourcePackages"] if p["type"] == theme["type"])
    item = next(i for i in package["items"] if i["name"] == theme["name"] and i["type"] == "CustomTheme")
    registered = REPORT / "StaticResources" / package["name"] / item["path"]
    exported = ROOT / "theme" / item["path"]
    require(documents[registered] == documents[exported], "Thème externe et thème intégré différents")
    return len(documents)


def validate_schemas(documents):
    by_uri = {}
    for path in SCHEMAS.joinpath("fabric").rglob("*.json"):
        schema = load(path)
        uri = SCHEMA_URL + path.relative_to(SCHEMAS).as_posix()
        resource = Resource.from_contents(schema, default_specification=DRAFT7)
        by_uri[uri] = resource
        by_uri[schema["$id"]] = resource
    registry = Registry().with_resources(by_uri.items())
    theme = load(SCHEMAS / "reportThemeSchema-2.160.json")
    errors = []
    for path, document in documents.items():
        declared = document.get("$schema")
        if declared in by_uri:
            validator = Draft7Validator(by_uri[declared].contents, registry=registry,
                                        _resolver=registry.resolver(declared))
        else:
            require(path.name == "CampusPulse.json", f"Schéma non disponible : {relative(path)} ({declared})")
            validator = Draft7Validator(theme)
        for error in validator.iter_errors(document):
            errors.append(f"{relative(path)} {error.json_path} : {error.message}")
    require(not errors, "\n".join(errors[:20]))
    return len(documents)


def validate_model(inventory):
    require(inventory["tom"], inventory.get("error") or "Sérialiseur TOM indisponible")
    tables = {table["name"]: table for table in inventory["tables"]}
    columns = {name: {c["name"]: c for c in table["columns"]} for name, table in tables.items()}
    measures = {name: {m["name"]: m for m in table["measures"]} for name, table in tables.items()}
    hierarchies = {(name, h["name"]): [level["name"] for level in h["levels"]]
                   for name, table in tables.items() for h in table["hierarchies"]}
    require(hierarchies == REQUIRED_HIERARCHIES, "Niveaux métier des hiérarchies")
    require(set(tables) == {STUDENT, PROGRAM, MODULE, PERIOD, RESULT, PERFORMANCE, PREDICTION}, "Tables du modèle")
    require({e["name"] for e in inventory["expressions"]} == {"ServeurSQL", "BaseSQL"}, "Paramètres M")
    require(inventory["culture"] == "fr-FR", "Culture du modèle")
    tags = [e["tag"] for e in inventory["expressions"]]
    for name, table in tables.items():
        tags.append(table["tag"])
        require(len(table["partitions"]) == 1, f"{name} : nombre de partitions")
        partition, = table["partitions"]
        query = partition["expression"]
        require(partition["mode"] == "Import" and "Sql.Database(ServeurSQL, BaseSQL," in query,
                f"{name} : partition Import SQL")
        require("Excel." not in query, f"{name} : source Excel")
        if name == PREDICTION:
            require('Item = "vw_Predictions_Courantes"' in query and
                    'Table.NestedJoin(Courantes, {"PredictionKey"}, Cles, {"PredictionKey"}' in query,
                    "Prévisions : vue courante et jointure unique sur clé de prédiction")
        for column in table["columns"]:
            tags.append(column["tag"])
            require(column["source"] and f'"{column["source"]}"' in query,
                    f"{name}.{column['name']} : colonne source absente de la projection")
            if column["sortBy"]:
                require(column["sortBy"] in columns[name], f"{name}.{column['name']} : tri invalide")
        for h in table["hierarchies"]:
            tags.append(h["tag"])
            for i, level in enumerate(h["levels"]):
                tags.append(level["tag"])
                require(level["ordinal"] == i and level["column"] in columns[name], f"{name} : niveau invalide")
        for m in table["measures"]:
            tags.append(m["tag"])
            require(m["folder"] and m["format"], f"{name}.{m['name']} : dossier ou format absent")
    require(len(set(tags)) == len(tags) and all(str(UUID(tag)) == tag for tag in tags), "Lineage tags invalides ou dupliqués")
    validate_relationships(inventory["relationships"], columns)
    validate_dax(measures, columns)
    return tables, columns, measures, hierarchies


def validate_relationships(relationships, columns):
    facts = (RESULT, PERFORMANCE, PREDICTION)
    expected = {(f, d) for f in facts for d in (STUDENT, PROGRAM, PERIOD)} | {(PERFORMANCE, MODULE)}
    actual = {(r["fromTable"], r["toTable"]) for r in relationships}
    require(expected == actual and len(relationships) == len(expected), "Topologie des relations")
    names = [r["name"] for r in relationships]
    require(len(set(names)) == len(names) and all(str(UUID(name)) == name for name in names), "Identifiants des relations")
    for rel in relationships:
        left, right = columns[rel["fromTable"]][rel["from"]], columns[rel["toTable"]][rel["to"]]
        require(left["type"] == right["type"] == "Int64" and left["hidden"] and right["hidden"] and right["key"],
                f"Clés incompatibles : {rel['name']}")
        require(rel["fromCardinality"] == "Many" and rel["toCardinality"] == "One" and
                rel["crossFilter"] == "OneDirection" and rel["active"], f"Cardinalité ou filtre : {rel['name']}")


def validate_dax(measures, columns):
    all_measures = {name: table for table, entries in measures.items() for name in entries}
    require(sum(map(len, measures.values())) == len(all_measures), "Mesures doublonnées")
    require(EXPECTED_MEASURES <= all_measures.keys(),
            f"Mesures manquantes : {', '.join(sorted(EXPECTED_MEASURES - all_measures.keys()))}")
    for table, entries in measures.items():
        for name, m in entries.items():
            expression = re.sub(r'"(?:[^"]|"")*"', '""', m["expression"])
            for entity, prop in re.findall(r"(?:(?:'([^']+)')\s*)?\[([^\]]+)\]", expression):
                if entity:
                    require(prop in columns.get(entity, {}), f"{name} : référence {entity}[{prop}]")
                    require(entity == table, f"{name} : référence à un autre fait")
                else:
                    require(all_measures.get(prop) == table, f"{name} : mesure [{prop}] absente ou hors du fait")
            if m["format"].endswith("%"):
                require("DIVIDE(" in expression, f"{name} : taux sans DIVIDE")


def field_name(field, columns, measures, hierarchies, sources=None):
    kind, data = next(iter(field.items()))
    if kind == "HierarchyLevel":
        hierarchy = data["Expression"]["Hierarchy"]
        table = hierarchy["Expression"]["SourceRef"]["Entity"]
        name, level = hierarchy["Hierarchy"], data["Level"]
        require(level in hierarchies.get((table, name), []), f"Niveau introuvable : {table}.{name}.{level}")
        return f"{table}.{name}.{level}"
    require(kind in {"Column", "Measure"}, f"Type de champ non pris en charge : {kind}")
    ref = data["Expression"]["SourceRef"]
    entity = ref.get("Entity") or (sources or {}).get(ref.get("Source"))
    prop = data["Property"]
    catalog = columns if kind == "Column" else measures
    require(prop in catalog.get(entity, {}), f"Champ introuvable : {entity}.{prop}")
    return f"{entity}.{prop}"


def validate_filters(document, model_fields, used_ids):
    for entry in document.get("filterConfig", {}).get("filters", []):
        name = entry["name"]
        require(re.fullmatch("[0-9a-f]{20}", name) and name not in used_ids, f"Identifiant de filtre : {name}")
        used_ids.add(name)
        field_name(entry["field"], *model_fields)
        query = entry.get("filter", {})
        sources = {src["Name"]: src["Entity"] for src in query.get("From", [])}
        for node in nodes(query.get("Where", [])):
            if {"Column", "Measure", "HierarchyLevel"} & node.keys():
                field_name(node, *model_fields, sources=sources)


def validate_report(documents, model_fields):
    page_folder = DEFINITION / "pages"
    pages_meta = documents[page_folder / "pages.json"]
    order = pages_meta["pageOrder"]
    page_dirs = {p.name for p in page_folder.iterdir() if p.is_dir()}
    require(len(order) == 3 and set(order) == page_dirs and pages_meta["activePageName"] == order[0],
            "Ordre, dossier ou page active")
    used_ids, types, bound_hierarchy_levels = set(), set(), set()
    counts = []
    for name, expected, expected_slicers in zip(order, REQUIRED_PAGES, (3, 3, 1), strict=True):
        page_path = page_folder / name
        page = documents[page_path / "page.json"]
        require(name == page["name"] and page["displayName"] == expected and re.fullmatch("[0-9a-f]{20}", name),
                f"Identité de la page : {name}")
        require((page["width"], page["height"]) == (1600, 900), f"{expected} : dimensions de page")
        require(name not in used_ids, f"Identifiant dupliqué : {name}")
        used_ids.add(name)
        validate_filters(page, model_fields, used_ids)
        visuals = [d for path, d in documents.items() if path.name == "visual.json" and path.is_relative_to(page_path)]
        require(sum(v["visual"]["visualType"] == "pageNavigator" for v in visuals) == 1, f"{expected} : navigateur")
        slicers, targets, rectangles, tab_orders = set(), set(), {}, set()
        for top in visuals:
            visual = top["visual"]
            name, kind = top["name"], visual["visualType"]
            expected_path = page_path / "visuals" / name / "visual.json"
            require(documents.get(expected_path) is top and re.fullmatch("[0-9a-f]{20}", name) and name not in used_ids,
                    f"{expected} : identifiant du visuel {name}")
            used_ids.add(name)
            require(kind in NATIVE_ROLES, f"Type de visuel inconnu : {kind}")
            types.add(kind)
            pos = top["position"]
            x, y, w, h = (pos[key] for key in ("x", "y", "width", "height"))
            require(w > 0 and h > 0 and 0 <= x <= page["width"] - w and 0 <= y <= page["height"] - h,
                    f"{expected} : visuel hors page {name}")
            require(pos["tabOrder"] not in tab_orders, f"{expected} : ordre de tabulation dupliqué")
            tab_orders.add(pos["tabOrder"])
            rectangles[name] = (x, y, x + w, y + h)
            validate_filters(top, model_fields, used_ids)
            query = visual.get("query", {})
            roles = query.get("queryState", {})
            require(set(roles) <= NATIVE_ROLES[kind] and bool(roles) == bool(NATIVE_ROLES[kind]),
                    f"{expected} : rôles incompatibles pour {kind}")
            refs = set()
            for role in roles.values():
                for projection in role["projections"]:
                    field = projection["field"]
                    field_ref = field_name(field, *model_fields)
                    require(projection["queryRef"] == field_ref, f"{name} : queryRef de {field_ref}")
                    refs.add(field_ref)
                    if "HierarchyLevel" in field:
                        bound_hierarchy_levels.add(field_ref)
                    if expected == "Prévisions S5":
                        require(not field_ref.startswith((RESULT + ".", PERFORMANCE + ".")),
                                "Mesure observée dans la page de prévision")
            for sort in query.get("sortDefinition", {}).get("sort", []):
                require(field_name(sort["field"], *model_fields) in refs, f"{name} : tri sans projection")
            for node in nodes(visual.get("objects", {})):
                if "Measure" in node:
                    require(field_name(node, *model_fields) in refs, f"{name} : mise en forme sans projection")
                if "selector" in node and "metadata" in node["selector"]:
                    require(node["selector"]["metadata"] in refs, f"{name} : sélecteur sans projection")
            if kind == "slicer":
                slicers.add(name)
            elif roles:
                targets.add(name)
        for first, second in combinations(rectangles, 2):
            a, b = rectangles[first], rectangles[second]
            require(max(a[0], b[0]) >= min(a[2], b[2]) or max(a[1], b[1]) >= min(a[3], b[3]),
                    f"{expected} : recouvrement de {first} et {second}")
        interactions = {(e["source"], e["target"], e["type"]) for e in page["visualInteractions"]}
        require(len(slicers) == expected_slicers, f"{expected} : nombre de segments")
        require(interactions == {(s, t, "DataFilter") for s in slicers for t in targets},
                f"{expected} : interactions des segments")
        counts.append({"nom": expected, "visuels": len(visuals), "segments": len(slicers)})
    wanted = {f"{t}.{h}.{level}" for (t, h), levels in REQUIRED_HIERARCHIES.items() for level in levels}
    require(wanted <= bound_hierarchy_levels, "Hiérarchies non exploitées dans les visuels")
    require(len(types) >= 6 and sum(c["segments"] for c in counts) >= 2, "Seuil de diversité des visuels ou segments")
    return {"pages": counts, "types_visuels": sorted(types), "total_visuels": sum(c["visuels"] for c in counts)}


def main():
    checks = {}

    def run(name, function, *args):
        try:
            data = function(*args)
        except Exception as exc:
            checks[name] = {"statut": "FAIL", "detail": str(exc)}
            print(f"FAIL  {name} : {exc}")
            return None
        checks[name] = {"statut": "PASS"}
        print(f"PASS  {name}")
        return data

    inventory = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    documents = run("Lecture JSON", read_projects)
    if documents:
        run("Structure PBIP et liaison au thème", structure, documents)
        run("Schémas officiels PBIR, PBIP, PBISM et thème 2.160", validate_schemas, documents)
    model = run("TOM, hiérarchies, relations et références DAX statiques", validate_model, inventory)
    visuals = run("Champs PBIR, navigation, segments et géométrie", validate_report, documents, model[1:]) if documents and model else None
    sql_syntax = inventory.get("sqlSyntax", {})
    sql_check = "Syntaxe SQL Server (ScriptDom)"
    if sql_syntax.get("available"):
        run(sql_check, require, not sql_syntax["errors"], "\n".join(sql_syntax["errors"]))
    else:
        checks[sql_check] = {"statut": "NON_EXECUTE", "detail": "DLL ScriptDom de SSMS indisponible"}
    summary = {
        "desktop": inventory.get("desktop"), "tests": checks, "json_projet": len(documents or {}),
        "tables": len(model[0]) if model else None, "relations": len(inventory.get("relationships", [])),
        "hierarchies": len(model[3]) if model else None,
        "mesures": sum(len(t) for t in model[2].values()) if model else None, "rapport": visuals,
    }
    write(ROOT / "validation" / "RESULTATS.json", json.dumps(summary, ensure_ascii=False, indent=2))
    return int(any(c["statut"] == "FAIL" for c in checks.values()))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
