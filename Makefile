# =============================================================================
# hotspot.kubifa - developer entrypoints
#
#   make            -> list targets
#   make up         -> build + start the whole dev stack
#   make verify     -> run all acceptance checks (a)-(g)
# =============================================================================

SHELL := /bin/bash
.DEFAULT_GOAL := help

COMPOSE      := docker compose
PROD_COMPOSE := docker compose -f docker-compose.yml -f docker-compose.prod.yml

.PHONY: help env up down logs ps reset build shell-backend shell-mysql shell-redis \
        migrate revision test lint fmt seed seed-admin health radius-test radius-debug \
        verify verify-no-secrets prod-config prod-up prod-down clean

help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-18s\033[0m %s\n", $$1, $$2}'

env: ## Create .env from .env.example (refuses to overwrite)
	@if [ -f .env ]; then \
		echo ".env already exists - leaving it alone."; \
	else \
		cp .env.example .env; \
		echo "Created .env - now replace every CHANGE_ME value."; \
	fi

up: env ## Build and start the development stack (detached)
	$(COMPOSE) up -d --build
	@echo "Waiting for containers to report healthy..."
	@./infra/scripts/wait-for-healthy.sh 180

down: ## Stop and remove containers (keeps named volumes)
	$(COMPOSE) down --remove-orphans

clean: ## Stop and remove containers AND volumes (destroys data)
	$(COMPOSE) down -v --remove-orphans

logs: ## Follow logs of all services
	$(COMPOSE) logs -f --tail=100

ps: ## Show container status
	$(COMPOSE) ps

build: ## Rebuild all images without starting
	$(COMPOSE) build

reset: clean up ## Full reset: wipe volumes, rebuild, restart

shell-backend: ## Open a shell inside the backend container
	$(COMPOSE) exec backend bash

shell-mysql: ## Open a MySQL shell as the unprivileged app user
	$(COMPOSE) exec mysql sh -c 'mysql -u"$$MYSQL_USER" -p"$$MYSQL_PASSWORD" "$$MYSQL_DATABASE"'

shell-redis: ## Open redis-cli inside the redis container
	$(COMPOSE) exec redis redis-cli

migrate: ## Apply Alembic migrations (none exist yet - no-op by design)
	$(COMPOSE) exec backend alembic upgrade head

revision: ## Create a new empty Alembic revision: make revision m="add vouchers"
	$(COMPOSE) exec backend alembic revision -m "$(m)"

test: ## Run the backend test suite inside the stack
	$(COMPOSE) exec backend pytest -q

lint: ## Ruff + Black check (no writes)
	$(COMPOSE) exec backend ruff check app tests
	$(COMPOSE) exec backend black --check app tests

fmt: ## Auto-format the backend
	$(COMPOSE) exec backend black app tests
	$(COMPOSE) exec backend ruff check --fix app tests

seed: ## DEV ONLY: insert the RADIUS test user used by acceptance check (c)
	$(COMPOSE) exec -T mysql sh -c 'mysql -u"$$MYSQL_USER" -p"$$MYSQL_PASSWORD" "$$MYSQL_DATABASE" -e "INSERT INTO radcheck (username, attribute, op, value) VALUES (\"hotspot.kubifatest\", \"Cleartext-Password\", \":=\", \"hotspot.kubifapass\") ON DUPLICATE KEY UPDATE value = VALUES(value);"'

seed-admin: ## DEV ONLY: provision the .env bootstrap admin (override: EMAIL=... PHONE=...)
	$(COMPOSE) exec -e ADMIN_PASSWORD="$(ADMIN_PASSWORD)" backend \
		python -m app.admin.seed $(if $(EMAIL),--email "$(EMAIL)") $(if $(PHONE),--phone "$(PHONE)")
@echo "radcheck seeded with hotspot.kubifatest / hotspot.kubifapass (dev only)."

health: ## Print health status of every container
	$(COMPOSE) ps --format 'table {{.Name}}\t{{.Service}}\t{{.Status}}'

radius-test: ## Acceptance (c): authenticate hotspot.kubifatest through FreeRADIUS
	@./infra/scripts/verify-radius-auth.sh

radius-debug: ## Run FreeRADIUS in debug mode in the foreground (Ctrl+C to stop)
	$(COMPOSE) stop freeradius
	$(COMPOSE) run --rm --service-ports freeradius -X

verify: ## Run acceptance checks (b)(c)(e)(f)(g)
	@./infra/scripts/verify.sh

verify-no-secrets: ## Acceptance (f): fail if a tracked file looks like it holds a secret
	@echo ">> Checking for committed secrets..."
	@git grep -nE '^(MYSQL_ROOT_PASSWORD|MYSQL_PASSWORD|RADIUS_DB_PASSWORD|RADIUS_SHARED_SECRET|BACKEND_SECRET_KEY|JWT_SECRET|JWT_REFRESH_SECRET)=[^C]' \
		-- ':!*.example' ':!*.md' && exit 1 || echo "   no committed credentials found"

prod-config: ## Render the production compose file without starting it
	$(PROD_COMPOSE) config > /dev/null && echo "prod compose is valid"

prod-up: ## Start the production stack (no source mounts, pinned images)
	$(PROD_COMPOSE) up -d --build

prod-down: ## Stop the production stack
	$(PROD_COMPOSE) down
