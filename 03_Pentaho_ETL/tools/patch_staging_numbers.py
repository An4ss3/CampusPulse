"""Ajoute aux transformations de staging une etape native 'Remplacer dans chaine'
qui normalise les nombres entiers lus par POI ("16.0" -> "16"), conformement a
ETL_CONTRACT section 2 (pas de zeros parasites). Idempotent."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1] / "transformations"
TARGETS = {
    "TR_03_STG_Modules.ktr": ["Coefficient", "Credits"],
    "TR_06_STG_Notes_CC_TP.ktr": ["NoteCC", "NoteTP"],
    "TR_07_STG_Assiduite.ktr": ["NbSeances", "NbAbsences"],
    "TR_08_STG_Examens_Finaux.ktr": ["NoteExamen"],
}
STEP = "Normaliser les nombres entiers"


def field(name: str) -> str:
    return (
        "<field><in_stream_name>%s</in_stream_name><out_stream_name/>"
        "<use_regex>yes</use_regex><replace_string>^(-?[0-9]+)\\.0$</replace_string>"
        "<replace_by_string>$1</replace_by_string><set_empty_string>N</set_empty_string>"
        "<replace_field_by_string/><whole_word>no</whole_word><case_sensitive>no</case_sensitive>"
        "<is_unicode>no</is_unicode></field>" % name
    )


for fname, cols in TARGETS.items():
    path = ROOT / fname
    xml = path.read_text(encoding="utf-8")
    if STEP in xml:
        print("deja patche:", fname)
        continue
    hop = re.search(r"<hop><from>(Ajouter le BatchID)</from><to>([^<]+)</to><enabled>Y</enabled></hop>", xml)
    target = hop.group(2)
    xml = xml.replace(
        hop.group(0),
        "<hop><from>Ajouter le BatchID</from><to>%s</to><enabled>Y</enabled></hop>\n"
        "    <hop><from>%s</from><to>%s</to><enabled>Y</enabled></hop>" % (STEP, STEP, target),
    )
    # decale la sortie table pour laisser la place a la nouvelle etape
    xml = xml.replace("<GUI><xloc>670</xloc><yloc>160</yloc>", "<GUI><xloc>910</xloc><yloc>160</yloc>")
    step = (
        "  <step>\n    <name>%s</name><type>ReplaceString</type><distribute>Y</distribute><copies>1</copies>\n"
        "    <fields>%s</fields>\n    <GUI><xloc>650</xloc><yloc>160</yloc><draw>Y</draw></GUI>\n  </step>\n"
        % (STEP, "".join(field(c) for c in cols))
    )
    xml = xml.replace("</transformation>", step + "</transformation>")
    path.write_text(xml, encoding="utf-8")
    print("patche:", fname, cols)
