PNPM ?= pnpm
PYTHON ?= python3

.PHONY: install mobile api test api-test mobile-typecheck
.PHONY: dev-up dev-status

install:
	$(PNPM) install
	cd apps/api && $(PYTHON) -m pip install -e ".[dev]"

mobile:
	$(PNPM) mobile:start

api:
	cd apps/api && $(PYTHON) -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

test:
	cd apps/api && $(PYTHON) -m pytest

api-test:
	cd apps/api && $(PYTHON) -m pytest

mobile-typecheck:
	$(PNPM) mobile:typecheck

dev-up:
	./scripts/dev_up.sh

dev-status:
	./scripts/dev_status.sh
