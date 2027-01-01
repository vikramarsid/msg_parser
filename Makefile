.PHONY: clean clean-test clean-pyc clean-build sync lint format typecheck test test-all coverage examples docs dist build install uninstall release help
.DEFAULT_GOAL := help

UV ?= uv

help: ## show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "%-20s %s\n", $$1, $$2}'

sync: ## install package and dev dependencies with uv
	$(UV) sync --group dev

clean: clean-build clean-pyc clean-test ## remove all build, test, coverage and Python artifacts

clean-build: ## remove build artifacts
	@rm -fr build/ dist/ .eggs/
	@find . -name '*.egg-info' -exec rm -fr {} +
	@find . -name '*.egg' -exec rm -f {} +

clean-pyc: ## remove Python file artifacts
	@find . -name '*.pyc' -exec rm -f {} +
	@find . -name '*.pyo' -exec rm -f {} +
	@find . -name '*~' -exec rm -f {} +
	@find . -name '__pycache__' -exec rm -fr {} +

clean-test: ## remove test and coverage artifacts
	@rm -fr .tox/ .coverage .coverage.* htmlcov/ .pytest_cache .ruff_cache .mypy_cache
	@rm -fr tests/files/*.eml

lint: ## check style and security rules with ruff
	$(UV) run ruff check msg_parser tests examples

format: ## format code with ruff
	$(UV) run ruff check --fix msg_parser tests examples
	$(UV) run ruff format msg_parser tests examples

typecheck: ## run static type checking with mypy
	$(UV) run mypy msg_parser

test: ## run tests with pytest
	$(UV) run pytest

test-all: ## run tests across Python versions with tox
	$(UV) run tox

coverage: ## run tests with coverage report
	$(UV) run pytest --cov=msg_parser --cov-report=term-missing --cov-report=html

examples: ## run runnable example scripts
	$(UV) run python examples/01_basic_parsing.py
	$(UV) run python examples/04_export_json.py
	$(UV) run python examples/05_nested_messages.py

docs: ## generate Sphinx HTML documentation
	$(UV) run sphinx-build -b html docs docs/_build/html

dist: build ## alias for build

build: clean ## build source and wheel distributions with uv
	$(UV) build
	ls -l dist

release: build ## upload built distributions to PyPI
	$(UV) run twine upload dist/*

install: ## install package in editable mode with pip
	pip install -e ".[dev]"

uninstall: ## uninstall msg_parser
	pip uninstall msg_parser -y
