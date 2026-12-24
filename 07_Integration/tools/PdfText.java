import com.lowagie.text.pdf.PdfReader;
import com.lowagie.text.pdf.parser.PdfTextExtractor;

import java.io.PrintStream;
import java.nio.charset.StandardCharsets;

/** Extraction du texte d'un PDF (lecture seule) avec iText 2.1.7 livre avec Report Designer. */
public final class PdfText {
    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(System.out, true, StandardCharsets.UTF_8);
        PdfReader reader = new PdfReader(args[0]);
        PdfTextExtractor extractor = new PdfTextExtractor(reader);
        out.println("PAGES=" + reader.getNumberOfPages());
        for (int i = 1; i <= reader.getNumberOfPages(); i++) {
            out.println("=== PAGE " + i);
            out.println(extractor.getTextFromPage(i));
        }
        reader.close();
    }
}
