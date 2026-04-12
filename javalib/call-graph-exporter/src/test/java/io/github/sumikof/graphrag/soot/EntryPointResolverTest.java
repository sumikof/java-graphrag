package io.github.sumikof.graphrag.soot;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

import soot.G;
import soot.Scene;
import soot.SootMethod;
import soot.options.Options;

import java.nio.file.Path;
import java.util.List;

class EntryPointResolverTest {

    @BeforeEach
    void resetSoot() {
        G.reset();
        Options.v().set_soot_classpath(fixturesClasspath());
        Options.v().set_allow_phantom_refs(true);
        Options.v().set_whole_program(true);
        Options.v().set_prepend_classpath(true);
    }

    private static String fixturesClasspath() {
        // Maven 実行時の working dir は javalib/call-graph-exporter/
        return Path.of("target", "test-classes").toAbsolutePath().toString();
    }

    @Test
    void resolvesMainMethodOnly() {
        EntryPointResolver resolver = new EntryPointResolver();
        List<SootMethod> eps = resolver.resolve(List.of("fixtures.FixtureMain"));
        assertEquals(1, eps.size());
        assertEquals("main", eps.get(0).getName());
        assertTrue(eps.get(0).isStatic());
    }

    @Test
    void fallsBackToAllPublicMethodsWhenNoMain() {
        EntryPointResolver resolver = new EntryPointResolver();
        List<SootMethod> eps = resolver.resolve(List.of("fixtures.FixtureController"));
        assertEquals(3, eps.size());
        List<String> names = eps.stream().map(SootMethod::getName).sorted().toList();
        assertEquals(List.of("handleDelete", "handleGet", "handlePost"), names);
    }

    @Test
    void excludesPrivateMethodsFromFallback() {
        EntryPointResolver resolver = new EntryPointResolver();
        List<SootMethod> eps = resolver.resolve(List.of("fixtures.FixtureController"));
        assertTrue(eps.stream().noneMatch(m -> "secret".equals(m.getName())));
    }

    @Test
    void excludesConstructorAndInitializerFromFallback() {
        EntryPointResolver resolver = new EntryPointResolver();
        List<SootMethod> eps = resolver.resolve(List.of("fixtures.FixtureController"));
        assertTrue(eps.stream().noneMatch(m ->
            "<init>".equals(m.getName()) || "<clinit>".equals(m.getName())));
    }

    @Test
    void skipsMissingClassAndContinues() {
        EntryPointResolver resolver = new EntryPointResolver();
        List<SootMethod> eps = resolver.resolve(List.of(
            "fixtures.NonExistentClass",
            "fixtures.FixtureMain"
        ));
        assertEquals(1, eps.size());
        assertEquals("main", eps.get(0).getName());
    }

    @Test
    void warnsButReturnsEmptyWhenClassHasNoPublicMethods() {
        // FixtureEmpty は public メソッドが無い → 警告ログ + その1クラス分は空
        // ただし他に有効なクラスがあればそれが残る
        EntryPointResolver resolver = new EntryPointResolver();
        List<SootMethod> eps = resolver.resolve(List.of(
            "fixtures.FixtureEmpty",
            "fixtures.FixtureMain"
        ));
        assertEquals(1, eps.size());
        assertEquals("main", eps.get(0).getName());
    }

    @Test
    void throwsWhenAllClassesResolveToZero() {
        EntryPointResolver resolver = new EntryPointResolver();
        IllegalStateException e = assertThrows(IllegalStateException.class,
            () -> resolver.resolve(List.of("fixtures.FixtureEmpty")));
        assertTrue(e.getMessage().contains("No entry points"));
    }

    @Test
    void returnsEmptyForEmptyInput() {
        EntryPointResolver resolver = new EntryPointResolver();
        List<SootMethod> eps = resolver.resolve(List.of());
        assertEquals(0, eps.size());
    }
}
