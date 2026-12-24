import java.awt.Color;
import java.awt.Font;
import java.awt.print.PageFormat;
import java.awt.print.Paper;
import java.nio.file.Path;

import org.pentaho.plugin.jfreereport.reportcharts.BarChartExpression;
import org.pentaho.plugin.jfreereport.reportcharts.collectors.CategorySetDataCollector;
import org.pentaho.reporting.engine.classic.core.*;
import org.pentaho.reporting.engine.classic.core.elementfactory.*;
import org.pentaho.reporting.engine.classic.core.function.FormulaExpression;
import org.pentaho.reporting.engine.classic.core.function.ItemCountFunction;
import org.pentaho.reporting.engine.classic.core.function.PageOfPagesFunction;
import org.pentaho.reporting.engine.classic.core.parameters.DefaultListParameter;
import org.pentaho.reporting.engine.classic.core.parameters.ParameterAttributeNames.Core;
import org.pentaho.reporting.engine.classic.core.style.ElementStyleKeys;
import org.pentaho.reporting.engine.classic.core.style.TextStyleKeys;
import org.pentaho.reporting.engine.classic.extensions.legacy.charts.LegacyChartType;

final class ReportDesign {
    private static final int WIDTH = 769;
    private static final Color NAVY = Color.decode("#102A43");
    private static final Color BLUE = Color.decode("#1769AA");
    private static final Color LIGHT = Color.decode("#F3F6FA");
    private static final Color INK = Color.decode("#243B53");
    private static final Color RED = Color.decode("#DC2626");
    private static final Color WHITE = Color.WHITE;
    private static final String PCT = "0.0 %";
    private static final String NOTE = "0.00";
    private static final String INT = "#,##0";
    private static final String CHART_NS = "http://reporting.pentaho.org/namespaces/engine/classic/legacy/charting/1.0";
    static final String[] PARAMETERS = {"ANNEE", "SEMESTRE", "FILIERE"};
    static final String[] OPTION_QUERIES = {"Annees", "Semestres", "Filieres"};
    private static final String[] PARAM_LABELS = {"Année universitaire", "Semestre", "Filière"};

    private static final class Column {
        final String field, label, format, alert;
        final int width;

        Column(String field, String label, int width, String format, String alert) {
            this.field = field;
            this.label = label;
            this.width = width;
            this.format = format;
            this.alert = alert;
        }
    }

    private static Column col(String field, String label, int width, String format) {
        return new Column(field, label, width, format, null);
    }

    private static final Column[] R01 = {
        col("Libelle", "Filière / regroupement", 237, null),
        col("Inscrits", "Inscrits", 61, INT), col("Calculables", "Calculables", 72, INT),
        col("Admis", "Admis", 55, INT), col("NonAdmis", "Non-admis", 71, INT),
        col("TauxReussite", "Réussite", 72, PCT), col("MoyenneGenerale", "Moyenne", 69, NOTE),
        col("MoyenneMin", "Min.", 66, NOTE), col("MoyenneMax", "Max.", 66, NOTE)
    };
    private static final Column[] R02 = {
        col("CodeModule", "Code", 88, null), col("Libelle", "Module / regroupement", 199, null),
        col("Effectif", "Effectif", 50, INT), col("MoyenneCC", "CC", 44, NOTE),
        col("MoyenneTP", "TP", 44, NOTE), col("MoyenneExamen", "Examen", 54, NOTE),
        new Column("MoyenneFinale", "Finale", 55, NOTE, "AlerteNote"),
        col("TotalSeances", "Séances", 58, INT), col("SeancesTaux", "Base taux", 59, INT),
        col("TotalAbsences", "Absences", 58, INT),
        new Column("TauxAbsenteisme", "Taux abs.", 60, PCT, "AlerteAbsence")
    };

    static MasterReport create(Path root, boolean modules) throws Exception {
        String title = modules ? "Modules et assiduité" : "Performance académique";
        MasterReport report = new MasterReport();
        report.setName(title);
        report.getReportConfiguration().setConfigProperty(
                "org.pentaho.reporting.engine.classic.core.modules.output.pageable.pdf.Encoding", "Cp1252");
        report.setPageDefinition(page());
        report.setAutoSort(false);
        report.setDataFactory(CampusPulseReports.factory(root, modules, CampusPulseReports.DW_URL,
                CampusPulseReports.DW_DRIVER));
        report.setQuery(CampusPulseReports.MAIN);
        report.setQueryTimeout(300); // DW reel : attente possible d'octroi memoire SQL Server
        for (int i = 0; i < PARAMETERS.length; i++) {
            DefaultListParameter entry = new DefaultListParameter(OPTION_QUERIES[i], "Code", "Libelle",
                    PARAMETERS[i], false, true, String.class);
            entry.setMandatory(true);
            entry.setDefaultValue("*");
            entry.setParameterAttribute(Core.NAMESPACE, Core.LABEL, PARAM_LABELS[i]);
            entry.setParameterAttribute(Core.NAMESPACE, Core.TYPE, Core.TYPE_DROPDOWN);
            report.getModifiableParameterDefinition().addParameterDefinition(entry);
        }

        RelationalGroup year = group(report, "Année", "AnneeUniversitaire");
        heading(year.getHeader(), "AnneeUniversitaire", "=\"Année universitaire  \" & [AnneeUniversitaire]", BLUE, WHITE);
        RelationalGroup semester = group(report, "Semestre", "CodeSemestre");
        heading(semester.getHeader(), "CodeSemestre", "=\"Semestre  \" & [CodeSemestre]", LIGHT, NAVY);
        RelationalGroup chartGroup = semester;
        if (modules) {
            chartGroup = group(report, "Filière", "CodeFiliere");
            heading(chartGroup.getHeader(), "CodeFiliere", "=[CodeFiliere] & \"  /  \" & [NomFiliere]", BLUE, WHITE);
        }
        GroupHeader tableHeader = chartGroup.getHeader();
        tableHeader.setRepeat(true);
        place(label("", 9, false, WHITE, NAVY), tableHeader, 0, 25, WIDTH, 23);
        Column[] columns = modules ? R02 : R01;
        int x = 0;
        for (Column column : columns) {
            ElementFactory caption = label(column.label, 9, true, WHITE, NAVY);
            if (column.format != null) caption.setHorizontalAlignment(ElementAlignment.RIGHT);
            place(caption, tableHeader, x, 25, column.width, 23);
            x += column.width;
        }
        chart(chartGroup, modules);
        table(report, columns, modules);
        cover(report, title, modules);
        return report;
    }

    private static SimplePageDefinition page() {
        double factor = 72.0 / 25.4;
        Paper paper = new Paper();
        paper.setSize(210 * factor, 297 * factor);
        paper.setImageableArea(33, 36, paper.getWidth() - 66, paper.getHeight() - 72);
        PageFormat format = new PageFormat();
        format.setPaper(paper);
        format.setOrientation(PageFormat.LANDSCAPE);
        return new SimplePageDefinition(format);
    }

    private static RelationalGroup group(MasterReport report, String name, String field) {
        RelationalGroup group = new RelationalGroup();
        group.setName(name);
        group.addField(field);
        report.addGroup(group);
        return group;
    }

    private static void heading(Band band, String field, String formula, Color background, Color ink) {
        show(band, "=NOT(ISBLANK([" + field + "]))");
        place(expression(formula, 11, true, ink, background), band, 0, 0, WIDTH, 22);
        band.getStyle().setStyleProperty(ElementStyleKeys.AVOID_PAGEBREAK_INSIDE, true);
    }

    private static void cover(MasterReport report, String title, boolean modules) {
        Band header = report.getReportHeader();
        place(label("CAMPUSPULSE", 24, true, WHITE, NAVY), header, 0, 0, WIDTH, 39);
        place(label("Pilotage de la performance académique", 11, false, WHITE, NAVY),
                header, 0, 39, WIDTH, 21);
        place(label(title, 22, true, NAVY, LIGHT), header, 0, 66, WIDTH, 33);
        DateFieldElementFactory date = new DateFieldElementFactory();
        typography(date, 10, false, INK, LIGHT);
        date.setHorizontalAlignment(ElementAlignment.RIGHT);
        date.setFormula("=NOW()");
        date.setFormatString("'Généré le' dd/MM/yyyy 'à' HH:mm");
        place(date, header, 558, 70, WIDTH - 558, 24);

        String filters = "=\"Année : \" & IF([ANNEE]=\"*\";\"Toutes\";[ANNEE]) & "
                + "\"     •     Semestre : \" & IF([SEMESTRE]=\"*\";\"Tous\";[SEMESTRE]) & "
                + "\"     •     Filière : \" & IF([FILIERE]=\"*\";\"Toutes\";[FILIERE])";
        place(expression(filters, 10, true, BLUE, LIGHT), header, 0, 99, WIDTH, 23);
        String help = modules
                ? "En rouge : finale sous 12/20 ou absentéisme à partir de 20 %. S5 : examen et finale non observés."
                : "Réussite = admis / résultats calculables. S5 contribue aux inscrits. Les décisions et moyennes observées excluent S5.";
        place(label(help, 9, false, INK, null), header, 0, 126, WIDTH, 17);
        if (modules) {
            place(label("Base taux : séances appariées aux absences valides. Effectif : inscriptions distinctes. — : valeur indisponible.",
                    9, false, INK, null), header, 0, 143, WIDTH, 17);
        } else {
            place(label("Moyennes sur 20. — : indicateur indisponible.", 9, false, INK, null),
                    header, 0, 143, WIDTH, 17);
        }
        header.getStyle().setStyleProperty(ElementStyleKeys.MIN_HEIGHT, 166f);
        header.getStyle().setStyleProperty(ElementStyleKeys.AVOID_PAGEBREAK_INSIDE, true);
        place(label("Aucune donnée pour les filtres sélectionnés.", 12, true, NAVY, LIGHT),
                report.getNoDataBand(), 0, 0, WIDTH, 31);

        PageOfPagesFunction pages = new PageOfPagesFunction();
        pages.setName("Pagination");
        pages.setFormat("Page {0} / {1}");
        report.addExpression(pages);
        Band footer = report.getPageFooter();
        place(label("CAMPUSPULSE  /  " + title + "     •     Source : CampusPulseDW", 9, false, WHITE, NAVY),
                footer, 0, 0, WIDTH, 24);
        TextFieldElementFactory page = field("Pagination", 9, true, WHITE, NAVY);
        page.setHorizontalAlignment(ElementAlignment.RIGHT);
        place(page, footer, WIDTH - 124, 0, 124, 24);
    }

    private static void table(MasterReport report, Column[] columns, boolean modules) {
        ItemBand row = report.getItemBand();
        row.setName("Ligne d’indicateurs");
        row.getStyle().setStyleProperty(ElementStyleKeys.MIN_HEIGHT, 24f);
        row.getStyle().setStyleProperty(ElementStyleKeys.AVOID_PAGEBREAK_INSIDE, true);
        ItemCountFunction counter = new ItemCountFunction();
        counter.setName("Rang");
        counter.setGroup(modules ? "Filière" : "Semestre");
        report.addExpression(counter);
        Element stripe = place(label("", 9, false, INK, LIGHT), row, 0, 0, WIDTH, 24);
        show(stripe, "=AND([Niveau]=0;MOD([Rang];2)=0)");
        Element line = place(label("", 9, false, INK, Color.decode("#E0EDF7")), row, 0, 0, WIDTH, 24);
        show(line, "=[Niveau]>0");
        int x = 0;
        for (Column column : columns) {
            int indent = modules && x == 0 ? 3 : 0;
            TextFieldElementFactory factory = cell(column, INK);
            if (!modules && column.field.equals("Libelle")) {
                factory.setFormula("=IF([Niveau]=0;[CodeFiliere] & \"  /  \" & [Libelle];[Libelle])");
            }
            Element cell = place(factory, row, x + indent, 0, column.width - indent, 24);
            cell.setStyleExpression(TextStyleKeys.BOLD, formula("=[Niveau]>0"));
            if (column.alert != null) {
                show(cell, "=[" + column.alert + "]=0");
                Element alert = place(cell(column, RED), row, x, 0, column.width, 24);
                alert.getStyle().setStyleProperty(TextStyleKeys.BOLD, true);
                show(alert, "=[" + column.alert + "]=1");
            }
            x += column.width;
        }
    }

    private static TextFieldElementFactory cell(Column column, Color ink) {
        if (column.format == null) {
            TextFieldElementFactory factory = field(column.field, 9, false, ink, null);
            if (!column.field.equals("CodeModule")) {
                factory.setWrapText(true);
                factory.setDynamicHeight(true);
            }
            return factory;
        }
        NumberFieldElementFactory number = new NumberFieldElementFactory();
        typography(number, 10, false, ink, null);
        number.setFieldname(column.field);
        number.setFormatString(column.format);
        number.setNullString("—");
        number.setHorizontalAlignment(ElementAlignment.RIGHT);
        return number;
    }

    private static void chart(RelationalGroup group, boolean modules) {
        GroupFooter footer = group.getFooter();
        footer.getStyle().setStyleProperty(ElementStyleKeys.AVOID_PAGEBREAK_INSIDE, true);
        show(footer, modules ? "=NOT(ISBLANK([CodeFiliere]))"
                : "=AND(NOT(ISBLANK([CodeSemestre]));[CodeSemestre]<>\"S5\")");
        String heading = modules ? "=\"Absentéisme par module  /  \" & [CodeFiliere] & \"  /  \" & [CodeSemestre]"
                : "=\"Réussite par filière  /  \" & [CodeSemestre]";
        place(expression(heading, 10, true, BLUE, LIGHT), footer, 0, 3, WIDTH, 20);
        CategorySetDataCollector data = new CategorySetDataCollector();
        data.setCategoryColumn("CategorieGraphique");
        data.setValueColumn(new String[] {modules ? "TauxAbsenteisme" : "TauxReussite"});
        data.setSeriesName(new String[] {modules ? "Absentéisme" : "Réussite"});
        data.setResetGroup(group.getName());

        BarChartExpression chart = new BarChartExpression();
        chart.setUseDrawable(true);
        chart.setAntiAlias(true);
        chart.setShowLegend(false);
        chart.setHorizontal(true);
        chart.setShowGridlines(true);
        chart.setAutoRange(false);
        chart.setRangeMinimum(0.0);
        chart.setRangeMaximum(1.0);
        chart.setRangeTickFormatString("0%");
        chart.setMaxBarWidth(14.0);
        chart.setSeriesColor(new String[] {modules ? "#0891B2" : "#3B82F6"});
        chart.setCategoryTickFont(new Font("Arial", Font.PLAIN, 10));
        chart.setRangeTickFont(new Font("Arial", Font.PLAIN, 9));
        chart.setPlotBackgroundColor(LIGHT);
        chart.setNoDataMessage("Aucune valeur calculable");
        chart.setDataSource("Data Collector 0");
        Element element = new Element();
        element.setElementType(LegacyChartType.INSTANCE);
        element.setName(modules ? "Graphique des modules" : "Graphique des filières");
        element.setAttribute(CHART_NS, "primary-dataset-expression", data);
        element.setAttributeExpression(AttributeNames.Core.NAMESPACE, AttributeNames.Core.VALUE, chart);
        element.getStyle().setStyleProperty(ElementStyleKeys.POS_X, 10f);
        element.getStyle().setStyleProperty(ElementStyleKeys.POS_Y, 26f);
        element.getStyle().setStyleProperty(ElementStyleKeys.MIN_WIDTH, WIDTH - 20f);
        element.getStyle().setStyleProperty(ElementStyleKeys.MIN_HEIGHT, 86f);
        footer.addElement(element);
        footer.getStyle().setStyleProperty(ElementStyleKeys.MIN_HEIGHT, 116f);
    }

    private static FormulaExpression formula(String text) {
        FormulaExpression formula = new FormulaExpression();
        formula.setFormula(text);
        formula.setFailOnError(true);
        return formula;
    }

    private static void show(Element element, String condition) {
        element.setStyleExpression(ElementStyleKeys.VISIBLE, formula(condition));
        element.getStyle().setStyleProperty(ElementStyleKeys.INVISIBLE_CONSUMES_SPACE, false);
    }

    private static TextFieldElementFactory expression(String formula, int size, boolean bold, Color ink, Color fill) {
        TextFieldElementFactory factory = field(null, size, bold, ink, fill);
        factory.setFormula(formula);
        return factory;
    }

    private static TextFieldElementFactory field(String name, int size, boolean bold, Color ink, Color fill) {
        TextFieldElementFactory factory = new TextFieldElementFactory();
        typography(factory, size, bold, ink, fill);
        factory.setFieldname(name);
        return factory;
    }

    private static LabelElementFactory label(String text, int size, boolean bold, Color ink, Color fill) {
        LabelElementFactory factory = new LabelElementFactory();
        typography(factory, size, bold, ink, fill);
        factory.setText(text);
        return factory;
    }

    private static void typography(TextElementFactory factory, int size, boolean bold, Color ink, Color fill) {
        factory.setFontName("Arial");
        factory.setEmbedFont(true);
        factory.setEncoding("Cp1252");
        factory.setFontSize(size);
        factory.setBold(bold);
        factory.setColor(ink);
        factory.setBackgroundColor(fill);
        factory.setPaddingLeft(7f);
        factory.setPaddingRight(7f);
        factory.setVerticalAlignment(ElementAlignment.MIDDLE);
        factory.setWrapText(false);
    }

    private static Element place(ElementFactory factory, Band parent, int x, int y, int width, int height) {
        factory.setAbsolutePosition(new java.awt.geom.Point2D.Float(x, y));
        factory.setMinimumWidth((float) width);
        factory.setMinimumHeight((float) height);
        Element element = factory.createElement();
        parent.addElement(element);
        return element;
    }
}
