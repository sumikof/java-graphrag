package io.github.sumikof.graphrag.soot;

/**
 * A single caller → callee edge in a Soot-generated call graph.
 * Signatures use Soot's native format, e.g. {@code <com.example.A: void foo()>}.
 */
public record CallGraphEdge(String caller, String callee) {}
