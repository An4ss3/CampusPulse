import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.sql.*;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Arrays;
import java.util.Locale;
import javax.swing.table.TableModel;

import com.lowagie.text.pdf.PdfReader;
import org.pentaho.reporting.engine.classic.core.*;
import org.pentaho.reporting.engine.classic.core.modules.misc.datafactory.sql.*;
import org.pentaho.reporting.engine.classic.core.modules.output.pageable.pdf.PdfReportUtil;
import org.pentaho.reporting.engine.classic.core.modules.parser.bundle.writer.BundleWriter;
import org.pentaho.reporting.engine.classic.core.parameters.*;
import org.pentaho.reporting.libraries.resourceloader.ResourceManager;

public final class CampusPulseReports {
    static final String DW_DRIVER = "com.microsoft.sqlserver.jdbc.SQLServerDriver";
    static final String DW_URL = "jdbc:sqlserver://localhost:1433;databaseName=CampusPulseDW;"
            + "encrypt=true;trustServerCertificate=true;integratedSecurity=true;authenticationScheme=NativeAuthentication";
    static final String MAIN = "Indicateurs";
    private static final String[] FILE_NAMES = {
        "R01_Performance_Academique", "R02_Modules_Assiduite"
    };
    private static final String[] OPTION_SQL = {
        options("AnneeUniversitaire", "AnneeUniversitaire", "DimPeriode", "Toutes les années"),
        options("CodeSemestre", "CodeSemestre", "DimPeriode", "Tous les semestres"),
        options("CodeFiliere", "NomFiliere", "DimFiliere", "Toutes les filières")
    };

    public static void main(String[] args) {
        try {
            run(args);
        } catch (Exception e) {
            System.err.println("Échec : " + e.getMessage());
            e.printStackTrace(System.err);
            System.exit(1);
        }
    }

    private static void run(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        Path work = Path.of(args[1]);
        String mode = args[2];
        String[] filters = Arrays.copyOfRange(args, 3, 6);
        Locale.setDefault(Locale.FRANCE);
        ClassicEngineBoot.getInstance().start();
        switch (mode) {
            case "Build":
                for (int i = 0; i < FILE_NAMES.length; i++) {
                    MasterReport report = ReportDesign.create(root, i == 1);
                    Path file = work.resolve(FILE_NAMES[i] + ".prpt");
                    BundleWriter.writeReportToZipFile(report, file.toFile());
                    verifyBundle(root, load(file), i == 1);
                }
                for (String name : FILE_NAMES) {
                    String file = name + ".prpt";
                    Files.move(work.resolve(file), root.resolve(file), StandardCopyOption.REPLACE_EXISTING);
                    System.out.println("Rapport natif sérialisé et rechargé : " + root.resolve(file));
                }
                break;
            case "Validate":
                ReportChecks.offline(root, work);
                break;
            case "Export":
                export(root, work, filters);
                break;
            default:
                throw new IllegalArgumentException("Mode inconnu : " + mode);
        }
    }

    static String sql(Path root, String file) throws IOException {
        return Files.readString(root.resolve("sql").resolve(file + ".sql")).trim();
    }

    private static String options(String code, String label, String table, String all) {
        return "SELECT Code AS \"Code\", Libelle AS \"Libelle\" FROM ("
                + "SELECT 0 AS Ordre, CAST('*' AS NVARCHAR(40)) AS Code, "
                + "CAST(N'" + all + "' AS NVARCHAR(150)) AS Libelle FROM (VALUES (1)) v(Valeur) "
                + "UNION ALL SELECT DISTINCT 1, " + code + ", " + label + " FROM dw." + table
                + ") OptionsRapport ORDER BY Ordre, Code";
    }

    static DriverConnectionProvider provider(String url, String driver) {
        DriverConnectionProvider provider = new DriverConnectionProvider();
        provider.setDriver(driver);
        provider.setUrl(url);
        return provider;
    }

    static SQLReportDataFactory factory(Path root, boolean modules, String url, String driver) throws IOException {
        SQLReportDataFactory factory = new SQLReportDataFactory(provider(url, driver));
        factory.setQuery(MAIN, sql(root, modules ? "R02" : "R01"));
        for (int i = 0; i < OPTION_SQL.length; i++) {
            factory.setQuery(ReportDesign.OPTION_QUERIES[i], OPTION_SQL[i]);
        }
        return factory;
    }

    static MasterReport load(Path file) throws Exception {
        ResourceManager manager = new ResourceManager();
        manager.registerDefaults();
        return (MasterReport) manager.createDirectly(file.toUri().toURL(), MasterReport.class).getResource();
    }

    static MasterReport load(Path root, boolean modules) throws Exception {
        MasterReport report = load(root.resolve(FILE_NAMES[modules ? 1 : 0] + ".prpt"));
        verifyBundle(root, report, modules);
        return report;
    }

    static SQLReportDataFactory jdbc(MasterReport report) {
        DataFactory factory = report.getDataFactory();
        if (factory instanceof CompoundDataFactory) {
            factory = ((CompoundDataFactory) factory).getDataFactoryForQuery(MAIN);
        }
        require(factory instanceof SQLReportDataFactory, "Source JDBC native absente.");
        return (SQLReportDataFactory) factory;
    }

    private static void verifyBundle(Path root, MasterReport report, boolean modules) throws IOException {
        require(MAIN.equals(report.getQuery()), "Requête principale incorrecte.");
        SQLReportDataFactory factory = jdbc(report);
        DriverConnectionProvider provider = (DriverConnectionProvider) factory.getConnectionProvider();
        require(DW_URL.equals(provider.getUrl()) && DW_DRIVER.equals(provider.getDriver()),
                "Connexion JDBC inattendue dans le rapport.");
        require(sql(root, modules ? "R02" : "R01").equals(factory.getQuery(MAIN).trim()),
                "Le SQL du rapport diffère du fichier source.");
        ParameterDefinitionEntry[] entries = report.getParameterDefinition().getParameterDefinitions();
        require(entries.length == ReportDesign.PARAMETERS.length, "Nombre de paramètres incorrect.");
        for (int i = 0; i < entries.length; i++) {
            require(entries[i] instanceof DefaultListParameter, "Le paramètre doit être une liste.");
            DefaultListParameter parameter = (DefaultListParameter) entries[i];
            require(parameter.getName().equals(ReportDesign.PARAMETERS[i])
                    && parameter.isStrictValueCheck() && parameter.isMandatory()
                    && !parameter.isAllowMultiSelection()
                    && ReportDesign.OPTION_QUERIES[i].equals(parameter.getQueryName())
                    && OPTION_SQL[i].equals(factory.getQuery(parameter.getQueryName())),
                    "Configuration invalide pour " + parameter.getName());
        }
    }

    static void setFilters(MasterReport report, String[] values) {
        for (int i = 0; i < values.length; i++) {
            report.getParameterValues().put(ReportDesign.PARAMETERS[i], values[i]);
        }
    }

    static TableModel rows(MasterReport report, boolean validateFilters) throws Exception {
        DefaultParameterContext context = new DefaultParameterContext(report);
        try {
            if (validateFilters) {
                for (ParameterDefinitionEntry entry : report.getParameterDefinition().getParameterDefinitions()) {
                    DefaultListParameter parameter = (DefaultListParameter) entry;
                    Object requested = report.getParameterValues().get(parameter.getName());
                    ParameterValues choices = parameter.getValues(context);
                    boolean found = false;
                    for (int i = 0; i < choices.getRowCount(); i++) {
                        found |= requested.equals(choices.getKeyValue(i));
                    }
                    require(found, "Valeur inconnue pour " + parameter.getName() + " : " + requested);
                }
            }
            return context.getDataFactory().queryData(MAIN, context.getParameterData());
        } finally {
            context.close();
        }
    }

    private static void export(Path root, Path work, String[] filters) throws Exception {
        Class.forName(DW_DRIVER);
        DriverManager.setLoginTimeout(8);
        try (Connection connection = DriverManager.getConnection(DW_URL)) {
            try (Statement query = connection.createStatement();
                 ResultSet identity = query.executeQuery("SELECT DB_NAME(), @@SERVERNAME")) {
                require(identity.next() && "CampusPulseDW".equalsIgnoreCase(identity.getString(1)),
                        "La connexion ne pointe pas vers CampusPulseDW.");
                System.out.println("JDBC OK : " + identity.getString(1) + " / " + identity.getString(2));
            }
            for (boolean modules : new boolean[] {false, true}) {
                MasterReport report = load(root, modules);
                setFilters(report, filters);
                TableModel results = rows(report, true);
                boolean all = Arrays.stream(filters).allMatch("*"::equals);
                require(!all || results.getRowCount() > 0, "Aucun fait disponible dans le DW pour "
                        + FILE_NAMES[modules ? 1 : 0]);
                ReportChecks.reconcile(root, connection, results, filters, modules);
                pdf(report, work.resolve(FILE_NAMES[modules ? 1 : 0] + ".pdf"));
            }
        }
        String timestamp = LocalDateTime.now().format(DateTimeFormatter.ofPattern("uuuuMMdd-HHmmss-SSS"));
        Path destination = root.resolve("exports").resolve(timestamp);
        Files.createDirectories(destination.getParent());
        Files.move(work, destination);
        System.out.println("PDF validés : " + destination);
    }

    static void pdf(MasterReport report, Path file) throws Exception {
        File output = file.toFile();
        require(PdfReportUtil.createPDF(report, output), "Le moteur Pentaho a interrompu le rendu.");
        PdfReader reader = new PdfReader(Files.readAllBytes(file));
        try {
            require(reader.getNumberOfPages() > 0, "PDF vide.");
            System.out.println(output.getName() + " : " + reader.getNumberOfPages() + " page(s)");
        } finally {
            reader.close();
        }
    }

    static void require(boolean condition, String reason) {
        if (!condition) throw new IllegalStateException(reason);
    }
}
