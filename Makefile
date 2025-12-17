.PHONY: install install-dev test test-core test-localdb test-mcp lint format build clean ci

# Installation
install:
	pip install -e .

install-dev:
	pip install -e ".[dev,mcp]"

# Testing
test:
	pytest tests/ -v --cov=whoop_sync --cov-report=term-missing

test-core:
	pytest tests/test_core/ -v

test-localdb:
	pytest tests/test_localdb/ -v

test-mcp:
	pytest tests/test_mcp/ -v

# Code Quality
lint:
	ruff check src/ tests/
	mypy src/

format:
	ruff check --fix src/ tests/
	ruff format src/ tests/

# Build
build:
	python -m build

# Clean
clean:
	rm -rf build/
	rm -rf dist/
	rm -rf *.egg-info/
	rm -rf src/*.egg-info/
	rm -rf .pytest_cache/
	rm -rf .mypy_cache/
	rm -rf .ruff_cache/
	rm -rf .coverage
	rm -rf htmlcov/
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true

# CI Pipeline
ci: lint test
