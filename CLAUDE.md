# Development Environment

## Python Virtual Environment

This project uses a Python virtual environment located at `.venv/`.
**All Python commands must be run using the venv interpreter.**

### Setup

```bash
python3 -m venv .venv
.venv/bin/pip install --upgrade pip setuptools wheel
.venv/bin/pip install neo4j pydantic pydantic-settings openai langchain \
    "tree-sitter>=0.21" tree-sitter-java sqlglot fastapi uvicorn httpx \
    pytest pytest-asyncio
```

### Running tests

```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v
```

### Running a script

```bash
PYTHONPATH=. .venv/bin/python3 <script.py>
```

> Do NOT use the system `python3` or `pip3` directly — the required packages
> (tree-sitter, tree-sitter-java, etc.) are installed only inside `.venv/`.
