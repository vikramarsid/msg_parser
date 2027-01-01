# Contributing

Contributions are welcome and greatly appreciated!

## Ways to Contribute

- **Report bugs** at <https://github.com/vikramarsid/msg_parser/issues> with your OS, Python version, `msg_parser` version, and reproduction steps.
- **Fix bugs or implement features** — look for open issues labeled `bug`, `enhancement`, or `help wanted`.
- **Improve docs and examples** — docstrings, guides, and scripts under `examples/`.

## Local Development Setup

### Using `uv` (recommended)

```bash
git clone https://github.com/your-username/msg_parser.git
cd msg_parser
uv sync --group dev
```

### Using `pip`

```bash
git clone https://github.com/your-username/msg_parser.git
cd msg_parser
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Quality Checks

Before opening a pull request, make sure all checks pass:

```bash
uv run ruff check msg_parser tests examples
uv run ruff format --check msg_parser tests examples
uv run mypy msg_parser
uv run pytest --cov=msg_parser --cov-report=term-missing
uv build
```

(Without `uv`, omit the `uv run` prefix inside an activated virtual environment.)

## Pull Request Guidelines

1. Include unit tests covering new behavior or bug fixes.
2. Add or update docstrings and Markdown docs (`README.md`, `CHANGELOG.md`, `docs/`) when changing public behavior.
3. Ensure compatibility with Python 3.10–3.14.
4. Keep changes focused and free of unrelated edits.

## Releasing (Maintainers)

1. Bump `__version__` in `msg_parser/__version__.py` and update `CHANGELOG.md`.
2. Configure PyPI Trusted Publishing for `vikramarsid/msg_parser`, workflow `.github/workflows/publish.yml`, and GitHub environment `pypi`. Configure required reviewers on that environment.
3. Create and push a version tag, then publish a GitHub Release for that tag.
4. The release workflow builds and validates distributions, then publishes them to PyPI using short-lived OIDC credentials.
