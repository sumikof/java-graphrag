package io.github.sumikof.graphrag.soot;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

import soot.G;

import java.nio.file.Path;
import java.util.List;

class SootRunnerSmokeTest {

    @BeforeEach
    void resetSoot() {
        G.reset();
    }

    private static String fixturesClasspath() {
        return Path.of("target", "test-classes").toAbsolutePath().toString();
    }

    @Test
    void chaProducesEdgesForFixtureCallsHelper() {
        SootRunner runner = new SootRunner();
        List<CallGraphEdge> edges = runner.run(
            fixturesClasspath(),
            List.of("fixtures.FixtureCallsHelper"),
            "cha"
        );
        assertFalse(edges.isEmpty(),
            "Expected at least one edge from CHA analysis");
        // FixtureCallsHelper.main → FixtureHelper.run のパスを含むはず
        boolean foundHelperCall = edges.stream().anyMatch(e ->
            e.callee().contains("fixtures.FixtureHelper")
            && e.callee().contains("run"));
        assertTrue(foundHelperCall,
            "Expected an edge whose callee is FixtureHelper.run(). edges=" + edges);
    }

    @Test
    void sparkProducesEdgesForFixtureCallsHelper() {
        SootRunner runner = new SootRunner();
        List<CallGraphEdge> edges = runner.run(
            fixturesClasspath(),
            List.of("fixtures.FixtureCallsHelper"),
            "spark"
        );
        assertFalse(edges.isEmpty(),
            "Expected at least one edge from SPARK analysis");
    }

    @Test
    void rejectsUnknownAlgorithm() {
        SootRunner runner = new SootRunner();
        assertThrows(IllegalArgumentException.class,
            () -> runner.run(fixturesClasspath(), List.of("fixtures.FixtureMain"), "bogus"));
    }
}
