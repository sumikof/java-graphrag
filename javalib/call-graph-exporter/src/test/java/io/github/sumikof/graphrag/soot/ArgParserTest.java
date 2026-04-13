package io.github.sumikof.graphrag.soot;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

import java.util.List;

class ArgParserTest {

    @Test
    void parsesRequiredArgs() {
        String[] args = {"-classpath", "/tmp/cp", "-output", "/tmp/out.json"};
        ArgParser.ParsedArgs parsed = ArgParser.parse(args);
        assertEquals("/tmp/cp", parsed.classpath());
        assertEquals("/tmp/out.json", parsed.outputFile());
        assertEquals(List.of(), parsed.entrypoints());
        assertEquals("cha", parsed.cgAlgorithm());
    }

    @Test
    void parsesMultipleEntrypointsInOrder() {
        String[] args = {
            "-classpath", "cp",
            "-output", "out.json",
            "-entrypoint", "com.example.A",
            "-entrypoint", "com.example.B",
            "-entrypoint", "com.example.C",
        };
        ArgParser.ParsedArgs parsed = ArgParser.parse(args);
        assertEquals(
            List.of("com.example.A", "com.example.B", "com.example.C"),
            parsed.entrypoints()
        );
    }

    @Test
    void parsesCgAlgorithmSpark() {
        String[] args = {"-classpath", "cp", "-output", "out", "-cg-algorithm", "spark"};
        assertEquals("spark", ArgParser.parse(args).cgAlgorithm());
    }

    @Test
    void parsesCgAlgorithmCha() {
        String[] args = {"-classpath", "cp", "-output", "out", "-cg-algorithm", "cha"};
        assertEquals("cha", ArgParser.parse(args).cgAlgorithm());
    }

    @Test
    void rejectsInvalidCgAlgorithm() {
        String[] args = {"-classpath", "cp", "-output", "out", "-cg-algorithm", "bogus"};
        IllegalArgumentException e = assertThrows(
            IllegalArgumentException.class, () -> ArgParser.parse(args));
        assertTrue(e.getMessage().contains("bogus"));
    }

    @Test
    void rejectsMissingClasspath() {
        String[] args = {"-output", "out.json"};
        IllegalArgumentException e = assertThrows(
            IllegalArgumentException.class, () -> ArgParser.parse(args));
        assertTrue(e.getMessage().contains("-classpath"));
    }

    @Test
    void rejectsMissingOutput() {
        String[] args = {"-classpath", "cp"};
        IllegalArgumentException e = assertThrows(
            IllegalArgumentException.class, () -> ArgParser.parse(args));
        assertTrue(e.getMessage().contains("-output"));
    }

    @Test
    void rejectsUnknownArgument() {
        String[] args = {"-classpath", "cp", "-output", "out", "-foo", "bar"};
        assertThrows(IllegalArgumentException.class, () -> ArgParser.parse(args));
    }

    @Test
    void rejectsValueMissingAfterFlag() {
        String[] args = {"-classpath", "cp", "-output"};
        IllegalArgumentException e = assertThrows(
            IllegalArgumentException.class, () -> ArgParser.parse(args));
        assertTrue(e.getMessage().contains("-output"));
    }

    @Test
    void returnsImmutableEntrypointsList() {
        String[] args = {"-classpath", "cp", "-output", "out", "-entrypoint", "com.A"};
        ArgParser.ParsedArgs parsed = ArgParser.parse(args);
        assertThrows(UnsupportedOperationException.class,
            () -> parsed.entrypoints().add("com.B"));
    }
}
