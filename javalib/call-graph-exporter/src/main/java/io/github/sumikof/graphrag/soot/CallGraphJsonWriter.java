package io.github.sumikof.graphrag.soot;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

public final class CallGraphJsonWriter {

    private CallGraphJsonWriter() {}

    public static void write(Path output, List<CallGraphEdge> edges) throws IOException {
        StringBuilder sb = new StringBuilder();
        if (edges.isEmpty()) {
            sb.append("[]\n");
        } else {
            sb.append("[\n");
            for (int i = 0; i < edges.size(); i++) {
                CallGraphEdge e = edges.get(i);
                sb.append("  {\"caller\": ")
                  .append(escape(e.caller()))
                  .append(", \"callee\": ")
                  .append(escape(e.callee()))
                  .append("}");
                if (i < edges.size() - 1) {
                    sb.append(",");
                }
                sb.append("\n");
            }
            sb.append("]\n");
        }
        Files.writeString(output, sb.toString(), StandardCharsets.UTF_8);
    }

    private static String escape(String s) {
        StringBuilder out = new StringBuilder("\"");
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '"'  -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                default -> {
                    if (c < 0x20) {
                        out.append(String.format("\\u%04x", (int) c));
                    } else {
                        out.append(c);
                    }
                }
            }
        }
        out.append('"');
        return out.toString();
    }
}
