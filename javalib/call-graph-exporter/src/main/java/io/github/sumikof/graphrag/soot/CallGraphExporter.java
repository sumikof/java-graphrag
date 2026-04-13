package io.github.sumikof.graphrag.soot;

import java.nio.file.Path;
import java.util.List;
import java.util.logging.Logger;

/**
 * Soot-based call graph exporter for java-graphrag.
 *
 * <p>Invoked from Python ({@code analyzers/soot_analyzer.py}) via subprocess:
 * <pre>
 *   java -jar call-graph-exporter.jar \
 *     -classpath &lt;classpath&gt; \
 *     -output &lt;output.json&gt; \
 *     [-cg-algorithm {cha|spark}] \
 *     [-entrypoint &lt;class&gt;]...
 * </pre>
 */
public final class CallGraphExporter {

    private static final Logger LOG = Logger.getLogger(CallGraphExporter.class.getName());

    private CallGraphExporter() {}

    public static void main(String[] args) {
        try {
            ArgParser.ParsedArgs parsed = ArgParser.parse(args);
            LOG.info("classpath=" + parsed.classpath()
                + ", output=" + parsed.outputFile()
                + ", cg=" + parsed.cgAlgorithm()
                + ", entrypoints=" + parsed.entrypoints().size());

            List<CallGraphEdge> edges = new SootRunner()
                .run(parsed.classpath(), parsed.entrypoints(), parsed.cgAlgorithm());
            CallGraphJsonWriter.write(Path.of(parsed.outputFile()), edges);

            LOG.info("Wrote " + edges.size() + " edges to " + parsed.outputFile());
            System.exit(0);
        } catch (IllegalArgumentException e) {
            System.err.println("Argument error: " + e.getMessage());
            printUsage();
            System.exit(2);
        } catch (Exception e) {
            System.err.println("Fatal: " + e.getMessage());
            e.printStackTrace(System.err);
            System.exit(1);
        }
    }

    private static void printUsage() {
        System.err.println("""
            Usage: java -jar call-graph-exporter.jar \\
                -classpath <classpath> \\
                -output <output.json> \\
                [-cg-algorithm {cha|spark}] \\
                [-entrypoint <class>]...
            """);
    }
}
