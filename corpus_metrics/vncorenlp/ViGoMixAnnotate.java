import vn.pipeline.Annotation;
import vn.pipeline.VnCoreNLP;
import vn.pipeline.Utils;
import vn.pipeline.Word;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;

/**
 * Batch wrapper around VnCoreNLP 1.2 (word segmentation + POS + NER) for ViGoMix CMI/SPF.
 *
 * Input:  UTF-8 text, one comment per line (newlines inside a comment already replaced by spaces).
 * Output: UTF-8 text, one line per input line; words separated by TAB, each word written as
 *         form + U+001F + NER label (B-PER, I-LOC, O, ...). Multi-syllable words keep VnCoreNLP's
 *         underscore join ("Xin_lỗi"). Annotating each comment separately keeps comment boundaries exact.
 *
 * Usage: java -cp VnCoreNLP-1.2.jar:<build dir> ViGoMixAnnotate <input> <output>
 */
public class ViGoMixAnnotate {
    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("usage: ViGoMixAnnotate <input> <output>");
            System.exit(2);
        }
        // VnCoreNLP 1.2 takes the raw URL path, leaving spaces encoded as %20.
        // Resolve the jar URI before its model initializers read Utils.jarDir.
        Utils.jarDir = Path.of(VnCoreNLP.class.getProtectionDomain().getCodeSource()
                .getLocation().toURI()).getParent().toString();
        VnCoreNLP pipeline = new VnCoreNLP(new String[] {"wseg", "pos", "ner"});
        try (BufferedReader in = new BufferedReader(new InputStreamReader(new FileInputStream(args[0]), StandardCharsets.UTF_8));
             BufferedWriter out = new BufferedWriter(new OutputStreamWriter(new FileOutputStream(args[1]), StandardCharsets.UTF_8))) {
            String line;
            while ((line = in.readLine()) != null) {
                StringBuilder row = new StringBuilder();
                if (!line.trim().isEmpty()) {
                    Annotation annotation = new Annotation(line);
                    pipeline.annotate(annotation);
                    for (Word word : annotation.getWords()) {
                        if (row.length() > 0) row.append('\t');
                        String ner = word.getNerLabel() == null ? "O" : word.getNerLabel();
                        row.append(word.getForm()).append('\u001F').append(ner);
                    }
                }
                out.write(row.toString());
                out.write('\n');
            }
        }
    }
}
