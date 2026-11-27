# PharmaLens developer commands. Everything runs in containers (the API needs Python 3.11+).

DEV_RUN = docker compose run --rm --no-deps \
	-v "$(CURDIR)/project:/app/project" -v "$(CURDIR)/data:/app/data" \
	-v "$(CURDIR)/docs:/app/docs" -v "$(CURDIR)/scripts:/app/scripts"

.PHONY: up down logs test test-rules eval eval-e2e fixtures reset-db openapi

up:            ## Build and start db + api + web
	docker compose up -d --build
	@echo "Web: http://localhost:$${PL_WEB_PORT:-3100}  (accounts: staff, pharmacist)"

down:          ## Stop the stack (data is kept)
	docker compose down

logs:
	docker compose logs -f api web

test:          ## All tests, including the end-to-end API tests against Postgres
	docker compose up -d db
	$(DEV_RUN) api python -m pytest -q

test-rules:    ## Rules engine and knowledge base only (no database needed)
	$(DEV_RUN) -e DATABASE_URL= api python -m pytest -q tests/test_kb.py tests/test_rules.py tests/test_eval_screening.py

openapi:       ## Rewrite docs/openapi.json (the mobile apps' contract); then run mobile/tool/generate_api.sh
	$(DEV_RUN) -e DATABASE_URL= api python -m pharmalens.api.openapi_export /app/docs/openapi.json

eval:          ## Screening-only evaluation (M3-M6, M8); writes docs/research/eval_results/
	$(DEV_RUN) api python -m pharmalens.eval.run --mode screening --out /app/docs/research/eval_results

eval-e2e:      ## Extraction (M1, M2) + end-to-end with the configured provider
	$(DEV_RUN) api python -m pharmalens.eval.run --mode e2e --runs 3 --out /app/docs/research/eval_results

fixtures:      ## Re-render fixture prescription images and their manifest
	$(DEV_RUN) api python /app/scripts/make_fixture_images.py /app/data

reset-db:      ## Delete all local data (prescriptions, audit log, patients) and start clean
	docker compose down -v
