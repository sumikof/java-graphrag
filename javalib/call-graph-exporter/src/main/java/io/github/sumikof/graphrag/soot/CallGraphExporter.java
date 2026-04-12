package io.github.sumikof.graphrag.soot;

/**
 * Soot-based call graph exporter for java-graphrag.
 *
 * <p>Invoked from Python ({@code analyzers/soot_analyzer.py}) via subprocess:
 * <pre>
 *   java -jar call-graph-exporter.jar \
 *     -classpath &lt;classpath&gt; \
 *     -output &lt;output.json&gt; \
 *     [-entrypoint &lt;method-signature&gt;]...
 * </pre>
 *
 * <p>Writes a JSON array describing caller/callee edges:
 * <pre>
 *   [
 *     {"caller": "&lt;com.example.A: void foo()&gt;",
 *      "callee": "&lt;com.example.B: void bar()&gt;"},
 *     ...
 *   ]
 * </pre>
 *
 * <p><b>Status:</b> stub. The actual Soot call-graph generation logic is
 * implemented in a follow-up task tracked by the project design spec under
 * {@code docs/superpowers/specs/}.
 */
public final class CallGraphExporter {

    private CallGraphExporter() {
        // utility class — not instantiable
    }

    public static void main(String[] args) {
        throw new UnsupportedOperationException(
            "CallGraphExporter is not yet implemented. "
            + "See docs/superpowers/specs/ for the design."
        );
    }
}
