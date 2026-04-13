# Soot エントリーポイント指定機能 設計書

- **ID**: 2026-04-13-soot-entrypoints
- **作成日**: 2026-04-13
- **ステータス**: Draft (ユーザーレビュー待ち)

---

## 1. ゴールと成功条件

### 目的
Soot の呼び出しグラフ生成は、デフォルトでは classpath 上の全クラスをエントリーポイント候補にするため大規模プロジェクトで非常に遅い。ユーザーがエンドポイントクラスを指定できるようにして**解析を数十倍高速化**する。あわせて呼び出しグラフ生成アルゴリズム (CHA / SPARK) を選択可能にする。

### スコープ
1. Python CLI (`graphrag.py ingest`) に `--entrypoint` (繰り返し可) / `--entrypoints-file` / `--cg-algorithm` を追加
2. `IngestionConfig` / `IngestionPipeline` / `SootAnalyzer` にエントリーポイントとアルゴリズム選択を引き回す
3. Java 側 `javalib/call-graph-exporter/` に `CallGraphExporter` (Maven プロジェクト、Java 21、Soot 4.6.0) を新規実装
4. README の該当セクション (前提条件の JDK 要件、インストール、データ取り込みの例、大規模リポジトリの例) を更新
5. Python/Java 両側の単体テスト追加

### スコープ外
- Soot 以外のバイトコード解析エンジン追加
- `--entrypoint` のメソッドシグネチャ指定 (`com.example.A#method(String)` 形式)
- SPARK の詳細チューニングパラメータ (`on-fly-cg` 等) の CLI 公開
- 呼び出しグラフ JSON スキーマ変更 (既存の `{"caller","callee"}` を維持)

### 成功条件
1. `graphrag.py ingest --bytecode ... --soot-jar ... --entrypoint com.example.BatchAMain` が正常動作し、`BatchAMain` から到達可能なメソッドのみから `CALLS` エッジが生成される
2. `--entrypoint` も `--entrypoints-file` も指定しない場合、警告を出しつつ従来通り動作する (後方互換)
3. `--cg-algorithm cha` (デフォルト) / `--cg-algorithm spark` の双方で動作する
4. 既存の 235 件のユニットテストが全てパスする
5. 新規テスト (Python/Java) が全てパスする
6. `javalib/call-graph-exporter/` で `mvn package` すると `target/call-graph-exporter.jar` (fat JAR) が生成できる

---

## 2. アーキテクチャとコンポーネント

### 全体図

```
┌─ Python side (既存 + 拡張) ─────────────────────────────────┐
│                                                              │
│  graphrag.py                                                 │
│    └─ cmd_ingest                                             │
│         • --entrypoint (repeated)            [NEW]           │
│         • --entrypoints-file PATH            [NEW]           │
│         • --cg-algorithm {cha,spark}         [NEW]           │
│                                                              │
│  pipeline/ingestion_pipeline.py                              │
│    └─ IngestionConfig                                        │
│         • entrypoints: list[str]             [NEW]           │
│         • cg_algorithm: str = "cha"          [NEW]           │
│    └─ IngestionPipeline                                      │
│         • Step 4 で SootAnalyzer に設定を渡す                 │
│         • 未指定時の警告ログ                                  │
│                                                              │
│  analyzers/soot_analyzer.py                                  │
│    └─ SootAnalyzer.analyze(                                  │
│         classpath,                                           │
│         entrypoints: list[str] | None = None,   [NEW]        │
│         cg_algorithm: str = "cha",              [NEW]        │
│         output_file=None                                     │
│       )                                                      │
│                                                              │
│  pipeline/entrypoints_file.py                [NEW]           │
│    └─ load_entrypoints_file(path) -> list[str]               │
│                                                              │
└──────────────────────────────────────────────────────────────┘
                         │
                         │ subprocess:
                         │   java -jar call-graph-exporter.jar \
                         │     -classpath <cp> -output <out> \
                         │     -cg-algorithm <cha|spark> \
                         │     -entrypoint A -entrypoint B ...
                         ▼
┌─ Java side (新規) ──────────────────────────────────────────┐
│                                                              │
│  javalib/call-graph-exporter/                                │
│    pom.xml   (Maven, Java 21, Soot 4.6.0, Shade plugin)      │
│    src/main/java/io/github/sumikof/graphrag/soot/            │
│      CallGraphExporter.java   main、エラーハンドリング       │
│      ArgParser.java           CLI パース                      │
│      EntryPointResolver.java  クラス名 → SootMethod          │
│      SootRunner.java          Soot 実行、CallGraph 変換      │
│      CallGraphJsonWriter.java JSON 書き出し (依存ゼロ)       │
│    src/test/java/io/github/sumikof/graphrag/soot/            │
│      ArgParserTest.java                                      │
│      EntryPointResolverTest.java                             │
│      CallGraphJsonWriterTest.java                            │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```

### 設計上の原則

1. **単一責務を小さく分ける** — `ArgParser` / `EntryPointResolver` / `SootRunner` / `CallGraphJsonWriter` の 4 クラスに分割。それぞれ単体テスト可能
2. **依存ライブラリを増やさない** — JSON は手書き。Java 側の追加依存は Soot と JUnit のみ
3. **警告とエラーの区別** — クラスが 1 つ見つからない程度は WARN で続行。致命的な場合のみ non-zero exit
4. **既存形式を維持** — Python 側の `parse_call_graph` は一切変更しない。Java 側の出力形式 `[{"caller","callee"}, ...]` を守る

### 影響を受けるファイル

| ファイル | 種別 | 変更概要 |
|---|---|---|
| `graphrag.py` | 修正 | `--entrypoint` / `--entrypoints-file` / `--cg-algorithm` を ingest に追加 |
| `pipeline/ingestion_pipeline.py` | 修正 | `IngestionConfig.entrypoints`, `cg_algorithm`、警告ログ |
| `pipeline/entrypoints_file.py` | 新規 | ファイル読み込みユーティリティ |
| `analyzers/soot_analyzer.py` | 修正 | `analyze(entrypoints=..., cg_algorithm=...)` シグネチャ拡張 |
| `tests/unit/test_soot_analyzer.py` | 修正 | エントリーポイント・アルゴリズム引数のテスト追加 |
| `tests/unit/test_entrypoints_file.py` | 新規 | ファイル読み込みのテスト |
| `tests/unit/test_ingestion_pipeline.py` | 修正/新規 | 警告・引き回しのテスト |
| `tests/unit/test_graphrag_cli.py` | 新規 | CLI argparse のテスト |
| `javalib/call-graph-exporter/pom.xml` | 修正 | JUnit 依存追加 (作成済み) |
| `javalib/call-graph-exporter/src/main/java/.../*.java` | 新規 | 5 クラス |
| `javalib/call-graph-exporter/src/test/java/.../*.java` | 新規 | 3 テストクラス |
| `javalib/call-graph-exporter/src/test/resources/` | 新規 | テストフィクスチャ |
| `README.md` | 修正 | JDK 要件、ビルド手順、新 CLI オプション |
| `.gitignore` | 修正 (任意) | `javalib/*/target/` 追加 |

---

## 3. CLI インターフェース

### 新規オプション

| オプション | 型 | デフォルト | 説明 |
|---|---|---|---|
| `--entrypoint` | str (繰り返し) | `[]` | エントリーポイントクラスの完全修飾名。複数回指定可能 |
| `--entrypoints-file` | PATH | `None` | クラス名を 1 行 1 クラスで並べたファイル |
| `--cg-algorithm` | `{cha,spark}` | `cha` | Soot 呼び出しグラフ生成アルゴリズム |

### セマンティクス

1. **`--entrypoint` と `--entrypoints-file` の和集合** — 両方指定可能。重複はクラス名文字列で dedupe (順序保存)
2. **`--bytecode` 未指定時は無視** — エントリーポイントもアルゴリズムも黙って無視 (警告なし、エラーなし)
3. **`--bytecode` 指定かつエントリーポイント未指定** — 以下の警告を stderr に出力しつつ従来通り解析:
   ```
   WARNING: --bytecode が指定されましたがエントリーポイントが未指定です。
            全クラスをエントリーポイントとして扱うため解析に時間がかかる可能性があります。
            高速化のため --entrypoint または --entrypoints-file の利用を検討してください。
   ```
4. **クラス名バリデーション** — 正規表現 `^[A-Za-z_$][A-Za-z0-9_$]*(\.[A-Za-z_$][A-Za-z0-9_$]*)*$`。合わない文字列は `argparse.ArgumentTypeError` で拒否 (CLI 入力ミスの早期発見)
5. **アルゴリズム特性**:
   - `cha` (Class Hierarchy Analysis): 軽量・高速、やや保守的
   - `spark` (Points-to Analysis): 精密、メモリ消費大。大規模プロジェクトでは `-Xmx` 増量が必要

### `--entrypoints-file` のファイル形式

```txt
# エントリーポイントクラスリスト
# コメント行 (# で始まる) は無視
# 空行も無視

com.example.batch.BatchAMain
com.example.batch.BatchBMain

# API コントローラ
com.example.api.LoginController
com.example.api.UserController
```

- 各行を `strip()` → 空行スキップ → `#` で始まる行はコメントとしてスキップ
- 行内コメント (`com.example.A # comment`) は**サポートしない**
- 文字コードは UTF-8 固定
- ファイル不在時は `argparse.ArgumentTypeError` で即失敗

### 使用例

```bash
# 単一エントリーポイント
python graphrag.py ingest --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoint com.example.batch.BatchAMain

# 複数 + ファイル併用 (和集合)
python graphrag.py ingest --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoints-file ./entrypoints.txt \
    --entrypoint com.example.batch.HotFixBatch

# SPARK モード
python graphrag.py ingest --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoint com.example.batch.BatchAMain \
    --cg-algorithm spark
```

---

## 4. Python 側の実装詳細

### 4.1 `analyzers/soot_analyzer.py`

```python
def analyze(
    self,
    classpath: str,
    entrypoints: list[str] | None = None,
    cg_algorithm: str = "cha",
    output_file: str | None = None,
) -> SootAnalysisResult:
    ...
    cmd = [
        self._java,
        "-jar", self._soot_jar,
        "-classpath", classpath,
        "-output", output_file,
        "-cg-algorithm", cg_algorithm,   # 常に明示的に渡す
    ]
    for ep in (entrypoints or []):
        cmd.extend(["-entrypoint", ep])
    ...
```

- `entrypoints=None` と `entrypoints=[]` は同じ意味
- 既存の呼び出しは後方互換で変更不要

### 4.2 `pipeline/entrypoints_file.py` (新規)

```python
"""Utility to load entrypoint class names from a text file."""
from pathlib import Path

def load_entrypoints_file(path: str | Path) -> list[str]:
    """Read an entrypoints file (1 class per line, '#' comments, blank lines skipped).

    Returns list of class names in file order. Raises FileNotFoundError
    if the file does not exist.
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

### 4.3 `pipeline/ingestion_pipeline.py`

**`IngestionConfig`:**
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

**Step 4 (Soot 解析):**
```python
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
    ...
```

### 4.4 `graphrag.py`

**argparse 定義:**
```python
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
    help="エントリーポイントクラスを1行1件で記載したファイル",
)
p_ingest.add_argument(
    "--cg-algorithm", metavar="ALGO",
    choices=["cha", "spark"],
    default="cha",
    help="Soot 呼び出しグラフ生成アルゴリズム "
         "(cha: 高速/軽量, spark: 精密/重)。デフォルト: cha",
)
```

**`cmd_ingest` 内で和集合化:**
```python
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

# 順序を保った dedupe
seen: set[str] = set()
dedupe_entrypoints: list[str] = []
for cls in entrypoints:
    if cls not in seen:
        seen.add(cls)
        dedupe_entrypoints.append(cls)

config = IngestionConfig(
    ...
    entrypoints=dedupe_entrypoints,
    cg_algorithm=args.cg_algorithm,
)
```

---

## 5. Java 側の実装詳細

### 5.1 プロジェクト構造

```
javalib/call-graph-exporter/
├── pom.xml                                 (既に作成済み、Java 21、Soot 4.6.0)
├── .gitignore
└── src/
    ├── main/java/io/github/sumikof/graphrag/soot/
    │   ├── CallGraphExporter.java
    │   ├── ArgParser.java
    │   ├── EntryPointResolver.java
    │   ├── SootRunner.java
    │   └── CallGraphJsonWriter.java
    └── test/
        ├── java/io/github/sumikof/graphrag/soot/
        │   ├── ArgParserTest.java
        │   ├── EntryPointResolverTest.java
        │   └── CallGraphJsonWriterTest.java
        └── resources/fixtures/               (テスト用プリコンパイル済み .class)
```

### 5.2 `ArgParser`

```java
public final class ArgParser {
    public record ParsedArgs(
        String classpath,
        String outputFile,
        List<String> entrypoints,
        String cgAlgorithm
    ) {}

    public static ParsedArgs parse(String[] args) {
        String classpath = null, output = null, cgAlgorithm = "cha";
        List<String> entrypoints = new ArrayList<>();

        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "-classpath"    -> classpath = requireNext(args, ++i, "-classpath");
                case "-output"       -> output    = requireNext(args, ++i, "-output");
                case "-entrypoint"   -> entrypoints.add(requireNext(args, ++i, "-entrypoint"));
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
        if (idx >= args.length) throw new IllegalArgumentException("Missing value for " + flag);
        return args[idx];
    }
}
```

### 5.3 `EntryPointResolver`

クラス名リスト → `List<SootMethod>` 変換。

- **main 優先** — `public static void main(String[])` があればそれ
- **フォールバック** — 無ければクラス内の全 `public` メソッド (ただし `<init>` / `<clinit>` は除外)
- **見つからないクラス** — WARN ログで skip
- **全解決不能** — 空でない入力から 0 件しか解決できなければ `IllegalStateException`

```java
public final class EntryPointResolver {
    private static final Logger LOG = ...;

    public List<SootMethod> resolve(List<String> classNames) {
        List<SootMethod> result = new ArrayList<>();
        for (String name : classNames) {
            SootClass klass;
            try {
                klass = Scene.v().loadClassAndSupport(name);
                klass.setApplicationClass();
            } catch (Exception e) {
                LOG.warn("Class not found, skipping: {}", name);
                continue;
            }

            Optional<SootMethod> main = klass.getMethods().stream()
                .filter(m -> m.isPublic() && m.isStatic()
                    && "main".equals(m.getName())
                    && m.getParameterCount() == 1
                    && "java.lang.String[]".equals(m.getParameterType(0).toString())
                    && "void".equals(m.getReturnType().toString()))
                .findFirst();

            if (main.isPresent()) {
                result.add(main.get());
                LOG.info("Entry point (main): {}", main.get().getSignature());
            } else {
                List<SootMethod> publics = klass.getMethods().stream()
                    .filter(SootMethod::isPublic)
                    .filter(m -> !m.getName().equals("<init>") && !m.getName().equals("<clinit>"))
                    .toList();
                if (publics.isEmpty()) {
                    LOG.warn("No public methods found on {}", name);
                } else {
                    result.addAll(publics);
                    LOG.info("Entry points (public x{}): {}", publics.size(), name);
                }
            }
        }
        if (!classNames.isEmpty() && result.isEmpty()) {
            throw new IllegalStateException(
                "No entry points could be resolved from the specified classes");
        }
        return result;
    }
}
```

### 5.4 `SootRunner`

```java
public final class SootRunner {
    public record Edge(String caller, String callee) {}

    public List<Edge> run(
        String classpath,
        List<String> entrypointClasses,
        String cgAlgorithm
    ) {
        Options.v().set_soot_classpath(classpath);
        Options.v().set_whole_program(true);
        Options.v().set_allow_phantom_refs(true);
        Options.v().set_prepend_classpath(true);
        Options.v().setPhaseOption("cg", "enabled:true");
        Options.v().set_no_bodies_for_excluded(true);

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

        for (String cls : entrypointClasses) {
            Scene.v().addBasicClass(cls, SootClass.BODIES);
        }
        Scene.v().loadNecessaryClasses();

        List<SootMethod> eps = new EntryPointResolver().resolve(entrypointClasses);
        if (!eps.isEmpty()) {
            Scene.v().setEntryPoints(eps);
        }

        PackManager.v().runPacks();
        CallGraph cg = Scene.v().getCallGraph();

        List<Edge> edges = new ArrayList<>();
        for (soot.jimple.toolkits.callgraph.Edge e : cg) {
            SootMethod src = e.src();
            SootMethod tgt = e.tgt();
            if (src == null || tgt == null) continue;
            edges.add(new Edge(src.getSignature(), tgt.getSignature()));
        }
        return edges;
    }
}
```

**注記:**
- `entrypointClasses` が空の場合は `setEntryPoints` を呼ばず Soot デフォルト挙動に委ねる (後方互換)
- Soot のメソッドシグネチャは `<com.example.A: void foo()>` 形式で返るため、Python 側 `_make_method_id` はそのまま機能する
- SPARK はメモリ消費が大きい。大規模プロジェクトではユーザーが `JAVA_OPTS="-Xmx8g"` 等を設定する必要がある (Python 側では自動付与しない)

### 5.5 `CallGraphJsonWriter`

依存ゼロで手書き JSON を書き出す。制御文字エスケープ対応。

```java
public final class CallGraphJsonWriter {
    public static void write(Path output, List<SootRunner.Edge> edges) throws IOException {
        StringBuilder sb = new StringBuilder();
        sb.append("[\n");
        for (int i = 0; i < edges.size(); i++) {
            SootRunner.Edge e = edges.get(i);
            sb.append("  {\"caller\": ")
              .append(escape(e.caller()))
              .append(", \"callee\": ")
              .append(escape(e.callee()))
              .append("}");
            if (i < edges.size() - 1) sb.append(",");
            sb.append("\n");
        }
        sb.append("]\n");
        Files.writeString(output, sb.toString(), StandardCharsets.UTF_8);
    }

    private static String escape(String s) {
        StringBuilder out = new StringBuilder("\"");
        for (char c : s.toCharArray()) {
            switch (c) {
                case '"'  -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                default   -> {
                    if (c < 0x20) out.append(String.format("\\u%04x", (int) c));
                    else out.append(c);
                }
            }
        }
        out.append('"');
        return out.toString();
    }
}
```

### 5.6 `CallGraphExporter` (main)

```java
public final class CallGraphExporter {
    private static final Logger LOG = ...;

    public static void main(String[] args) {
        try {
            ArgParser.ParsedArgs parsed = ArgParser.parse(args);
            LOG.info("classpath={}, output={}, cg={}, entrypoints={}",
                parsed.classpath(), parsed.outputFile(),
                parsed.cgAlgorithm(), parsed.entrypoints().size());

            List<SootRunner.Edge> edges = new SootRunner()
                .run(parsed.classpath(), parsed.entrypoints(), parsed.cgAlgorithm());
            CallGraphJsonWriter.write(Path.of(parsed.outputFile()), edges);

            LOG.info("Wrote {} edges to {}", edges.size(), parsed.outputFile());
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

---

## 6. テスト戦略

### 6.1 Python 側 (pytest)

**既存 235 件は全てパス維持** (`entrypoints` / `cg_algorithm` はデフォルト引数で後方互換)。

**新規テスト:**

| ファイル | 対象 | テスト項目 |
|---|---|---|
| `test_soot_analyzer.py` | `SootAnalyzer.analyze` | `-entrypoint` 複数件が cmd に入る |
| 〃 | 〃 | `entrypoints=[]` / `None` で `-entrypoint` が出ない |
| 〃 | 〃 | `-cg-algorithm cha` (デフォルト) / `spark` が cmd に入る |
| `test_entrypoints_file.py` (新規) | `load_entrypoints_file` | 正常 / コメント / 空行 / ファイル不在 / 全コメント / UTF-8 |
| `test_ingestion_pipeline.py` | `IngestionPipeline` | エントリーポイント未指定時の warning (caplog) |
| 〃 | 〃 | 指定時に warning が出ない |
| 〃 | 〃 | `entrypoints` / `cg_algorithm` が `SootAnalyzer.analyze` に渡る (mock) |
| `test_graphrag_cli.py` (新規) | argparse | `--entrypoint` 繰り返し append |
| 〃 | 〃 | `--entrypoints-file` 存在チェック |
| 〃 | 〃 | `--cg-algorithm` choices 検証 |
| 〃 | 〃 | 不正クラス名で `ArgumentTypeError` |
| 〃 | 〃 | `--entrypoint` と `--entrypoints-file` の和集合・dedupe |

**実行:**
```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v
```

### 6.2 Java 側 (JUnit 5)

**`pom.xml` に JUnit 5 依存追加 (scope: test)。**

| テストクラス | テスト項目 |
|---|---|
| `ArgParserTest` | `-classpath` / `-output` 必須 |
| 〃 | `-entrypoint` 0 / 1 / 複数件 |
| 〃 | `-cg-algorithm cha` / `spark` / デフォルト / 不正値 |
| 〃 | 未知引数 / 値欠落で `IllegalArgumentException` |
| `CallGraphJsonWriterTest` | 空 / 1 件 / 複数件の整形 |
| 〃 | 特殊文字エスケープ |
| 〃 | Python 側 `parse_call_graph` 互換 (同一形式) |
| `EntryPointResolverTest` | `main` のみ検出 |
| 〃 | `public` メソッド fallback |
| 〃 | 存在しないクラス skip + WARN |
| 〃 | 全解決不能で `IllegalStateException` |
| 〃 | `<init>` / `<clinit>` を除外 |

**SootRunner の統合テスト:**
最小構成のテスト用 Java プログラムを `src/test/resources/` に事前コンパイルして配置。`cha` / `spark` 両方で smoke test 1 件ずつ実行し、CallGraph エッジが取得できることを確認。

**実行:**
```bash
cd javalib/call-graph-exporter
mvn test
mvn package   # target/call-graph-exporter.jar 生成
```

---

## 7. README 更新計画

### 7.1 前提条件 (8.1)

| 変更 | 内容 |
|---|---|
| Java / JDK | `11 以上` → `21 以上` |
| Maven | 新規行: `最新版 / Soot CallGraph Exporter のビルド` |

### 7.2 インストール (8.2)

新セクション **8.2.1 CallGraphExporter のビルド (Soot 使用時のみ)** を追加:

```markdown
### 8.2.1 CallGraphExporter のビルド (Soot 使用時のみ)

Soot による呼び出しグラフ解析を使用する場合は、`javalib/call-graph-exporter/`
に同梱した Maven プロジェクトからビルドしてください。

    cd javalib/call-graph-exporter
    mvn package
    # → target/call-graph-exporter.jar が生成されます

生成された JAR のパスを `--soot-jar` に指定します。
```

### 7.3 データの取り込み (8.4)

- `--soot-jar` の例を `./javalib/call-graph-exporter/target/call-graph-exporter.jar` に差し替え
- 新オプション `--entrypoint` / `--entrypoints-file` / `--cg-algorithm` を例とテーブルに追加
- SPARK のメモリ消費に関する注意書き追加

### 7.4 大規模リポジトリ・複数エントリーポイント (8.4.1)

既存セクションに「Soot のエントリーポイント指定」サブセクションを追加。エントリーポイントファイルの例とメソッド選択規則 (main 優先、public フォールバック) を説明。

### 7.5 テストの実行 (8.8)

Java のテスト実行方法を追記:
```bash
cd javalib/call-graph-exporter
mvn test
```

---

## 8. リスクと考慮事項

1. **Soot 4.6.0 の Java 21 互換性** — Soot の最新安定版は Java 21 bytecode の完全サポートがないケースがある。ビルド時と smoke test 時に実機で検証が必要。問題が出た場合は Soot のバージョンアップ (snapshot 含む) または Java バージョンの見直しを検討
2. **SPARK のメモリ消費** — 大規模プロジェクトで SPARK を使うと OOM の可能性。README で `JAVA_OPTS="-Xmx8g"` を推奨
3. **コマンドライン長制限** — Linux は ~128KB、Windows は ~32KB。数千件のエントリーポイントを `--entrypoint` で渡すとオーバーする恐れ。このケースは `--entrypoints-file` で回避可能
4. **テストフィクスチャのビルド** — Java テスト用の `.class` ファイルは Maven ビルドで自動生成される想定。CI でも同じ手順で動くこと
5. **Maven 未インストール環境** — 既存ユーザーは `mvn` が未インストールの可能性。README の前提条件で明示する
6. **後方互換** — 既存の `--bytecode` + `--soot-jar` 呼び出しは警告を出すが動作は継続。スクリプトは壊れない

---

## 9. 実装順序の概観 (詳細は実装計画に委譲)

1. Java 側: `ArgParser` + `CallGraphJsonWriter` (外部依存不要、テスト可能)
2. Java 側: `EntryPointResolver` (Soot 依存、フィクスチャでテスト)
3. Java 側: `SootRunner` + `CallGraphExporter` (統合、smoke test)
4. Java 側: `mvn package` で JAR 生成確認
5. Python 側: `pipeline/entrypoints_file.py` + テスト
6. Python 側: `SootAnalyzer.analyze` 拡張 + テスト
7. Python 側: `IngestionConfig` / `IngestionPipeline` 拡張 + テスト
8. Python 側: `graphrag.py` CLI 拡張 + テスト
9. ドキュメント: README 更新
10. 手動検証: 実プロジェクトで smoke テスト (`cha` / `spark` 両方)
