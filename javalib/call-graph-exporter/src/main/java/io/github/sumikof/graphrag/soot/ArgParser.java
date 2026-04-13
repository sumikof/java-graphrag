package io.github.sumikof.graphrag.soot;

import java.util.ArrayList;
import java.util.List;

public final class ArgParser {

    public record ParsedArgs(
        String classpath,
        String outputFile,
        List<String> entrypoints,
        String cgAlgorithm
    ) {}

    private ArgParser() {}

    public static ParsedArgs parse(String[] args) {
        String classpath = null;
        String output = null;
        String cgAlgorithm = "cha";
        List<String> entrypoints = new ArrayList<>();

        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "-classpath" -> classpath = requireNext(args, ++i, "-classpath");
                case "-output"    -> output    = requireNext(args, ++i, "-output");
                case "-entrypoint" -> entrypoints.add(requireNext(args, ++i, "-entrypoint"));
                case "-cg-algorithm" -> {
                    String v = requireNext(args, ++i, "-cg-algorithm");
                    if (!"cha".equals(v) && !"spark".equals(v)) {
                        throw new IllegalArgumentException(
                            "Invalid -cg-algorithm: " + v + " (expected: cha | spark)");
                    }
                    cgAlgorithm = v;
                }
                default -> throw new IllegalArgumentException("Unknown argument: " + args[i]);
            }
        }
        if (classpath == null) throw new IllegalArgumentException("-classpath is required");
        if (output == null)    throw new IllegalArgumentException("-output is required");
        return new ParsedArgs(classpath, output, List.copyOf(entrypoints), cgAlgorithm);
    }

    private static String requireNext(String[] args, int idx, String flag) {
        if (idx >= args.length) {
            throw new IllegalArgumentException("Missing value for " + flag);
        }
        return args[idx];
    }
}
