"""Petite bibliotheque de generation XML Pentaho PDI 9.4 (.ktr / .kjb).

Utilisee par generate_dw_etl.py. Elle ne fait que produire des fichiers Pentaho
natifs: aucune donnee n'est lue ni ecrite ici.
"""
from __future__ import annotations

from xml.sax.saxutils import escape

CONN_NAME = "CampusPulseDW Windows JDBC"
CONNECTION = """  <connection>
    <name>CampusPulseDW Windows JDBC</name><type>GENERIC</type><access>Native</access>
    <username/><password/>
    <attributes>
      <attribute><code>CUSTOM_DRIVER_CLASS</code><attribute>com.microsoft.sqlserver.jdbc.SQLServerDriver</attribute></attribute>
      <attribute><code>CUSTOM_URL</code><attribute>jdbc:sqlserver://localhost:1433;databaseName=CampusPulseDW;encrypt=true;trustServerCertificate=true;integratedSecurity=true;authenticationScheme=NativeAuthentication</attribute></attribute>
      <attribute><code>USE_POOLING</code><attribute>N</attribute></attribute>
    </attributes>
  </connection>
"""

X0, DX, Y0, DY = 80, 200, 140, 110


def e(s) -> str:
    return escape("" if s is None else str(s))


def note_xml(text, x, y, w, h, color=(255, 248, 210)):
    r, g, b = color
    return (
        f"    <notepad><note>{e(text)}</note><xloc>{x}</xloc><yloc>{y}</yloc><width>{w}</width><heigth>{h}</heigth>"
        "<fontname>Arial</fontname><fontsize>9</fontsize><fontbold>N</fontbold><fontitalic>N</fontitalic>"
        "<fontcolorred>0</fontcolorred><fontcolorgreen>0</fontcolorgreen><fontcolorblue>0</fontcolorblue>"
        f"<backgroundcolorred>{r}</backgroundcolorred><backgroundcolorgreen>{g}</backgroundcolorgreen><backgroundcolorblue>{b}</backgroundcolorblue>"
        "<bordercolorred>120</bordercolorred><bordercolorgreen>120</bordercolorgreen><bordercolorblue>120</bordercolorblue>"
        "<drawshadow>Y</drawshadow></notepad>\n"
    )


class Trans:
    def __init__(self, name, description, params):
        self.name, self.description, self.params = name, description, params
        self.steps, self.hops, self.notes = [], [], []
        self.names = set()

    # ------------------------------------------------------------------ core
    def step(self, name, stype, body, col, row, copy=False):
        assert name not in self.names, name
        self.names.add(name)
        x, y = X0 + col * DX, Y0 + row * DY
        self.steps.append(
            f"  <step>\n    <name>{e(name)}</name><type>{stype}</type><distribute>{'N' if copy else 'Y'}</distribute><copies>1</copies>\n"
            f"{body}\n    <GUI><xloc>{x}</xloc><yloc>{y}</yloc><draw>Y</draw></GUI>\n  </step>\n")
        return name

    def hop(self, a, b):
        h = f"    <hop><from>{e(a)}</from><to>{e(b)}</to><enabled>Y</enabled></hop>\n"
        if h not in self.hops:
            self.hops.append(h)

    def chain(self, *names):
        for a, b in zip(names, names[1:]):
            self.hop(a, b)

    def note(self, text, col, row, w=360, h=60, color=(255, 248, 210)):
        self.notes.append(note_xml(text, X0 + col * DX - 20, Y0 + row * DY - 10, w, h, color))

    def xml(self):
        params = "".join(
            f"      <parameter><name>{e(n)}</name><default_value>{e(d)}</default_value><description>{e(t)}</description></parameter>\n"
            for n, d, t in self.params)
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n<transformation>\n  <info>\n'
            f"    <name>{e(self.name)}</name>\n    <description>{e(self.description)}</description>\n"
            "    <trans_type>Normal</trans_type>\n"
            f"    <parameters>\n{params}    </parameters>\n  </info>\n"
            + CONNECTION
            + "  <notepads>\n" + "".join(self.notes) + "  </notepads>\n"
            + "  <order>\n" + "".join(self.hops) + "  </order>\n"
            + "".join(self.steps)
            + "</transformation>\n")

    # ------------------------------------------------------------- steps
    def table_input(self, name, sql, col, row, lookup=None, each_row=False, copy=False):
        body = (f"    <connection>{CONN_NAME}</connection>\n    <sql><![CDATA[{sql}]]></sql>\n"
                f"    <limit>0</limit><lookup>{e(lookup or '')}</lookup><execute_each_row>{'Y' if each_row else 'N'}</execute_each_row>"
                "<variables_active>Y</variables_active><lazy_conversion_active>N</lazy_conversion_active>")
        return self.step(name, "TableInput", body, col, row, copy)

    def get_vars(self, name, fields, col, row, copy=False):
        f = "".join(
            f"<field><name>{n}</name><variable>{e(v)}</variable><type>{t}</type><format/><currency/><decimal/><group/>"
            "<length>-1</length><precision>-1</precision><trim_type>none</trim_type></field>"
            for n, v, t in fields)
        return self.step(name, "GetVariable", f"    <fields>{f}</fields>", col, row, copy)

    def constants(self, name, fields, col, row):
        f = "".join(
            f"<field><name>{n}</name><type>{t}</type><format/><currency/><decimal/><group/><nullif>{e(v)}</nullif>"
            "<length>-1</length><precision>-1</precision><set_empty_string>N</set_empty_string></field>"
            for n, t, v in fields)
        return self.step(name, "Constant", f"    <fields>{f}</fields>", col, row)

    def udje(self, name, formulas, col, row, copy=False):
        """formulas: [(champ, expression Java, type)] - type Pentaho: String, Integer, BigNumber, Boolean."""
        f = "".join(
            f"<formula><field_name>{n}</field_name><formula_string>{e(x)}</formula_string><value_type>{t}</value_type>"
            "<value_length>-1</value_length><value_precision>-1</value_precision><replace_field/></formula>"
            for n, x, t in formulas)
        return self.step(name, "Janino", f"    {f}", col, row, copy)

    def trim(self, name, fields, col, row):
        f = "".join(
            f"<field><in_stream_name>{n}</in_stream_name><out_stream_name/><trim_type>both</trim_type>"
            "<lower_upper>none</lower_upper><padding_type>none</padding_type><pad_char/><pad_len/>"
            "<init_cap>no</init_cap><mask_xml>none</mask_xml><digits>none</digits>"
            "<remove_special_characters>none</remove_special_characters></field>" for n in fields)
        return self.step(name, "StringOperations", f"    <fields>{f}</fields>", col, row)

    def sort(self, name, fields, col, row):
        f = "".join(
            f"<field><name>{n}</name><ascending>Y</ascending><case_sensitive>Y</case_sensitive>"
            "<collator_enabled>N</collator_enabled><collator_strength>0</collator_strength><presorted>N</presorted></field>"
            for n in fields)
        body = ("    <directory>%%java.io.tmpdir%%</directory><prefix>cp</prefix><sort_size>1000000</sort_size>"
                f"<free_memory/><compress>N</compress><compress_variable/><unique_rows>N</unique_rows><fields>{f}</fields>")
        return self.step(name, "SortRows", body, col, row)

    def group_by(self, name, groups, aggs, col, row, all_rows=False, always_row=False):
        """aggs: [(nom, sujet, type, valuefield)]"""
        g = "".join(f"<field><name>{n}</name></field>" for n in groups)
        a = "".join(f"<field><aggregate>{n}</aggregate><subject>{s}</subject><type>{t}</type><valuefield>{e(v)}</valuefield></field>"
                    for n, s, t, v in aggs)
        body = (f"    <all_rows>{'Y' if all_rows else 'N'}</all_rows><ignore_aggregate>N</ignore_aggregate><field_ignore/>"
                "<directory>%%java.io.tmpdir%%</directory><prefix>grp</prefix><add_linenr>N</add_linenr><linenr_fieldname/>"
                f"<give_back_row>{'Y' if always_row else 'N'}</give_back_row><group>{g}</group><fields>{a}</fields>")
        return self.step(name, "GroupBy", body, col, row)

    @staticmethod
    def _cond_one(left, func, right=None, const=None, ctype="String"):
        val = ""
        if const is not None:
            val = (f"<value><name>constant</name><type>{ctype}</type><text>{e(const)}</text><length>-1</length>"
                   "<precision>-1</precision><isnull>N</isnull><mask/></value>")
        return (f"<condition><negated>N</negated><leftvalue>{left}</leftvalue><function>{e(func)}</function>"
                f"<rightvalue>{right or ''}</rightvalue>{val}</condition>")

    def filter(self, name, cond, true_to, false_to, col, row):
        body = (f"    <send_true_to>{e(true_to or '')}</send_true_to><send_false_to>{e(false_to or '')}</send_false_to>"
                f"<compare>{cond}</compare>")
        for target in (true_to, false_to):
            if target:
                self.hop(name, target)
        return self.step(name, "FilterRows", body, col, row)

    def stream_lookup(self, name, source, keys, values, col, row):
        """keys: [(champ flux, champ lookup)]; values: [(champ lookup, renommage, defaut, type)]"""
        k = "".join(f"<key><name>{a}</name><field>{b}</field></key>" for a, b in keys)
        v = "".join(f"<value><name>{n}</name><rename>{r}</rename><default>{e(d or '')}</default><type>{t}</type></value>"
                    for n, r, d, t in values)
        body = (f"    <from>{e(source)}</from><input_sorted>N</input_sorted><preserve_memory>Y</preserve_memory>"
                f"<sorted_list>N</sorted_list><integer_pair>N</integer_pair><lookup>{k}{v}</lookup>")
        return self.step(name, "StreamLookup", body, col, row)

    def select(self, name, fields, col, row, meta=()):
        """fields: [(nom, renommage)]; meta: [(nom, type, masque)]"""
        f = "".join(f"<field><name>{n}</name><rename>{r or ''}</rename><length>-2</length><precision>-2</precision></field>"
                    for n, r in fields)
        m = "".join(
            f"<meta><name>{n}</name><rename>{n}</rename><type>{t}</type><length>-2</length><precision>-2</precision>"
            f"<conversion_mask>{e(mask or '')}</conversion_mask><date_format_lenient>N</date_format_lenient>"
            "<date_format_locale/><date_format_timezone/><lenient_string_to_number>N</lenient_string_to_number>"
            "<encoding/><decimal_symbol>.</decimal_symbol><grouping_symbol/><currency_symbol/><storage_type/></meta>"
            for n, t, mask in meta)
        return self.step(name, "SelectValues", f"    <fields>{f}<select_unspecified>N</select_unspecified>{m}</fields>", col, row)

    def cube_out(self, name, filename, col, row):
        body = (f"    <file><name>{e(filename)}</name><add_to_result_filenames>N</add_to_result_filenames>"
                "<do_not_open_newfile_init>N</do_not_open_newfile_init></file>")
        return self.step(name, "CubeOutput", body, col, row)

    def cube_in(self, name, filename, col, row, copy=False):
        body = f"    <file><name>{e(filename)}</name></file><limit>0</limit><addfilenameresult>N</addfilenameresult>"
        return self.step(name, "CubeInput", body, col, row, copy)

    def table_output(self, name, schema, table, fields, col, row):
        f = "".join(f"<field><column_name>{c}</column_name><stream_name>{s}</stream_name></field>" for c, s in fields)
        body = (f"    <connection>{CONN_NAME}</connection><schema>{schema}</schema><table>{table}</table>"
                "<commit>500</commit><truncate>N</truncate><ignore_errors>N</ignore_errors><use_batch>Y</use_batch>"
                "<specify_fields>Y</specify_fields><partitioning_enabled>N</partitioning_enabled><partitioning_field/>"
                "<partitioning_daily>N</partitioning_daily><partitioning_monthly>Y</partitioning_monthly>"
                "<tablename_in_field>N</tablename_in_field><tablename_field/><tablename_in_table>Y</tablename_in_table>"
                f"<return_keys>N</return_keys><return_field/><fields>{f}</fields>")
        return self.step(name, "TableOutput", body, col, row)

    def insert_update(self, name, schema, table, keys, values, col, row):
        """keys: [(colonne, champ)]; values: [(colonne, champ, update Y/N)]"""
        k = "".join(f"<key><name>{s}</name><field>{c}</field><condition>=</condition><name2/></key>" for c, s in keys)
        # Insert/Update n'insere que les colonnes de la liste des valeurs: les cles y figurent (sans mise a jour).
        values = [(c, s, "N") for c, s in keys] + list(values)
        v = "".join(f"<value><name>{c}</name><rename>{s}</rename><update>{u}</update></value>" for c, s, u in values)
        body = (f"    <connection>{CONN_NAME}</connection><commit>500</commit><update_bypassed>N</update_bypassed>"
                f"<lookup><schema>{schema}</schema><table>{table}</table>{k}{v}</lookup>")
        return self.step(name, "InsertUpdate", body, col, row)

    def db_lookup(self, name, schema, table, keys, values, col, row):
        """keys: [(champ flux, colonne)]; values: [(colonne, renommage, type)]"""
        k = "".join(f"<key><name>{s}</name><field>{c}</field><condition>=</condition><name2/></key>" for s, c in keys)
        v = "".join(f"<value><name>{c}</name><rename>{r}</rename><default/><type>{t}</type></value>" for c, r, t in values)
        body = (f"    <connection>{CONN_NAME}</connection><cache>Y</cache><cache_load_all>Y</cache_load_all><cache_size>0</cache_size>"
                f"<lookup><schema>{schema}</schema><table>{table}</table><orderby/><fail_on_multiple>Y</fail_on_multiple>"
                f"<eat_row_on_failure>N</eat_row_on_failure>{k}{v}</lookup>")
        return self.step(name, "DBLookup", body, col, row)

    def merge_join(self, name, step1, step2, keys1, keys2, col, row, jtype="INNER"):
        k1 = "".join(f"<key>{k}</key>" for k in keys1)
        k2 = "".join(f"<key>{k}</key>" for k in keys2)
        body = (f"    <join_type>{jtype}</join_type><step1>{e(step1)}</step1><step2>{e(step2)}</step2>"
                f"<keys_1>{k1}</keys_1><keys_2>{k2}</keys_2>")
        return self.step(name, "MergeJoin", body, col, row)

    def set_vars(self, name, fields, col, row):
        f = "".join(f"<field><field_name>{n}</field_name><variable_name>{v}</variable_name><variable_type>ROOT_JOB</variable_type>"
                    "<default_value/></field>" for n, v in fields)
        return self.step(name, "SetVariable", f"    <fields>{f}</fields><use_formatting>Y</use_formatting>", col, row)

    def log(self, name, fields, col, row):
        f = "".join(f"<field><name>{n}</name></field>" for n in fields)
        body = (f"    <loglevel>log_level_basic</loglevel><displayHeader>N</displayHeader><limitRows>N</limitRows>"
                f"<limitRowsNumber>0</limitRowsNumber><logmessage/><fields>{f}</fields>")
        return self.step(name, "WriteToLog", body, col, row)

    def abort(self, name, message, col, row):
        body = (f"    <row_threshold>0</row_threshold><message>{e(message)}</message><always_log_rows>Y</always_log_rows>"
                "<abort_option>ABORT_WITH_ERROR</abort_option>")
        return self.step(name, "Abort", body, col, row)

    def dummy(self, name, col, row):
        return self.step(name, "Dummy", "", col, row)


def cond_null(field, negate=False):
    return Trans._cond_one(field, "IS NOT NULL" if negate else "IS NULL")


def cond_eq(field, const, ctype="String"):
    return Trans._cond_one(field, "=", const=const, ctype=ctype)


def cond_ne(field, const, ctype="String"):
    return Trans._cond_one(field, "<>", const=const, ctype=ctype)


def cond_fields(left, func, right):
    return Trans._cond_one(left, func, right=right)


# ======================================================================= JOB
class Job:
    def __init__(self, name, description, params):
        self.name, self.description, self.params = name, description, params
        self.entries, self.hops, self.notes = [], [], []

    def _entry(self, name, etype, body, col, row, start=False):
        x, y = X0 + col * 190, Y0 + row * 120
        extra = ("<start>Y</start><dummy>N</dummy><repeat>N</repeat><schedulerType>0</schedulerType>"
                 "<intervalSeconds>0</intervalSeconds><intervalMinutes>60</intervalMinutes><hour>12</hour>"
                 "<minutes>0</minutes><weekDay>1</weekDay><DayOfMonth>1</DayOfMonth>") if start else ""
        self.entries.append(
            f"    <entry>\n      <name>{e(name)}</name><description/><type>{etype}</type><attributes/>{extra}\n{body}\n"
            f"      <parallel>N</parallel><draw>Y</draw><nr>0</nr><xloc>{x}</xloc><yloc>{y}</yloc>\n    </entry>\n")
        return name

    def start(self, col, row):
        return self._entry("START", "SPECIAL", "", col, row, start=True)

    @staticmethod
    def _params(params):
        p = "".join(f"<parameter><name>{n}</name><stream_name/><value>{e(v)}</value></parameter>" for n, v in params)
        return f"      <parameters><pass_all_parameters>Y</pass_all_parameters>{p}</parameters>"

    def trans(self, name, filename, params, col, row):
        body = (
            "      <specification_method>filename</specification_method><trans_object_id/>"
            f"<filename>{e(filename)}</filename><transname/><arg_from_previous>N</arg_from_previous>"
            "<params_from_previous>N</params_from_previous><exec_per_row>N</exec_per_row><clear_rows>N</clear_rows>"
            "<clear_files>N</clear_files><set_logfile>N</set_logfile><logfile/><logext/><add_date>N</add_date>"
            "<add_time>N</add_time><loglevel>Basic</loglevel><cluster>N</cluster><slave_server_name/>"
            "<set_append_logfile>N</set_append_logfile><wait_until_finished>Y</wait_until_finished>"
            "<follow_abort_remote>N</follow_abort_remote><create_parent_folder>N</create_parent_folder>"
            "<logging_remote_work>N</logging_remote_work><run_configuration>Pentaho local</run_configuration>\n"
            + self._params(params))
        return self._entry(name, "TRANS", body, col, row)

    def job(self, name, filename, params, col, row):
        body = (
            "      <specification_method>filename</specification_method><job_object_id/>"
            f"<filename>{e(filename)}</filename><jobname/><arg_from_previous>N</arg_from_previous>"
            "<params_from_previous>N</params_from_previous><exec_per_row>N</exec_per_row><set_logfile>N</set_logfile>"
            "<logfile/><logext/><add_date>N</add_date><add_time>N</add_time><loglevel>Basic</loglevel>"
            "<slave_server_name/><wait_until_finished>Y</wait_until_finished><follow_abort_remote>N</follow_abort_remote>"
            "<expand_remote_job>N</expand_remote_job><create_parent_folder>N</create_parent_folder>"
            "<pass_export>N</pass_export><run_configuration>Pentaho local</run_configuration>\n"
            + self._params(params))
        return self._entry(name, "JOB", body, col, row)

    def eval_var(self, name, variable, value, col, row):
        body = (
            "      <valuetype>variable</valuetype><fieldname/>"
            f"<variablename>{e(variable)}</variablename><fieldtype>string</fieldtype><mask/>"
            f"<comparevalue>{e(value)}</comparevalue><minvalue/><maxvalue/><successcondition>equal</successcondition>"
            "<successnumbercondition>equal</successnumbercondition><successbooleancondition>false</successbooleancondition>"
            "<successwhenvarset>N</successwhenvarset>")
        return self._entry(name, "SIMPLE_EVAL", body, col, row)

    def write_log(self, name, subject, message, col, row):
        body = (f"      <logmessage>{e(message)}</logmessage><loglevel>Basic</loglevel>"
                f"<logsubject>{e(subject)}</logsubject>")
        return self._entry(name, "WRITE_TO_LOG", body, col, row)

    def create_folder(self, name, folder, col, row):
        body = f"      <foldername>{e(folder)}</foldername><fail_of_folder_exists>N</fail_of_folder_exists>"
        return self._entry(name, "CREATE_FOLDER", body, col, row)

    def success(self, name, col, row):
        return self._entry(name, "SUCCESS", "", col, row)

    def abort(self, name, message, col, row):
        return self._entry(name, "ABORT", f"      <message>{e(message)}</message>", col, row)

    def hop(self, a, b, kind="ok"):
        ev = "N" if kind == "fail" else "Y"
        unc = "Y" if kind == "always" else "N"
        self.hops.append(
            f"    <hop><from>{e(a)}</from><to>{e(b)}</to><from_nr>0</from_nr><to_nr>0</to_nr><enabled>Y</enabled>"
            f"<evaluation>{ev}</evaluation><unconditional>{unc}</unconditional></hop>\n")

    def note(self, text, col, row, w=380, h=60, color=(255, 248, 210)):
        self.notes.append(note_xml(text, X0 + col * 190 - 20, Y0 + row * 120 - 15, w, h, color))

    def xml(self):
        params = "".join(
            f"    <parameter><name>{e(n)}</name><default_value>{e(d)}</default_value><description>{e(t)}</description></parameter>\n"
            for n, d, t in self.params)
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n<job>\n'
            f"  <name>{e(self.name)}</name>\n  <description>{e(self.description)}</description>\n"
            "  <extended_description/>\n  <job_version>1.0</job_version>\n  <directory>/</directory>\n"
            f"  <parameters>\n{params}  </parameters>\n"
            "  <entries>\n" + "".join(self.entries) + "  </entries>\n"
            "  <hops>\n" + "".join(self.hops) + "  </hops>\n"
            "  <notepads>\n" + "".join(self.notes) + "  </notepads>\n"
            "</job>\n")
