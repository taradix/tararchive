VENV := .venv

RUN := uv run
PYTHON := $(RUN) python
TOUCH := $(PYTHON) -c 'import sys; from pathlib import Path; Path(sys.argv[1]).touch()'

uv.lock: pyproject.toml
	uv lock

# Build .venv with deps.
$(VENV): uv.lock
	@echo "==> Installing environment..."
	@uv sync --frozen --all-extras
	@$(TOUCH) $@

# Convenience target to build venv
.PHONY: setup
setup: $(VENV)

.PHONY: check
check: $(VENV)
	@echo "==> Checking uv lock..."
	@uv lock --check
	@echo "==> Linting Python code..."
	@$(RUN) ruff check .
	@echo "==> Checking Python dependencies..."
	@$(RUN) deptry .
	@echo "==> Checking Python imports..."
	@$(RUN) lint-imports
	@echo "==> Type checking Python code..."
	@$(RUN) mypy

.PHONY: test
test: $(VENV)
	@echo "==> Testing Python code..."
	@$(RUN) pytest

# No coverage: the tests only exercise the compose services.
.PHONY: coverage
coverage:

.DEFAULT_GOAL := test
