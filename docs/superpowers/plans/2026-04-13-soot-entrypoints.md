# Soot エントリーポイント指定機能 実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Soot 呼び出しグラフ生成のエントリーポイント指定機能を追加し、大規模 Java プロジェクトでの解析時間を短縮する。あわせて CHA / SPARK の切り替えオプションを提供する。

**Architecture:** Python CLI (`graphrag.py ingest`) に新オプション (`--entrypoint` / `--entrypoints-file` / `--cg-algorithm`) を追加し、`IngestionPipeline` → `SootAnalyzer` 経由で Java subprocess に引き渡す。Java 側は `javalib/call-graph-exporter/` に Maven プロジェクトとして配置された `CallGraphExporter` (Java 21 / Soot 4.6.0) が受け取り、Soot Scene を構成してコールグラフ JSON を出力する。

**Tech Stack:** Python 3.12, pytest, argparse | Java 21, Maven 3.8+, Soot 4.6.0, JUnit 5, Maven Shade Plugin

**Design Spec:** `docs/superpowers/specs/2026-04-13-soot-entrypoints-design.md`

---

## 実装前の確認

このプランは以下を前提とする:

- `mvn -version` で Maven 3.8 以降
- `java -version` で OpenJDK 21 以降
- `.venv/` が存在し `pip install -e .` 済み
- `PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v` で既存 235 件が全パス
- `javalib/call-graph-exporter/pom.xml` と stub `CallGraphExporter.java` は **すでに存在** (コミット `a5f0826`)

未充足の場合はこのプランに入る前に環境を整えること。

---

## File Structure

### 新規作成 (Java 側)

| パス | 責務 |
|---|---|
| `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/ArgParser.java` | コマンドライン引数パース (依存ゼロ、record POJO) |
| `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphEdge.java` | caller/callee ペアの record (SootRunner / CallGraphJsonWriter 共通) |
| `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphJsonWriter.java` | `List<CallGraphEdge>` → JSON ファイル (依存ゼロ、手書き) |
| `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/EntryPointResolver.java` | クラス名リスト → `List<SootMethod>` (main 優先, public フォールバック) |
| `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/SootRunner.java` | Soot Scene 初期化、コールグラフ生成、Edge 変換 |
| `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/ArgParserTest.java` | JUnit 5 |
| `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/CallGraphJsonWriterTest.java` | JUnit 5 |
| `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/EntryPointResolverTest.java` | JUnit 5 (Soot 依存、フィクスチャ使用) |
| `javalib/call-graph-exporter/src/test/java/fixtures/FixtureMain.java` | テスト用: `main(String[])` を持つクラス |
| `javalib/call-graph-exporter/src/test/java/fixtures/FixtureController.java` | テスト用: main 無し、複数 public メソッド |
| `javalib/call-graph-exporter/src/test/java/fixtures/FixtureEmpty.java` | テスト用: public メソッド無し |
| `javalib/call-graph-exporter/src/test/java/fixtures/FixtureCallsHelper.java` | smoke test 用: `FixtureHelper.run()` を呼ぶ |
| `javalib/call-graph-exporter/src/test/java/fixtures/FixtureHelper.java` | smoke test 用: 呼ばれる側 |

### 新規作成 (Python 側)

| パス | 責務 |
|---|---|
| `pipeline/entrypoints_file.py` | `--entrypoints-file` 読み込みユーティリティ |
| `tests/unit/test_entrypoints_file.py` | pytest |
| `tests/unit/test_graphrag_cli.py` | `graphrag.py` の argparse 検証 |

### 修正 (Java 側)

| パス | 変更概要 |
|---|---|
| `javalib/call-graph-exporter/pom.xml` | JUnit 5 依存追加、Surefire Plugin 追加 |
| `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphExporter.java` | stub を削除、`ArgParser → SootRunner → CallGraphJsonWriter` の配線を記述 |

### 修正 (Python 側)

| パス | 変更概要 |
|---|---|
| `analyzers/soot_analyzer.py` | `analyze(..., entrypoints, cg_algorithm)` に拡張 |
| `tests/unit/test_soot_analyzer.py` | 新オプション用テスト追加 |
| `pipeline/ingestion_pipeline.py` | `IngestionConfig` 拡張、警告ログ、`SootAnalyzer.analyze` 呼び出し更新 |
| `tests/unit/test_ingestion_pipeline.py` | 警告・引き回しテスト追加 |
| `graphrag.py` | バリデータ関数、argparse 定義、`cmd_ingest` の和集合化 |

### 修正 (ドキュメント)

| パス | 変更概要 |
|---|---|
| `README.md` | §8.1 JDK/Maven 要件、§8.2.1 ビルド手順 (新規)、§8.4 例更新、§8.4.1 エントリーポイント指定説明、§8.8 Java テスト手順 |

---

## Task 1: Java プロジェクトの pom.xml に JUnit 5 依存を追加

**Files:**
- Modify: `javalib/call-graph-exporter/pom.xml`

**理由:** 以降の Java タスクでは TDD を行うため、事前に JUnit 5 を有効にしておく必要がある。

- [ ] **Step 1: pom.xml に JUnit 5 依存 + Surefire Plugin を追加**

`<dependencies>` セクションの `</dependencies>` 直前に追加:

```xml
        <dependency>
            <groupId>org.junit.jupiter</groupId>
            <artifactId>junit-jupiter</artifactId>
            <version>5.10.2</version>
            <scope>test</scope>
        </dependency>
```

`<build>` → `<plugins>` の末尾 (shade plugin の後) に追加:

```xml
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-surefire-plugin</artifactId>
                <version>3.2.5</version>
            </plugin>
```

- [ ] **Step 2: pom.xml の整合性を検証**

Run:
```bash
cd javalib/call-graph-exporter && mvn validate
```

Expected: `BUILD SUCCESS`

- [ ] **Step 3: テストコンパイルが通ることを確認 (空でも可)**

Run:
```bash
cd javalib/call-graph-exporter && mvn test-compile
```

Expected: `BUILD SUCCESS`。初回は Soot と JUnit の依存をダウンロードする (数分かかる場合あり)。

- [ ] **Step 4: Commit**

```bash
git add javalib/call-graph-exporter/pom.xml
git commit -m "build(java): add JUnit 5 and Surefire to call-graph-exporter"
```

---

## Task 2: Java `ArgParser` を TDD で実装

**Files:**
- Create: `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/ArgParserTest.java`
- Create: `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/ArgParser.java`

- [ ] **Step 1: `ArgParserTest` を作成 (最小の 1 テストのみ)**

ファイル `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/ArgParserTest.java`:

```java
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
}
```

- [ ] **Step 2: テスト実行 → コンパイルエラーで失敗することを確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=ArgParserTest
```

Expected: コンパイルエラー (`ArgParser` シンボル不明)

- [ ] **Step 3: `ArgParser.java` の最小実装を作成**

ファイル `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/ArgParser.java`:

```java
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
```

- [ ] **Step 4: テスト再実行 → 成功を確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=ArgParserTest
```

Expected: `Tests run: 1, Failures: 0, Errors: 0, Skipped: 0` / `BUILD SUCCESS`

- [ ] **Step 5: 残りのテストを `ArgParserTest` に追加**

`ArgParserTest.java` の既存 `parsesRequiredArgs` メソッドの後に追加:

```java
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
```

- [ ] **Step 6: 全 ArgParser テストを実行**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=ArgParserTest
```

Expected: `Tests run: 9, Failures: 0, Errors: 0`

- [ ] **Step 7: Commit**

```bash
git add javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/ArgParser.java \
        javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/ArgParserTest.java
git commit -m "feat(java): add ArgParser for CallGraphExporter CLI"
```

---

## Task 3: Java `CallGraphEdge` record と `CallGraphJsonWriter` を TDD で実装

**Files:**
- Create: `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphEdge.java`
- Create: `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/CallGraphJsonWriterTest.java`
- Create: `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphJsonWriter.java`

- [ ] **Step 1: `CallGraphEdge` を先に作成 (record、テスト不要)**

ファイル `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphEdge.java`:

```java
package io.github.sumikof.graphrag.soot;

/**
 * A single caller → callee edge in a Soot-generated call graph.
 * Signatures use Soot's native format, e.g. {@code <com.example.A: void foo()>}.
 */
public record CallGraphEdge(String caller, String callee) {}
```

- [ ] **Step 2: `CallGraphJsonWriterTest` に最初のテストを書く**

ファイル `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/CallGraphJsonWriterTest.java`:

```java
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
}
```

- [ ] **Step 3: テスト実行 → コンパイルエラーを確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=CallGraphJsonWriterTest
```

Expected: コンパイルエラー (`CallGraphJsonWriter` 不明)

- [ ] **Step 4: `CallGraphJsonWriter` の最小実装を作成**

ファイル `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphJsonWriter.java`:

```java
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
```

- [ ] **Step 5: 最初のテスト実行 → 成功を確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=CallGraphJsonWriterTest
```

Expected: `Tests run: 1, Failures: 0`

- [ ] **Step 6: 残りのテストを追加**

`CallGraphJsonWriterTest.java` に追加:

```java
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
```

- [ ] **Step 7: 全 CallGraphJsonWriter テストを実行**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=CallGraphJsonWriterTest
```

Expected: `Tests run: 5, Failures: 0`

- [ ] **Step 8: Commit**

```bash
git add javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphEdge.java \
        javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphJsonWriter.java \
        javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/CallGraphJsonWriterTest.java
git commit -m "feat(java): add CallGraphEdge and CallGraphJsonWriter"
```

---

## Task 4: Java テスト用フィクスチャクラスを作成

**Files:**
- Create: `javalib/call-graph-exporter/src/test/java/fixtures/FixtureMain.java`
- Create: `javalib/call-graph-exporter/src/test/java/fixtures/FixtureController.java`
- Create: `javalib/call-graph-exporter/src/test/java/fixtures/FixtureEmpty.java`
- Create: `javalib/call-graph-exporter/src/test/java/fixtures/FixtureHelper.java`
- Create: `javalib/call-graph-exporter/src/test/java/fixtures/FixtureCallsHelper.java`

**理由:** `EntryPointResolver` と `SootRunner` のテストで、Soot が実際にロードできるコンパイル済みクラスが必要。`src/test/java/fixtures/` に置くと Maven が `target/test-classes/fixtures/` にコンパイルしてくれる。テストはこのディレクトリを Soot classpath に設定して使う。

- [ ] **Step 1: `FixtureMain.java` を作成**

```java
package fixtures;

public class FixtureMain {
    public static void main(String[] args) {
        System.out.println("fixture main");
    }

    public void helper() {
        // 補助メソッド。main がある場合 resolver はこれを選ばない
    }
}
```

- [ ] **Step 2: `FixtureController.java` を作成**

```java
package fixtures;

public class FixtureController {
    public void handleGet() {}
    public void handlePost() {}
    public void handleDelete() {}
    private void secret() {}   // public でないので選ばれない
}
```

- [ ] **Step 3: `FixtureEmpty.java` を作成**

```java
package fixtures;

public class FixtureEmpty {
    private void hidden() {}
}
```

- [ ] **Step 4: `FixtureHelper.java` を作成**

```java
package fixtures;

public class FixtureHelper {
    public void run() {
        // 呼ばれる側。smoke test でコールグラフ上に出現する
    }
}
```

- [ ] **Step 5: `FixtureCallsHelper.java` を作成**

```java
package fixtures;

public class FixtureCallsHelper {
    public static void main(String[] args) {
        new FixtureHelper().run();
    }
}
```

- [ ] **Step 6: フィクスチャがコンパイルできることを確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn test-compile
```

Expected: `BUILD SUCCESS`。`target/test-classes/fixtures/*.class` が生成される。

- [ ] **Step 7: 生成された .class を確認**

Run:
```bash
ls javalib/call-graph-exporter/target/test-classes/fixtures/
```

Expected: `FixtureCallsHelper.class FixtureController.class FixtureEmpty.class FixtureHelper.class FixtureMain.class`

- [ ] **Step 8: Commit**

```bash
git add javalib/call-graph-exporter/src/test/java/fixtures/
git commit -m "test(java): add Soot test fixtures"
```

---

## Task 5: Java `EntryPointResolver` を TDD で実装

**Files:**
- Create: `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/EntryPointResolverTest.java`
- Create: `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/EntryPointResolver.java`

**注意:** Soot は `Scene.v()` などグローバル singleton を使うため、テスト間で状態を汚染しないよう `@BeforeEach` で `G.reset()` を呼ぶ必要がある。各テストは独立して Soot Scene を立ち上げなおす。

- [ ] **Step 1: `EntryPointResolverTest` を作成 (最初のテスト)**

ファイル `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/EntryPointResolverTest.java`:

```java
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
}
```

- [ ] **Step 2: テスト実行 → コンパイルエラーを確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=EntryPointResolverTest
```

Expected: コンパイルエラー (`EntryPointResolver` 不明)

- [ ] **Step 3: `EntryPointResolver` を実装**

ファイル `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/EntryPointResolver.java`:

```java
package io.github.sumikof.graphrag.soot;

import soot.Scene;
import soot.SootClass;
import soot.SootMethod;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.logging.Logger;

public final class EntryPointResolver {

    private static final Logger LOG = Logger.getLogger(EntryPointResolver.class.getName());

    public List<SootMethod> resolve(List<String> classNames) {
        List<SootMethod> result = new ArrayList<>();
        for (String name : classNames) {
            SootClass klass;
            try {
                klass = Scene.v().loadClassAndSupport(name);
                klass.setApplicationClass();
            } catch (Exception e) {
                LOG.warning("Class not found, skipping: " + name);
                continue;
            }

            Optional<SootMethod> main = findMain(klass);
            if (main.isPresent()) {
                result.add(main.get());
                LOG.info("Entry point (main): " + main.get().getSignature());
                continue;
            }

            List<SootMethod> publics = klass.getMethods().stream()
                .filter(SootMethod::isPublic)
                .filter(m -> !isConstructorOrInitializer(m))
                .toList();

            if (publics.isEmpty()) {
                LOG.warning("No public methods found on " + name);
            } else {
                result.addAll(publics);
                LOG.info("Entry points (public x" + publics.size() + "): " + name);
            }
        }
        if (!classNames.isEmpty() && result.isEmpty()) {
            throw new IllegalStateException(
                "No entry points could be resolved from the specified classes");
        }
        return result;
    }

    private static Optional<SootMethod> findMain(SootClass klass) {
        return klass.getMethods().stream()
            .filter(m -> m.isPublic()
                && m.isStatic()
                && "main".equals(m.getName())
                && m.getParameterCount() == 1
                && "java.lang.String[]".equals(m.getParameterType(0).toString())
                && "void".equals(m.getReturnType().toString()))
            .findFirst();
    }

    private static boolean isConstructorOrInitializer(SootMethod m) {
        String name = m.getName();
        return "<init>".equals(name) || "<clinit>".equals(name);
    }
}
```

- [ ] **Step 4: 最初のテスト実行 → 成功を確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=EntryPointResolverTest
```

Expected: `Tests run: 1, Failures: 0`

- [ ] **Step 5: 残りのテストを追加**

`EntryPointResolverTest.java` に追加:

```java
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
```

- [ ] **Step 6: 全 EntryPointResolver テストを実行**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=EntryPointResolverTest
```

Expected: `Tests run: 8, Failures: 0`

- [ ] **Step 7: Commit**

```bash
git add javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/EntryPointResolver.java \
        javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/EntryPointResolverTest.java
git commit -m "feat(java): add EntryPointResolver with main/public fallback"
```

---

## Task 6: Java `SootRunner` を実装

**Files:**
- Create: `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/SootRunner.java`

**注:** `SootRunner` は Soot の副作用が大きいため、単体テストは次タスク (smoke test) で `CallGraphExporter` と統合して検証する。この単体では Soot の Options 設定とコールグラフ取得を実装するだけ。

- [ ] **Step 1: `SootRunner.java` を作成**

ファイル `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/SootRunner.java`:

```java
package io.github.sumikof.graphrag.soot;

import soot.PackManager;
import soot.Scene;
import soot.SootMethod;
import soot.jimple.toolkits.callgraph.CallGraph;
import soot.options.Options;

import java.util.ArrayList;
import java.util.List;

public final class SootRunner {

    public List<CallGraphEdge> run(
        String classpath,
        List<String> entrypointClasses,
        String cgAlgorithm
    ) {
        Options.v().set_soot_classpath(classpath);
        Options.v().set_whole_program(true);
        Options.v().set_allow_phantom_refs(true);
        Options.v().set_prepend_classpath(true);
        Options.v().set_no_bodies_for_excluded(true);
        Options.v().setPhaseOption("cg", "enabled:true");

        switch (cgAlgorithm) {
            case "cha" -> {
                Options.v().setPhaseOption("cg.cha", "enabled:true");
                Options.v().setPhaseOption("cg.spark", "enabled:false");
            }
            case "spark" -> {
                Options.v().setPhaseOption("cg.cha", "enabled:false");
                Options.v().setPhaseOption("cg.spark", "enabled:true");
            }
            default -> throw new IllegalArgumentException(
                "Unknown algorithm: " + cgAlgorithm);
        }

        Scene.v().loadNecessaryClasses();

        List<SootMethod> eps = new EntryPointResolver().resolve(entrypointClasses);
        if (!eps.isEmpty()) {
            Scene.v().setEntryPoints(eps);
        }

        PackManager.v().runPacks();
        CallGraph cg = Scene.v().getCallGraph();

        List<CallGraphEdge> edges = new ArrayList<>();
        for (soot.jimple.toolkits.callgraph.Edge e : cg) {
            SootMethod src = e.src();
            SootMethod tgt = e.tgt();
            if (src == null || tgt == null) continue;
            edges.add(new CallGraphEdge(src.getSignature(), tgt.getSignature()));
        }
        return edges;
    }
}
```

- [ ] **Step 2: コンパイルだけ確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn compile
```

Expected: `BUILD SUCCESS`

- [ ] **Step 3: Commit**

```bash
git add javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/SootRunner.java
git commit -m "feat(java): add SootRunner for whole-program call graph"
```

---

## Task 7: Java `CallGraphExporter` (main) の本実装と smoke test

**Files:**
- Modify: `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphExporter.java`
- Create/Modify: `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/SootRunnerSmokeTest.java`

- [ ] **Step 1: 既存 `CallGraphExporter.java` の stub を本実装に置き換え**

ファイル `javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphExporter.java` を全置換:

```java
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
```

- [ ] **Step 2: コンパイル確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn compile
```

Expected: `BUILD SUCCESS`

- [ ] **Step 3: smoke test クラスを作成**

ファイル `javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/SootRunnerSmokeTest.java`:

```java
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
```

- [ ] **Step 4: smoke test 実行**

Run:
```bash
cd javalib/call-graph-exporter && mvn test -Dtest=SootRunnerSmokeTest
```

Expected: `Tests run: 3, Failures: 0`。Soot ログが大量に出るが最終的に BUILD SUCCESS。

> 💡 SPARK が Java 21 bytecode でエラーになる場合は、Task 補足「Soot 互換性対応」を参照。

- [ ] **Step 5: Commit**

```bash
git add javalib/call-graph-exporter/src/main/java/io/github/sumikof/graphrag/soot/CallGraphExporter.java \
        javalib/call-graph-exporter/src/test/java/io/github/sumikof/graphrag/soot/SootRunnerSmokeTest.java
git commit -m "feat(java): wire CallGraphExporter main and add smoke test"
```

---

## Task 8: Java 全テスト実行と fat JAR ビルド検証

**Files:** (変更なし、検証のみ)

- [ ] **Step 1: 全 Java テスト実行**

Run:
```bash
cd javalib/call-graph-exporter && mvn test
```

Expected: 全テストが成功。例: `Tests run: 25, Failures: 0, Errors: 0, Skipped: 0`

- [ ] **Step 2: fat JAR をビルド**

Run:
```bash
cd javalib/call-graph-exporter && mvn package
```

Expected: `BUILD SUCCESS`。`target/call-graph-exporter.jar` が生成される。

- [ ] **Step 3: JAR のエントリーポイント検証 (--help を期待、引数無しで usage 表示)**

Run:
```bash
java -jar javalib/call-graph-exporter/target/call-graph-exporter.jar
```

Expected: stderr に `Argument error: -classpath is required` と usage が出力され、exit code 2 で終了

- [ ] **Step 4: JAR を使って fixture クラスに対して smoke 実行**

Run:
```bash
java -jar javalib/call-graph-exporter/target/call-graph-exporter.jar \
    -classpath javalib/call-graph-exporter/target/test-classes \
    -output /tmp/smoke_cg.json \
    -entrypoint fixtures.FixtureCallsHelper \
    -cg-algorithm cha
```

Expected: exit 0、`/tmp/smoke_cg.json` が生成される。

- [ ] **Step 5: 出力 JSON が Python 側 `parse_call_graph` で読めるかチェック**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -c "
from analyzers.soot_analyzer import SootAnalyzer
a = SootAnalyzer(soot_jar_path='/dummy')
r = a.parse_call_graph('/tmp/smoke_cg.json')
print(f'edges={len(r.edges)}, error={r.error}')
assert r.error is None
assert len(r.edges) > 0
print('OK')
"
```

Expected: `edges=N, error=None` (N≥1) → `OK`

- [ ] **Step 6: Commit (この時点では何も変更していないので commit 不要。ただし確認を記録したい場合は empty commit でも可)**

省略

---

## Task 9: Python `pipeline/entrypoints_file.py` を TDD で実装

**Files:**
- Create: `tests/unit/test_entrypoints_file.py`
- Create: `pipeline/entrypoints_file.py`

- [ ] **Step 1: テストファイルを作成 (最初のテスト)**

ファイル `tests/unit/test_entrypoints_file.py`:

```python
"""Unit tests for pipeline.entrypoints_file."""

from pathlib import Path

import pytest

from pipeline.entrypoints_file import load_entrypoints_file


def test_reads_single_class(tmp_path: Path) -> None:
    f = tmp_path / "entrypoints.txt"
    f.write_text("com.example.BatchAMain\n", encoding="utf-8")
    assert load_entrypoints_file(f) == ["com.example.BatchAMain"]
```

- [ ] **Step 2: テスト実行 → ImportError で失敗**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_entrypoints_file.py -v
```

Expected: `ModuleNotFoundError: No module named 'pipeline.entrypoints_file'`

- [ ] **Step 3: `pipeline/entrypoints_file.py` を作成**

ファイル `pipeline/entrypoints_file.py`:

```python
"""Utility to load entrypoint class names from a text file."""
from pathlib import Path


def load_entrypoints_file(path: str | Path) -> list[str]:
    """Read an entrypoints file: 1 class per line, '#' comments, blank lines skipped.

    Returns the list of class names in file order. Raises FileNotFoundError if
    the file does not exist.
    """
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    result: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        result.append(stripped)
    return result
```

- [ ] **Step 4: テスト再実行 → 成功**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_entrypoints_file.py -v
```

Expected: `1 passed`

- [ ] **Step 5: 残りのテストを追加**

`tests/unit/test_entrypoints_file.py` に追加:

```python
def test_reads_multiple_classes_in_order(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text(
        "com.example.A\n"
        "com.example.B\n"
        "com.example.C\n",
        encoding="utf-8",
    )
    assert load_entrypoints_file(f) == [
        "com.example.A",
        "com.example.B",
        "com.example.C",
    ]


def test_skips_blank_lines(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("com.A\n\n\ncom.B\n\n", encoding="utf-8")
    assert load_entrypoints_file(f) == ["com.A", "com.B"]


def test_skips_comment_lines(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text(
        "# header comment\n"
        "com.A\n"
        "# mid comment\n"
        "com.B\n",
        encoding="utf-8",
    )
    assert load_entrypoints_file(f) == ["com.A", "com.B"]


def test_empty_file_returns_empty_list(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("", encoding="utf-8")
    assert load_entrypoints_file(f) == []


def test_only_comments_and_blanks_returns_empty(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("# a\n\n# b\n\n", encoding="utf-8")
    assert load_entrypoints_file(f) == []


def test_strips_whitespace_around_class_name(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("  com.example.A  \n\tcom.example.B\t\n", encoding="utf-8")
    assert load_entrypoints_file(f) == ["com.example.A", "com.example.B"]


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    missing = tmp_path / "nope.txt"
    with pytest.raises(FileNotFoundError):
        load_entrypoints_file(missing)


def test_accepts_path_object_and_string(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("com.A\n", encoding="utf-8")
    assert load_entrypoints_file(f) == ["com.A"]
    assert load_entrypoints_file(str(f)) == ["com.A"]


def test_utf8_comment_works(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text(
        "# 日本語コメント\n"
        "com.example.A\n",
        encoding="utf-8",
    )
    assert load_entrypoints_file(f) == ["com.example.A"]
```

- [ ] **Step 6: 全テスト実行**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_entrypoints_file.py -v
```

Expected: `10 passed`

- [ ] **Step 7: Commit**

```bash
git add pipeline/entrypoints_file.py tests/unit/test_entrypoints_file.py
git commit -m "feat(pipeline): add entrypoints_file loader"
```

---

## Task 10: Python `SootAnalyzer.analyze` に `entrypoints` / `cg_algorithm` を追加 (TDD)

**Files:**
- Modify: `analyzers/soot_analyzer.py`
- Modify: `tests/unit/test_soot_analyzer.py`

- [ ] **Step 1: 新規テストを `tests/unit/test_soot_analyzer.py` の末尾に追加**

既存ファイルの末尾 (最終行の後ろ) に追加:

```python


# ---------------------------------------------------------------------------
# analyze — entrypoints and cg_algorithm (NEW)
# ---------------------------------------------------------------------------

class TestAnalyzeEntryPointsAndCgAlgorithm:
    def test_passes_single_entrypoint_to_command(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp", entrypoints=["com.example.A"])
        cmd = mock_run.call_args[0][0]
        assert "-entrypoint" in cmd
        assert cmd[cmd.index("-entrypoint") + 1] == "com.example.A"

    def test_passes_multiple_entrypoints_in_order(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze(
                "/cp", entrypoints=["com.A", "com.B", "com.C"],
            )
        cmd = mock_run.call_args[0][0]
        # 各 -entrypoint の直後にクラス名が来る
        indices = [i for i, v in enumerate(cmd) if v == "-entrypoint"]
        assert len(indices) == 3
        assert [cmd[i + 1] for i in indices] == ["com.A", "com.B", "com.C"]

    def test_empty_entrypoints_omits_flag(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp", entrypoints=[])
        cmd = mock_run.call_args[0][0]
        assert "-entrypoint" not in cmd

    def test_none_entrypoints_omits_flag(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp", entrypoints=None)
        cmd = mock_run.call_args[0][0]
        assert "-entrypoint" not in cmd

    def test_default_cg_algorithm_is_cha(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp")
        cmd = mock_run.call_args[0][0]
        assert "-cg-algorithm" in cmd
        assert cmd[cmd.index("-cg-algorithm") + 1] == "cha"

    def test_cg_algorithm_spark_passed_through(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp", cg_algorithm="spark")
        cmd = mock_run.call_args[0][0]
        assert cmd[cmd.index("-cg-algorithm") + 1] == "spark"
```

- [ ] **Step 2: テスト実行 → 失敗を確認 (まだ `-cg-algorithm` が cmd に入っていない)**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_soot_analyzer.py::TestAnalyzeEntryPointsAndCgAlgorithm -v
```

Expected: 少なくとも `test_default_cg_algorithm_is_cha` と `test_passes_single_entrypoint_to_command` が FAIL

- [ ] **Step 3: `analyzers/soot_analyzer.py` の `analyze` を拡張**

現在の `analyze` メソッド (行 30〜) を全置換:

```python
    def analyze(
        self,
        classpath: str,
        entrypoints: list[str] | None = None,
        cg_algorithm: str = "cha",
        output_file: str | None = None,
    ) -> SootAnalysisResult:
        """
        Run Soot on the given classpath to generate a call graph.

        The Soot JAR is expected to accept:
          -classpath <classpath>
          -output <output_file>
          -cg-algorithm {cha|spark}
          -entrypoint <class> (repeatable)

        Writes a JSON file with structure: [{"caller": "sig1", "callee": "sig2"}, ...]

        If output_file is None, uses a temp file.
        Returns SootAnalysisResult with CALLS edges.
        """
        use_temp = output_file is None
        tmp = None
        try:
            if use_temp:
                tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
                tmp.close()
                output_file = tmp.name

            cmd = [
                self._java,
                "-jar", self._soot_jar,
                "-classpath", classpath,
                "-output", output_file,
                "-cg-algorithm", cg_algorithm,
            ]
            for ep in (entrypoints or []):
                cmd.extend(["-entrypoint", ep])

            logger.debug("Running Soot: %s", " ".join(cmd))
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=True,
            )
            if result.stderr:
                logger.debug("Soot stderr: %s", result.stderr)

            return self.parse_call_graph(output_file)

        except FileNotFoundError as e:
            logger.error("Soot JAR or Java executable not found: %s", e)
            return SootAnalysisResult(error=str(e))
        except subprocess.CalledProcessError as e:
            logger.error("Soot process failed (returncode=%d): %s", e.returncode, e.stderr)
            return SootAnalysisResult(error=str(e))
        except Exception as e:  # noqa: BLE001
            logger.error("Unexpected error running Soot: %s", e)
            return SootAnalysisResult(error=str(e))
        finally:
            if use_temp and tmp is not None:
                try:
                    Path(tmp.name).unlink(missing_ok=True)
                except Exception:  # noqa: BLE001
                    pass
```

- [ ] **Step 4: 新規テストを再実行 → 成功を確認**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_soot_analyzer.py::TestAnalyzeEntryPointsAndCgAlgorithm -v
```

Expected: `6 passed`

- [ ] **Step 5: `test_soot_analyzer.py` 全体が通ることを確認 (後方互換のチェック)**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_soot_analyzer.py -v
```

Expected: 既存 16 + 新規 6 = 22 件すべて成功

- [ ] **Step 6: Commit**

```bash
git add analyzers/soot_analyzer.py tests/unit/test_soot_analyzer.py
git commit -m "feat(analyzers): extend SootAnalyzer with entrypoints and cg_algorithm"
```

---

## Task 11: Python `IngestionConfig` / `IngestionPipeline` の拡張 (TDD)

**Files:**
- Modify: `pipeline/ingestion_pipeline.py`
- Modify: `tests/unit/test_ingestion_pipeline.py`

- [ ] **Step 1: `tests/unit/test_ingestion_pipeline.py` に新規テストを追加**

既存ファイルの末尾 (最後のテストの後) に追加:

```python


# ---------------------------------------------------------------------------
# Entrypoints and cg_algorithm propagation (NEW)
# ---------------------------------------------------------------------------

class TestEntrypointsPropagation:
    def test_warning_when_bytecode_without_entrypoints(self, caplog):
        """--bytecode 指定・エントリーポイント未指定で warning が出る"""
        import logging
        config = IngestionConfig(
            bytecode_classpath="/fake/classes",
            soot_jar_path="/fake/soot.jar",
            entrypoints=[],
        )
        builder = MagicMock()
        embedder = MagicMock()
        pipeline = IngestionPipeline(builder, embedder, config)

        with caplog.at_level(logging.WARNING, logger="pipeline.ingestion_pipeline"):
            with patch("pipeline.ingestion_pipeline.SootAnalyzer") as mock_soot:
                mock_soot.return_value.analyze.return_value = MagicMock(
                    error=None, edges=[]
                )
                pipeline.run()

        assert any(
            "エントリーポイントが未指定" in rec.message
            for rec in caplog.records
        )

    def test_no_warning_when_entrypoints_provided(self, caplog):
        import logging
        config = IngestionConfig(
            bytecode_classpath="/fake/classes",
            soot_jar_path="/fake/soot.jar",
            entrypoints=["com.example.A"],
        )
        builder = MagicMock()
        embedder = MagicMock()
        pipeline = IngestionPipeline(builder, embedder, config)

        with caplog.at_level(logging.WARNING, logger="pipeline.ingestion_pipeline"):
            with patch("pipeline.ingestion_pipeline.SootAnalyzer") as mock_soot:
                mock_soot.return_value.analyze.return_value = MagicMock(
                    error=None, edges=[]
                )
                pipeline.run()

        assert not any(
            "エントリーポイントが未指定" in rec.message
            for rec in caplog.records
        )

    def test_entrypoints_forwarded_to_soot_analyzer(self):
        config = IngestionConfig(
            bytecode_classpath="/fake/cp",
            soot_jar_path="/fake/soot.jar",
            entrypoints=["com.example.A", "com.example.B"],
            cg_algorithm="spark",
        )
        builder = MagicMock()
        embedder = MagicMock()
        pipeline = IngestionPipeline(builder, embedder, config)

        with patch("pipeline.ingestion_pipeline.SootAnalyzer") as mock_soot:
            mock_soot.return_value.analyze.return_value = MagicMock(
                error=None, edges=[]
            )
            pipeline.run()

        mock_soot.return_value.analyze.assert_called_once_with(
            "/fake/cp",
            entrypoints=["com.example.A", "com.example.B"],
            cg_algorithm="spark",
        )

    def test_no_warning_when_bytecode_not_provided(self, caplog):
        """--bytecode 未指定なら warning は出ない (Soot 解析自体がスキップ)"""
        import logging
        config = IngestionConfig(
            java_source_dir=None,
            bytecode_classpath=None,
            entrypoints=[],
        )
        builder = MagicMock()
        embedder = MagicMock()
        pipeline = IngestionPipeline(builder, embedder, config)

        with caplog.at_level(logging.WARNING, logger="pipeline.ingestion_pipeline"):
            pipeline.run()

        assert not any(
            "エントリーポイントが未指定" in rec.message
            for rec in caplog.records
        )
```

- [ ] **Step 2: テスト実行 → 失敗を確認**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py::TestEntrypointsPropagation -v
```

Expected: FAIL (`IngestionConfig` に `entrypoints` が無い、等)

- [ ] **Step 3: `pipeline/ingestion_pipeline.py` の `IngestionConfig` を拡張**

`IngestionConfig` dataclass 定義 (既存) を置換:

```python
@dataclass
class IngestionConfig:
    java_source_dir: str | None = None
    bytecode_classpath: str | None = None
    ddl_dir: str | None = None
    document_paths: list[str] = field(default_factory=list)
    soot_jar_path: str | None = None
    schema_name: str | None = None
    doc_type: str = "design_doc"
    entrypoints: list[str] = field(default_factory=list)
    cg_algorithm: str = "cha"
```

- [ ] **Step 4: `IngestionPipeline.run()` の Step 4 (Soot 解析) を更新**

現在の "Step 4: Bytecode analysis (Soot)" ブロックを置換:

```python
        # Step 4: Bytecode analysis (Soot)
        if cfg.bytecode_classpath and cfg.soot_jar_path:
            if not cfg.entrypoints:
                logger.warning(
                    "--bytecode が指定されましたがエントリーポイントが未指定です。"
                    "全クラスをエントリーポイントとして扱うため解析に時間がかかる可能性があります。"
                    "高速化のため --entrypoint または --entrypoints-file の利用を検討してください。"
                )
            logger.info(
                "Analyzing bytecode via Soot: %s (entrypoints=%d, cg=%s)",
                cfg.bytecode_classpath, len(cfg.entrypoints), cfg.cg_algorithm,
            )
            soot_analyzer = SootAnalyzer(soot_jar_path=cfg.soot_jar_path)
            soot_result = soot_analyzer.analyze(
                cfg.bytecode_classpath,
                entrypoints=cfg.entrypoints,
                cg_algorithm=cfg.cg_algorithm,
            )
            if soot_result.error:
                logger.warning("Soot analysis failed: %s", soot_result.error)
            else:
                all_edges.extend(soot_result.edges)
```

- [ ] **Step 5: 新規テストを再実行 → 成功を確認**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py::TestEntrypointsPropagation -v
```

Expected: `4 passed`

- [ ] **Step 6: `test_ingestion_pipeline.py` 全体を確認 (回帰)**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py -v
```

Expected: 既存 + 新規 4 件、全てパス

- [ ] **Step 7: Commit**

```bash
git add pipeline/ingestion_pipeline.py tests/unit/test_ingestion_pipeline.py
git commit -m "feat(pipeline): propagate entrypoints and cg_algorithm through ingestion"
```

---

## Task 12: Python `graphrag.py` CLI 拡張 (TDD)

**Files:**
- Modify: `graphrag.py`
- Create: `tests/unit/test_graphrag_cli.py`

- [ ] **Step 1: `tests/unit/test_graphrag_cli.py` を作成 (最初のテスト)**

ファイル `tests/unit/test_graphrag_cli.py`:

```python
"""Unit tests for graphrag.py CLI argument parsing (ingest subcommand)."""

import argparse
from pathlib import Path

import pytest

from graphrag import build_parser


@pytest.fixture
def parser() -> argparse.ArgumentParser:
    return build_parser()


class TestIngestEntrypointOptions:
    def test_entrypoint_can_be_repeated(self, parser):
        args = parser.parse_args([
            "ingest",
            "--bytecode", "/cp",
            "--soot-jar", "/jar",
            "--entrypoint", "com.example.A",
            "--entrypoint", "com.example.B",
        ])
        assert args.entrypoints == ["com.example.A", "com.example.B"]
```

- [ ] **Step 2: テスト実行 → AttributeError または ImportError で失敗**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py -v
```

Expected: `build_parser` がエクスポートされていない、または `--entrypoint` 引数が未定義で FAIL

> ℹ️ `build_parser` は既に `graphrag.py` で定義されているので、`from graphrag import build_parser` は成功するはず。失敗するのは `--entrypoint` が未定義のため。

- [ ] **Step 3: `graphrag.py` に import / バリデータ / argparse 定義を追加**

まず `graphrag.py` の import セクション (先頭付近) の `import json` の後に追加:

```python
import re
from pathlib import Path
```

続いて `build_parser` 定義の前 (行 218 付近) に追加:

```python
# ---------------------------------------------------------------------------
# バリデータ
# ---------------------------------------------------------------------------

_CLASS_NAME_RE = re.compile(
    r"^[A-Za-z_$][A-Za-z0-9_$]*(\.[A-Za-z_$][A-Za-z0-9_$]*)*$"
)


def _validate_class_name(value: str) -> str:
    if not _CLASS_NAME_RE.match(value):
        raise argparse.ArgumentTypeError(
            f"不正なクラス名形式: {value!r} "
            f"(完全修飾名を指定してください。例: com.example.Foo)"
        )
    return value


def _validate_entrypoints_file(value: str) -> str:
    p = Path(value)
    if not p.is_file():
        raise argparse.ArgumentTypeError(
            f"エントリーポイントファイルが見つかりません: {value}"
        )
    return str(p)
```

次に、ingest サブパーサの定義 (`p_ingest.add_argument("--soot-jar", ...)` の直後) に追加:

```python
    p_ingest.add_argument(
        "--entrypoint", metavar="CLASS",
        action="append", dest="entrypoints", default=[],
        type=_validate_class_name,
        help="Soot解析のエントリーポイントクラス (完全修飾名、複数指定可)",
    )
    p_ingest.add_argument(
        "--entrypoints-file", metavar="FILE",
        dest="entrypoints_file", default=None,
        type=_validate_entrypoints_file,
        help="エントリーポイントクラスを1行1件で記載したファイル (# コメント/空行はスキップ)",
    )
    p_ingest.add_argument(
        "--cg-algorithm", metavar="ALGO",
        choices=["cha", "spark"],
        default="cha",
        help="Soot 呼び出しグラフ生成アルゴリズム (cha: 高速/軽量, spark: 精密/重)。デフォルト: cha",
    )
```

- [ ] **Step 4: 最初のテスト実行 → 成功を確認**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py -v
```

Expected: `1 passed`

- [ ] **Step 5: 残りの CLI テストを追加**

`tests/unit/test_graphrag_cli.py` に追加:

```python
    def test_entrypoint_default_empty(self, parser):
        args = parser.parse_args(["ingest", "--bytecode", "/cp", "--soot-jar", "/j"])
        assert args.entrypoints == []

    def test_entrypoint_rejects_invalid_class_name(self, parser, capsys):
        with pytest.raises(SystemExit):
            parser.parse_args([
                "ingest",
                "--bytecode", "/cp",
                "--soot-jar", "/j",
                "--entrypoint", "not a class",
            ])
        err = capsys.readouterr().err
        assert "不正なクラス名形式" in err

    def test_entrypoint_accepts_inner_class(self, parser):
        args = parser.parse_args([
            "ingest",
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoint", "com.example.Outer$Inner",
        ])
        assert args.entrypoints == ["com.example.Outer$Inner"]

    def test_entrypoints_file_validated_for_existence(self, parser, capsys, tmp_path):
        missing = tmp_path / "nope.txt"
        with pytest.raises(SystemExit):
            parser.parse_args([
                "ingest",
                "--bytecode", "/cp",
                "--soot-jar", "/j",
                "--entrypoints-file", str(missing),
            ])
        err = capsys.readouterr().err
        assert "見つかりません" in err

    def test_entrypoints_file_returns_path_when_exists(self, parser, tmp_path):
        f = tmp_path / "ep.txt"
        f.write_text("com.example.A\n", encoding="utf-8")
        args = parser.parse_args([
            "ingest",
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoints-file", str(f),
        ])
        assert args.entrypoints_file == str(f)


class TestCgAlgorithmOption:
    def test_default_is_cha(self, parser):
        args = parser.parse_args(["ingest", "--bytecode", "/cp", "--soot-jar", "/j"])
        assert args.cg_algorithm == "cha"

    def test_accepts_spark(self, parser):
        args = parser.parse_args([
            "ingest", "--bytecode", "/cp", "--soot-jar", "/j",
            "--cg-algorithm", "spark",
        ])
        assert args.cg_algorithm == "spark"

    def test_rejects_unknown_value(self, parser, capsys):
        with pytest.raises(SystemExit):
            parser.parse_args([
                "ingest", "--bytecode", "/cp", "--soot-jar", "/j",
                "--cg-algorithm", "bogus",
            ])
```

- [ ] **Step 6: CLI テスト再実行 → 全成功を確認**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py -v
```

Expected: `9 passed`

- [ ] **Step 7: `cmd_ingest` に和集合・dedupe・config 渡しを追加**

`graphrag.py` の `cmd_ingest` 関数 (行 47〜) の冒頭 `if not any([...])` チェック直後、`s = get_settings()` の前に追加:

```python
    # --entrypoint と --entrypoints-file を和集合化 (順序保持、dedupe)
    from pipeline.entrypoints_file import load_entrypoints_file

    entrypoints: list[str] = list(args.entrypoints)
    if args.entrypoints_file:
        file_entries = load_entrypoints_file(args.entrypoints_file)
        for cls in file_entries:
            if not _CLASS_NAME_RE.match(cls):
                print(
                    f"エラー: エントリーポイントファイル内の不正なクラス名: {cls!r}",
                    file=sys.stderr,
                )
                sys.exit(1)
        entrypoints.extend(file_entries)

    seen: set[str] = set()
    dedupe_entrypoints: list[str] = []
    for cls in entrypoints:
        if cls not in seen:
            seen.add(cls)
            dedupe_entrypoints.append(cls)
```

次に `config = IngestionConfig(...)` の引数リストを置換:

```python
    config = IngestionConfig(
        java_source_dir=args.java_src,
        ddl_dir=args.ddl_dir,
        document_paths=args.doc_files,
        doc_type=args.doc_type,
        schema_name=args.schema,
        bytecode_classpath=args.bytecode,
        soot_jar_path=args.soot_jar,
        entrypoints=dedupe_entrypoints,
        cg_algorithm=args.cg_algorithm,
    )
```

最後に、`print("取り込みパイプラインを開始します...")` ブロックの直後 (既存の `if args.bytecode:` の後) に追加:

```python
    if dedupe_entrypoints:
        print(f"  エントリーポイント: {len(dedupe_entrypoints)} 件 ({args.cg_algorithm})")
```

- [ ] **Step 8: 和集合化のテストを `test_graphrag_cli.py` に追加**

```python


class TestEntrypointsUnion:
    """CLI → cmd_ingest の和集合・dedupe 動作 (cmd_ingest を直接呼ぶ形で検証)"""

    def test_entrypoints_union_with_file(self, parser, tmp_path, monkeypatch):
        from graphrag import cmd_ingest

        f = tmp_path / "ep.txt"
        f.write_text(
            "com.example.A\n"
            "com.example.B\n"
            "com.example.C\n",
            encoding="utf-8",
        )
        args = parser.parse_args([
            "ingest",
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoint", "com.example.X",
            "--entrypoint", "com.example.B",   # ファイルと重複
            "--entrypoints-file", str(f),
        ])

        captured = {}

        class _FakeIngestionConfig:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        # cmd_ingest の中で import されているシンボルを差し替え
        monkeypatch.setattr(
            "pipeline.ingestion_pipeline.IngestionConfig",
            _FakeIngestionConfig,
        )
        # IngestionPipeline 以降の処理は実行したくないので、早期脱出用の例外で止める
        monkeypatch.setattr(
            "graphrag.Neo4jClient",
            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("stop here")),
            raising=False,
        )

        with pytest.raises(SystemExit):
            cmd_ingest(args)

        assert captured["entrypoints"] == [
            "com.example.X",
            "com.example.B",
            "com.example.A",
            "com.example.C",
        ]
        assert captured["cg_algorithm"] == "cha"

    def test_entrypoints_file_invalid_content_exits_with_error(
        self, parser, tmp_path, capsys
    ):
        from graphrag import cmd_ingest

        f = tmp_path / "ep.txt"
        f.write_text("com.example.A\nnot a class\n", encoding="utf-8")

        args = parser.parse_args([
            "ingest",
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoints-file", str(f),
        ])

        with pytest.raises(SystemExit) as exc:
            cmd_ingest(args)
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "不正なクラス名" in err
```

> 注: `monkeypatch.setattr("graphrag.Neo4jClient", ...)` は `cmd_ingest` 内部での local import を差し替える技。`raising=False` で未定義でもエラーにしない。`cmd_ingest` は早期に `sys.exit` するか例外を握って `sys.exit` するため、どちらでも `SystemExit` で止まることを確認する。

- [ ] **Step 9: 和集合・dedupe テストを実行**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py::TestEntrypointsUnion -v
```

Expected: `2 passed`

- [ ] **Step 10: 全 graphrag CLI テストを実行**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py -v
```

Expected: `11 passed`

- [ ] **Step 11: Commit**

```bash
git add graphrag.py tests/unit/test_graphrag_cli.py
git commit -m "feat(cli): add --entrypoint, --entrypoints-file, --cg-algorithm to ingest"
```

---

## Task 13: README 更新

**Files:**
- Modify: `README.md`

- [ ] **Step 1: §8.1 前提条件テーブルを更新**

`README.md` の既存行:

```
| Java / JDK | 11 以上 | Soot によるバイトコード解析（任意） |
```

を次に置換:

```
| Java / JDK | 21 以上 | Soot によるバイトコード解析（任意） |
| Maven | 3.8 以上 | CallGraphExporter のビルド（Soot使用時のみ） |
```

- [ ] **Step 2: §8.2 インストール手順直後に §8.2.1 を新規追加**

`.env` ファイル作成の説明 (`LLM_API_KEY=sk-...` を含む dotenv ブロック) の後、セキュリティ要件の注釈の後、`---` の直後に新規セクションを挿入:

```markdown
### 8.2.1 CallGraphExporter のビルド (Soot 使用時のみ)

Soot による呼び出しグラフ解析を使用する場合は、`javalib/call-graph-exporter/`
に同梱した Maven プロジェクトからビルドしてください。

```bash
cd javalib/call-graph-exporter
mvn package
# → target/call-graph-exporter.jar が生成されます
```

生成された JAR のパスを、後述の `--soot-jar` オプションに指定します。

---
```

- [ ] **Step 3: §8.4 `--soot-jar` の例を差し替え**

既存の全ての `./soot/CallGraphExporter.jar` への参照を `./javalib/call-graph-exporter/target/call-graph-exporter.jar` に置換 (Edit tool の `replace_all=true` を使用)。

- [ ] **Step 4: §8.4 の例セクションの末尾 (既存の Soot バイトコード解析の例の後) に新例を追加**

```bash
# エントリーポイント指定で高速解析
python graphrag.py ingest \
    --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoint com.example.batch.BatchAMain \
    --entrypoint com.example.api.LoginController

# 大量のエントリーポイントはファイルで指定
python graphrag.py ingest \
    --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoints-file ./entrypoints.txt

# より精密な解析が必要な場合 (SPARK、メモリ消費大)
python graphrag.py ingest \
    --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoint com.example.batch.BatchAMain \
    --cg-algorithm spark
```

- [ ] **Step 5: §8.4 オプションテーブルに新オプションを反映**

既存の「取り込まれるデータ」テーブル行:

```
| `--bytecode` + `--soot-jar` | Soot（任意） | CALLS エッジ |
```

の直後に追加 (行追加のみ、既存行は維持):

```
| `--entrypoint` / `--entrypoints-file` | Soot の起点指定（高速化） | CALLS エッジ |
| `--cg-algorithm {cha,spark}` | Soot アルゴリズム選択 | CALLS エッジ |
```

- [ ] **Step 6: §8.4.1 大規模リポジトリセクションに「エントリーポイント指定」サブセクションを追加**

既存の §8.4.1 セクション末尾 (バッチ JAR 例のコードブロックの後) に追加:

```markdown

**Soot のエントリーポイント指定 (高速化):**

大規模プロジェクトでは、バッチや API コントローラのクラスを `--entrypoint`
で明示することで解析時間を大幅に短縮できます。エントリーポイントを指定しない
場合、Soot は classpath 上の全クラスを起点として扱うため非常に遅くなります。

```bash
# エントリーポイントファイルの例
cat > entrypoints.txt <<'EOF'
com.example.batch.BatchAMain
com.example.batch.BatchBMain
com.example.api.LoginController
com.example.api.UserController
EOF

python graphrag.py ingest --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoints-file ./entrypoints.txt
```

**エントリーポイント選択規則:**
- 指定クラスに `public static void main(String[])` があればそれを起点とします (バッチ向け)
- 無ければクラス内の全 `public` メソッドを起点とします (API コントローラ向け)
- バッチと API コントローラが混在していても、クラスを指定するだけで自動判別されます
- 見つからないクラスは警告ログを出してスキップされます

**SPARK モードの注意:**

`--cg-algorithm spark` は points-to 解析ベースでより精密な結果が得られますが、
メモリ消費が大きくなります。大規模プロジェクトでは JVM のヒープサイズを
`JAVA_TOOL_OPTIONS="-Xmx8g"` 等で増やしてから実行してください。
```

- [ ] **Step 7: §8.8 テストの実行セクションに Java テストの手順を追記**

既存の `pytest tests/ -v` ブロックと「235 件のユニットテスト...」の説明の後に追加:

```markdown

**Java 側テスト (Soot 使用時):**

```bash
cd javalib/call-graph-exporter
mvn test
```
```

- [ ] **Step 8: README が正しく表示できるか目視確認 (任意)**

Run (任意):
```bash
cat README.md | head -100
```

または `less README.md` などで全体の文脈を確認。

- [ ] **Step 9: Commit**

```bash
git add README.md
git commit -m "docs: document soot entrypoints, cg-algorithm, and Java build steps"
```

---

## Task 14: 最終回帰確認と全体コミット完了検証

**Files:** (変更なし、検証のみ)

- [ ] **Step 1: Python 全テスト実行 (回帰)**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v
```

Expected: 既存 235 件 + 新規テスト (entrypoints_file 10、soot_analyzer 6、ingestion_pipeline 4、graphrag_cli 11 = 31 件) = 合計 266 件、全て成功

- [ ] **Step 2: Java 全テスト実行**

Run:
```bash
cd javalib/call-graph-exporter && mvn test
```

Expected: 全 Java テスト (ArgParser 9 + CallGraphJsonWriter 5 + EntryPointResolver 8 + SootRunnerSmoke 3 = 25 件、フィクスチャ数により増減) が全パス

- [ ] **Step 3: fat JAR を再ビルドして動作確認**

Run:
```bash
cd javalib/call-graph-exporter && mvn clean package
```

Expected: `target/call-graph-exporter.jar` が生成される。

- [ ] **Step 4: Python → Java エンドツーエンド smoke**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 -c "
from analyzers.soot_analyzer import SootAnalyzer
a = SootAnalyzer(soot_jar_path='javalib/call-graph-exporter/target/call-graph-exporter.jar')
r = a.analyze(
    classpath='javalib/call-graph-exporter/target/test-classes',
    entrypoints=['fixtures.FixtureCallsHelper'],
    cg_algorithm='cha',
)
assert r.error is None, f'error: {r.error}'
assert len(r.edges) > 0, 'no edges'
print(f'OK: {len(r.edges)} edges')
"
```

Expected: `OK: N edges` (N≥1)

- [ ] **Step 5: CLI ヘルプ表示を確認**

Run:
```bash
PYTHONPATH=. .venv/bin/python3 graphrag.py ingest --help
```

Expected: `--entrypoint`, `--entrypoints-file`, `--cg-algorithm` が help に表示されている

- [ ] **Step 6: 未コミット変更が無いことを確認**

Run:
```bash
git status
```

Expected: `nothing to commit, working tree clean`

- [ ] **Step 7: 本プランで追加したコミットの一覧を確認**

Run:
```bash
git log --oneline main..HEAD 2>/dev/null || git log --oneline -20
```

Expected: このプランの各 Task のコミットが連続している

---

## 補足: Soot 4.6.0 互換性対応 (Task 7 で問題が発生した場合のみ)

Java 21 bytecode に対して Soot 4.6.0 が警告/エラーを出す場合、以下のいずれかを試す:

1. **pom.xml の `maven.compiler.release` を 17 に下げる** (成果物の JAR 実行時 JDK は 21 のまま、ソース/ターゲットのみ 17)
2. **Soot を snapshot にアップグレード** — `pom.xml` に `oss.sonatype.org` リポジトリを追加し、より新しい Soot バージョンを指定
3. **`Options.v().set_ignore_resolution_errors(true)`** を `SootRunner` に追加して未対応 bytecode を無視

これらは必要になった時点で対応し、恒久措置は別タスク化する。プラン本体の一部として先行実装しない。

---

## 自己レビューメモ (設計書 §1〜§9 の完備性)

- ✅ §1 (ゴール・成功条件): Task 8, 10, 11, 12, 14 で実装・検証
- ✅ §2 (アーキテクチャ): Task 2-12 でコンポーネント単位に分解
- ✅ §3 (CLI 仕様): Task 12 (argparse, バリデータ, 和集合, dedupe)
- ✅ §4 (Python 実装): Task 9-12
- ✅ §5 (Java 実装): Task 1-7
- ✅ §6 (テスト戦略): 各 Task が TDD、Task 14 で統合
- ✅ §7 (README 更新): Task 13
- ✅ §8 (リスク): 補足セクションで Soot 互換性対応を明示
- ✅ §9 (実装順序): Task 番号がほぼ §9 の順序に一致
