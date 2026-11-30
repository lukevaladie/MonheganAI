# Common tasks. Run `make` to see them.
.DEFAULT_GOAL := help
PY := .venv/bin/python

help:  ## Show these tasks
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 12

setup:  ## Install everything and create the database (run once)
	test -d .venv || python3 -m venv .venv
	.venv/bin/pip install -q -r backend/requirements.txt
	cd frontend && npm ci --silent
	cd runtime && npm ci --ignore-scripts
	test -f .env || printf 'DEBUG=1\nDATABASE_URL=postgres://localhost:5432/vibearcade\n' > .env
	createdb vibearcade 2>/dev/null || true
	cd backend && ../$(PY) manage.py migrate --no-input
	cd frontend && npm run build --silent
	@echo "Ready. Run 'make dev', then open http://localhost:8000"

dev:  ## Run the platform, the games service and the front end, reloading on change
	./scripts/dev

desktop-runtime:  ## Prepare the Windows x64 export template
	$(PY) desktop/prepare.py

demo:  ## Create a demo account with a published game
	cd backend && ../$(PY) manage.py demo

test:  ## Run the back-end tests, then lint and build the front end
	cd backend && DEBUG=1 ../$(PY) manage.py test --no-input
	cd runtime && node --test
	cd frontend && npm run lint && npm run build

clean-objects:  ## Remove stored file versions nothing refers to any more
	cd backend && ../$(PY) manage.py gitgc --delete

.PHONY: help setup dev desktop-runtime demo test clean-objects
