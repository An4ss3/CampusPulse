import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.charset.StandardCharsets;
import java.sql.*;
import java.util.*;
import javax.swing.table.TableModel;

import com.lowagie.text.pdf.PdfReader;
import com.lowagie.text.pdf.parser.PdfTextExtractor;
import org.pentaho.reporting.engine.classic.core.MasterReport;

final class ReportChecks {
    private static final String[] ALL = {"*", "*", "*"};
    private static final String[] KEYS = {"Niveau", "AnneeUniversitaire", "CodeSemestre", "CodeFiliere"};
    private static final double EPSILON = 0.000001;

    static void offline(Path root, Path work) throws Exception {
        String driver = "org.hsqldb.jdbc.JDBCDriver";
        String url = "jdbc:hsqldb:mem:campuspulse";
        Class.forName(driver);
        try (Connection connection = DriverManager.getConnection(url, "SA", "");
             Statement script = connection.createStatement()) {
            String fixture = Files.readString(root.resolve("validation/Donnees-test.sql"));
            for (String statement : fixture.split(";")) {
                if (!statement.isBlank()) script.execute(statement);
            }
            for (boolean modules : new boolean[] {false, true}) {
                MasterReport report = CampusPulseReports.load(root, modules);
                // Le rapport chargé garde toutes ses requêtes ; seule sa connexion devient locale au test.
                CampusPulseReports.jdbc(report).setConnectionProvider(CampusPulseReports.provider(url, driver));
                String id = modules ? "R02" : "R01";
                for (String[] filters : new String[][] {ALL, {"2022-2023", "S1", "DATA"},
                        {"*", "S5", "*"}, {"*", "S6", "*"}}) {
                    CampusPulseReports.setFilters(report, filters);
                    TableModel rows = CampusPulseReports.rows(report, true);
                    reconcile(root, connection, rows, filters, modules);
                    knownValues(rows, filters[1], modules);
                    Path pdf = work.resolve(id + "-TEST-" + filters[1].replace("*", "TOUS") + ".pdf");
                    CampusPulseReports.pdf(report, pdf);
                    checkPdf(pdf, filters[1], modules);
                }
            }
        }
    }

    private static void checkPdf(Path file, String semester, boolean modules) throws Exception {
        PdfReader pdf = new PdfReader(Files.readAllBytes(file));
        try {
            PdfTextExtractor text = new PdfTextExtractor(pdf);
            String first = text.getTextFromPage(1).replaceAll("\\s+", " ");
            CampusPulseReports.require(first.contains("Pilotage de la performance académique"),
                    "En-tête français illisible : " + file.getFileName());
            if (semester.equals("S6")) {
                CampusPulseReports.require(first.contains("Aucune donnée pour les filtres sélectionnés."),
                        "Message de périmètre vide manquant.");
            }
            boolean chartPainted = false;
            String chartInk = modules ? "0.03137 0.56863 0.69804 rg" : "0.23137 0.5098 0.96471 rg";
            for (int page = 1; page <= pdf.getNumberOfPages(); page++) {
                String pageText = text.getTextFromPage(page).replaceAll("\\s+", " ");
                CampusPulseReports.require(pageText.contains("Page " + page + " / " + pdf.getNumberOfPages()),
                        "Pagination manquante ou incorrecte : " + file.getFileName());
                String drawing = new String(pdf.getPageContent(page), StandardCharsets.ISO_8859_1);
                chartPainted |= drawing.contains(chartInk);
            }
            boolean expectedChart = !semester.equals("S6") && (modules || !semester.equals("S5"));
            CampusPulseReports.require(chartPainted == expectedChart,
                    "Rendu du graphique inattendu : " + file.getFileName());
        } finally {
            pdf.close();
        }
    }

    private static void knownValues(TableModel rows, String semester, boolean modules) {
        if (semester.equals("S6")) {
            CampusPulseReports.require(rows.getRowCount() == 0, "S6 de test doit rester vide.");
            return;
        }
        if (semester.equals("*")) return;
        Map<String, Integer> columns = columns(rows);
        int total = rows.getRowCount() - 1;
        if (semester.equals("S1")) {
            if (modules) {
                check(rows, columns, total, "Effectif", 2);
                check(rows, columns, total, "TotalSeances", 52);
                check(rows, columns, total, "SeancesTaux", 40);
                check(rows, columns, total, "TotalAbsences", 7);
                check(rows, columns, total, "TauxAbsenteisme", 0.175);
                check(rows, columns, 0, "MoyenneCC", 10.0);
                check(rows, columns, 0, "AlerteNote", 1);
                check(rows, columns, 0, "AlerteAbsence", 1);
            } else {
                check(rows, columns, total, "Inscrits", 2);
                check(rows, columns, total, "Calculables", 1);
                check(rows, columns, total, "Admis", 1);
                check(rows, columns, total, "NonAdmis", 0);
                check(rows, columns, total, "TauxReussite", 1.0);
            }
        } else if (modules) {
            check(rows, columns, total, "MoyenneExamen", null);
            check(rows, columns, total, "MoyenneFinale", null);
            check(rows, columns, total, "TauxAbsenteisme", 1.0 / 3);
        } else {
            check(rows, columns, total, "Inscrits", 2);
            check(rows, columns, total, "Calculables", 0);
            check(rows, columns, total, "TauxReussite", null);
        }
    }

    static void reconcile(Path root, Connection connection, TableModel rows, String[] filters,
                          boolean modules) throws Exception {
        Map<List<Object>, Totals> expected = new HashMap<>();
        Set<List<String>> seen = new HashSet<>();
        String id = modules ? "R02" : "R01";
        try (Statement statement = connection.createStatement()) {
            statement.setQueryTimeout(300);
            try (ResultSet raw = statement.executeQuery(CampusPulseReports.sql(root, "Controle-" + id))) {
                while (raw.next()) {
                    String year = raw.getString("AnneeUniversitaire");
                    String semester = raw.getString("CodeSemestre");
                    String program = raw.getString("CodeFiliere");
                    if (!match(filters[0], year) || !match(filters[1], semester) || !match(filters[2], program)) {
                        continue;
                    }
                    String inscription = raw.getString("IDInscription");
                    String module = modules ? raw.getString("CodeModule") : null;
                    CampusPulseReports.require(seen.add(Arrays.asList(inscription, module)),
                            "Doublon dans le contrôle " + id + " au grain d'origine : " + inscription + "/" + module);
                    for (int scope = 0; scope < 4; scope++) {
                        List<Object> key = key(modules, scope, year, semester, program, module);
                        expected.computeIfAbsent(key, unused -> new Totals()).add(raw, inscription, semester, modules);
                    }
                }
            }
        }
        Map<String, Integer> index = columns(rows);
        for (int row = 0; row < rows.getRowCount(); row++) {
            List<Object> key = new ArrayList<>();
            key.add(((Number) value(rows, index, row, "Niveau")).intValue());
            for (int i = 1; i < KEYS.length; i++) key.add(value(rows, index, row, KEYS[i]));
            if (modules) key.add(value(rows, index, row, "CodeModule"));
            Totals totals = expected.remove(key);
            CampusPulseReports.require(totals != null, "Périmètre inattendu " + id + " : " + key);
            totals.verify(rows, index, row, modules);
        }
        CampusPulseReports.require(expected.isEmpty(), "Périmètres manquants " + id + " : " + expected.keySet());
        System.out.println(id + " " + Arrays.toString(filters) + " : " + rows.getRowCount()
                + " lignes vérifiées sur " + seen.size() + " faits.");
    }

    private static List<Object> key(boolean modules, int level, String year, String semester,
                                    String program, String module) {
        if (modules) return Arrays.asList(level, level < 3 ? year : null, level < 3 ? semester : null,
                level < 2 ? program : null, level == 0 ? module : null);
        return Arrays.asList(level, level < 3 ? year : null, level < 2 ? semester : null,
                level == 0 ? program : null);
    }

    private static boolean match(String filter, String value) {
        return "*".equals(filter) || filter.equals(value);
    }

    private static Map<String, Integer> columns(TableModel rows) {
        Map<String, Integer> index = new HashMap<>();
        for (int i = 0; i < rows.getColumnCount(); i++) index.put(rows.getColumnName(i), i);
        return index;
    }

    private static Object value(TableModel model, Map<String, Integer> index, int row, String field) {
        Integer col = index.get(field);
        CampusPulseReports.require(col != null, "Colonne absente : " + field + " parmi " + index.keySet());
        return model.getValueAt(row, col);
    }

    private static void check(TableModel model, Map<String, Integer> index, int row, String field, Number expected) {
        Object found = value(model, index, row, field);
        boolean equal = expected == null ? found == null
                : found instanceof Number && Math.abs(((Number) found).doubleValue() - expected.doubleValue()) < EPSILON;
        CampusPulseReports.require(equal, String.format("Ligne %d, %s : attendu %s, obtenu %s",
                row + 1, field, expected, found));
    }

    private static final class Measure {
        double sum, min = Double.POSITIVE_INFINITY, max = Double.NEGATIVE_INFINITY;
        int count;

        void add(Number value) {
            if (value == null) return;
            double number = value.doubleValue();
            sum += number;
            min = Math.min(min, number);
            max = Math.max(max, number);
            count++;
        }

        Double average() { return count == 0 ? null : sum / count; }
        Double sum() { return count == 0 ? null : sum; }
    }

    private static final class Totals {
        final Set<String> inscriptions = new HashSet<>();
        final Measure cc = new Measure(), tp = new Measure(), exam = new Measure(), finale = new Measure();
        final Measure sessions = new Measure(), paired = new Measure(), absences = new Measure();
        int passed, failed;

        void add(ResultSet data, String id, String semester, boolean modules) throws SQLException {
            inscriptions.add(id);
            if (modules) {
                cc.add(data.getBigDecimal("NoteCC"));
                tp.add(data.getBigDecimal("NoteTP"));
                if (!semester.equals("S5") && data.getString("Statut").equals("Cloturee")) {
                    exam.add(data.getBigDecimal("NoteExamen"));
                    finale.add(data.getBigDecimal("NoteFinaleModule"));
                }
                int scheduled = data.getInt("NbSeances");
                int missed = data.getInt("NbAbsences");
                boolean hasAbsences = !data.wasNull();
                if (scheduled > 0) sessions.add(scheduled);
                if (scheduled > 0 && hasAbsences && missed >= 0 && missed <= scheduled
                        && data.getString("QualiteAssiduite").equals("OK")) {
                    paired.add(scheduled);
                    absences.add(missed);
                }
            } else if (!semester.equals("S5") && data.getBoolean("IsHistorique") && data.getBoolean("CibleEligible")) {
                Number note = data.getBigDecimal("MoyenneSemestre");
                String decision = data.getString("DecisionHistorique");
                if (note == null || decision == null) return;
                if (decision.equals("Admis")) passed++;
                else if (decision.equals("Non admis")) failed++;
                else throw new IllegalStateException("Décision inconnue : " + decision);
                finale.add(note);
            }
        }

        void verify(TableModel data, Map<String, Integer> index, int row, boolean modules) {
            if (modules) {
                Double rate = paired.count == 0 ? null : absences.sum / paired.sum;
                check(data, index, row, "Effectif", inscriptions.size());
                check(data, index, row, "MoyenneCC", cc.average());
                check(data, index, row, "MoyenneTP", tp.average());
                check(data, index, row, "MoyenneExamen", exam.average());
                check(data, index, row, "MoyenneFinale", finale.average());
                check(data, index, row, "TotalSeances", sessions.sum());
                check(data, index, row, "SeancesTaux", paired.sum());
                check(data, index, row, "TotalAbsences", absences.sum());
                check(data, index, row, "TauxAbsenteisme", rate);
                boolean detail = ((Number) value(data, index, row, "Niveau")).intValue() == 0;
                check(data, index, row, "AlerteNote", detail && finale.count > 0 && finale.average() < 12 ? 1 : 0);
                check(data, index, row, "AlerteAbsence", detail && rate != null && rate >= 0.20 ? 1 : 0);
            } else {
                int calculable = passed + failed;
                check(data, index, row, "Inscrits", inscriptions.size());
                check(data, index, row, "Calculables", calculable);
                check(data, index, row, "Admis", passed);
                check(data, index, row, "NonAdmis", failed);
                check(data, index, row, "TauxReussite", calculable == 0 ? null : (double) passed / calculable);
                check(data, index, row, "MoyenneGenerale", finale.average());
                check(data, index, row, "MoyenneMin", finale.count == 0 ? null : finale.min);
                check(data, index, row, "MoyenneMax", finale.count == 0 ? null : finale.max);
            }
        }
    }
}
