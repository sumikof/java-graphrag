package io.github.sumikof.graphrag.soot;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

class CallGraphJsonWriterTest {

    @TempDir
    Path tmp;

    @Test
    void writesEmptyArrayForNoEdges() throws IOException {
        Path out = tmp.resolve("cg.json");
        CallGraphJsonWriter.write(out, List.of());
        String content = Files.readString(out).trim();
        assertEquals("[]", content);
    }

    @Test
    void writesSingleEdge() throws IOException {
        Path out = tmp.resolve("cg.json");
        CallGraphJsonWriter.write(out, List.of(
            new CallGraphEdge("<com.A: void foo()>", "<com.B: void bar()>")
        ));
        String content = Files.readString(out);
        assertTrue(content.contains("\"caller\": \"<com.A: void foo()>\""));
        assertTrue(content.contains("\"callee\": \"<com.B: void bar()>\""));
        assertTrue(content.startsWith("[\n"));
        assertTrue(content.trim().endsWith("]"));
    }

    @Test
    void writesMultipleEdgesWithCommas() throws IOException {
        Path out = tmp.resolve("cg.json");
        CallGraphJsonWriter.write(out, List.of(
            new CallGraphEdge("<com.A: void a()>", "<com.B: void b()>"),
            new CallGraphEdge("<com.B: void b()>", "<com.C: void c()>")
        ));
        String content = Files.readString(out);
        // 2 エッジの間にカンマがあること
        long commas = content.lines().filter(l -> l.trim().endsWith("},")).count();
        assertEquals(1, commas, "Expected exactly one line ending with '},'");
    }

    @Test
    void escapesSpecialCharacters() throws IOException {
        Path out = tmp.resolve("cg.json");
        CallGraphJsonWriter.write(out, List.of(
            new CallGraphEdge("has \"quote\"", "has\\back\tslash")
        ));
        String content = Files.readString(out);
        assertTrue(content.contains("\\\""));
        assertTrue(content.contains("\\\\"));
        assertTrue(content.contains("\\t"));
    }

    @Test
    void outputIsValidJsonForPythonParser() throws IOException {
        // Python 側 parse_call_graph が読める形式であることを回帰的に保証
        Path out = tmp.resolve("cg.json");
        CallGraphJsonWriter.write(out, List.of(
            new CallGraphEdge("<com.A: void a()>", "<com.B: void b()>"),
            new CallGraphEdge("<com.C: void c()>", "<com.D: void d()>")
        ));
        String content = Files.readString(out);
        // 最低限の構文チェック
        assertTrue(content.trim().startsWith("["));
        assertTrue(content.trim().endsWith("]"));
        assertEquals(2, content.lines().filter(l -> l.contains("\"caller\"")).count());
    }
}
