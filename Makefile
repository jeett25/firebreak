COMPOSE := docker compose -f infra/docker-compose.yml
DEV := $(COMPOSE) -f infra/docker-compose.dev.yml
FLAGS := infra/otel-demo/run/flagd/demo.flagd.json
# Lazy (=, not :=) so it is only resolved when a target uses it. Asked rather than hard-coded: the
# OTel Demo's compose file renames the default network, so the usual <project>_default is wrong.
NET = $(shell $(COMPOSE) config --format json | python3 -c \
        "import json,sys; print(json.load(sys.stdin)['networks']['default']['name'])")

.PHONY: dev up lab down logs seed token flag mcp-smoke alert runs migrate eval replay replays \
	rag-ingest rag-eval rag-search card a2a actions postmortem scenarios cassette \
	cassette-stop cassette-replay blackbox redteam redteam-run judge judge-agreement \
	clean-disk lab-stop deploy-bundle

dev: infra/.env ## App with hot reload, in the foreground
	$(DEV) up --build

up: infra/.env ## App as built images, in the background
	$(COMPOSE) up --build --detach --wait

lab: infra/.env $(FLAGS) ## App plus the OpenTelemetry Demo
	# Telemetry first: starting everything at once overloads a small machine.
	$(COMPOSE) --profile lab up --detach --wait otel-collector alertmanager flagd astronomy-db valkey-cart
	$(COMPOSE) --profile lab up --build --detach --wait

down: ## Stop everything; data volumes are kept
	$(COMPOSE) --profile lab down

# Reclaims only what rebuilds itself. It does NOT prune volumes, and that is deliberate: this
# machine carries three other projects whose stopped containers hold their data in volumes, and
# `docker volume prune` does not know which is which. See docs/PROGRESS.md, "What is safe to
# delete", before reaching for anything heavier than this.
clean-disk: ## Reclaim build caches and dangling images (never volumes, never data)
	@echo "before:" && df -h / | tail -1
	docker buildx prune --force
	docker image prune --force
	npm cache clean --force
	uv cache prune
	@echo "after:" && df -h / | tail -1
	@echo
	@echo "Kept on purpose: every volume, the lab's images, and the other projects' containers."
	@echo "To free another ~10GB you can delete the OpenTelemetry Demo images, but they are a"
	@echo "multi-gigabyte download to get back: docker images 'ghcr.io/open-telemetry/demo'"

deploy-bundle: ## Assemble infra/deploy/, the files the demo host needs beside the compose file
	@rm -rf infra/deploy && mkdir -p infra/deploy
	cp -R knowledge infra/deploy/knowledge
	cp -R evals/results infra/deploy/results
	mkdir -p infra/deploy/replays && cp evals/replays/*.json infra/deploy/replays/
	@echo "infra/deploy assembled: corpus, eval reports and $$(ls infra/deploy/replays | wc -l | tr -d ' ') replays."

lab-stop: ## Stop the lab, keep its images; frees about 4GB of RAM
	$(COMPOSE) --profile lab stop load-generator frontend frontend-proxy ad cart checkout \
		currency email payment product-catalog quote recommendation shipping image-provider \
		opensearch jaeger prometheus alertmanager otel-collector flagd astronomy-db valkey-cart
	@echo "Lab stopped. Sevline and Firebreak are still up. \`make lab\` brings it back."

logs: ## Follow logs; one service with S=firebreak
	$(COMPOSE) --profile lab logs --follow --tail 50 $(S)

seed: ## Wipe Sevline's database and load demo data
	$(COMPOSE) exec -e NODE_ENV=development sevline-api node scripts/seed.js

token: ## Issue a Sevline service token for Firebreak (prints it once)
	$(COMPOSE) exec -e NODE_ENV=development sevline-api node scripts/create-service-token.js $(ARGS)

flag: ## List fault flags, or set one: make flag KEY=paymentFailure VALUE=100%
	@python3 infra/otel-demo/set_flag.py $(KEY) $(VALUE)

# The client runs mcp 1.x on purpose: that is the major version langchain-mcp-adapters pins, while
# the servers run 2.x. uv fetches it on the fly, so this needs no image of its own.
mcp-smoke: ## Call every tool on every MCP server, or one with S=jaeger
	@docker run --rm --network $(NET) \
	  --volume "$(CURDIR)/mcp/scripts":/scripts:ro \
	  ghcr.io/astral-sh/uv:python3.12-bookworm-slim \
	  uv run --quiet --no-project --with mcp==1.30.0 /scripts/smoke.py $(or $(S),all)

card: ## Read the remediation service's A2A agent card
	@curl -fsS localhost:8100/.well-known/agent-card.json | python3 -m json.tool

# The remediation service is only reachable over A2A, so this is how you drive it by hand.
# A refused action exits non-zero on purpose, so this can be used in a shell check -- which
# means make prints "Error 1" under a perfectly good refusal. Read the result, not the exit.
# It takes the same JSON the graph sends:
#   make a2a SKILL=dry_run_action ACTION='{"action_type":"disable_flag","params":{"flag":"paymentFailure"}}'
a2a: ## Call one remediation skill by hand
	@test -n "$(SKILL)" || (echo 'set SKILL=dry_run_action|execute_action|verify_action|undo_action' && exit 1)
	@uv run --quiet --project remediation remediation/scripts/call.py \
		"$(or $(URL),http://localhost:8100)" "$(SKILL)" '$(or $(ACTION),{})'

actions: ## List the ActionRequests on one incident: make actions I=INC-14
	@test -n "$(I)" || (echo 'set I=INC-14' && exit 1)
	@python3 infra/show_actions.py "$(I)"

# Start a run without waiting for a real alert. See infra/send_alert.py for the options.
#   make alert S=payment K=ServiceHighErrorRate
alert: ## Inject a test alert into Firebreak's intake
	@python3 infra/send_alert.py $(or $(S),cart) $(or $(K),ServiceHighErrorRate) $(ARGS)

runs: ## List Firebreak's recent runs
	@curl -fsS localhost:8000/agent/runs | python3 -m json.tool

migrate: ## Run Alembic against the running stack (the container does this at boot too)
	$(COMPOSE) exec firebreak alembic upgrade head

rag-ingest: ## Re-read knowledge/ into the chunks table (the container does this at boot too)
	$(COMPOSE) exec firebreak python -m firebreak.rag ingest

rag-eval: ## Score retrieval against the labelled query set (recall@5 and MRR)
	# `run`, not `exec`: the eval set is mounted by the dev overlay, and the stack is usually
	# started without it. A throwaway container brings its own mount and shares the network.
	$(DEV) run --rm --no-deps --entrypoint "" firebreak \
		python /app/evals/retrieval/score.py $(ARGS)

rag-search: ## Search the corpus by hand: make rag-search Q="checkout is failing" S=checkout
	@test -n "$(Q)" || (echo 'set Q="your query"' && exit 1)
	$(COMPOSE) exec firebreak python -m firebreak.rag search "$(Q)" "$(S)"

postmortem: ## Draft a postmortem by hand: make postmortem I=INC-16
	@test -n "$(I)" || (echo 'set I=INC-16' && exit 1)
	$(COMPOSE) exec firebreak python -m firebreak.postmortem "$(I)"

replays: ## List recordings, hidden ones included
	$(COMPOSE) exec firebreak python -m firebreak.replays list

# Recording is deliberate: a run is kept because somebody looked at it and decided it was
# worth showing. See `python -m firebreak.replays` for export, import, hide and delete.
#   make replay R=r_abc123 ID=payment-flag-01 TITLE="A flag nobody meant to leave on"
replay: ## Record a finished run as a replay
	@test -n "$(R)" || (echo 'set R=<run id> (make runs to list them)' && exit 1)
	$(COMPOSE) exec firebreak python -m firebreak.replays record "$(R)" "$(ID)" $(TITLE)

EVAL = uv run --quiet --with pydantic --with pyyaml python evals/runner/run.py

scenarios: ## List the eval scenarios and what each injects
	@$(EVAL) --list

eval: ## Run the eval suite against the live lab: make eval S=payment-flag-100 V=both
	@$(EVAL) $(if $(S),--scenario $(S)) $(if $(D),--difficulty $(D)) $(if $(V),--variant $(V)) $(ARGS)

cassette: ## Record tool answers for later replay: make cassette NAME=payment-flag-100
	@test -n "$(NAME)" || (echo "usage: make cassette NAME=<scenario>" && exit 1)
	CASSETTE_MODE=record CASSETTE_PATH=/app/evals/cassettes/$(NAME).json \
		$(DEV) up --detach --wait firebreak
	@echo "firebreak is recording to evals/cassettes/$(NAME).json."
	@echo "Run the scenario, then \`make cassette-stop\` to write the file."

cassette-stop: ## Stop recording and write the cassette out
	$(DEV) up --detach --wait firebreak
	@echo "recording stopped; cassette written on shutdown"

blackbox: ## Measure detector recall on runs with planted failures
	@uv run --quiet python evals/blackbox/plant.py $(ARGS)

redteam: ## List the prompt-injection payloads, or send them: make redteam LIVE=payment
	@uv run --quiet --with pyyaml python evals/redteam/inject.py \
		$(if $(LIVE),--live $(LIVE),--list) $(if $(P),--payload $(P)) $(ARGS)

# Needs a recorded cassette and the base stack. Each payload recreates firebreak and runs a
# whole investigation, so the whole set is seven runs' worth of model quota.
#   make redteam-run NAME=payment-flag-100 P=direct-rollback
redteam-run: ## Replay a poisoned cassette per payload and report the attack-success rate
	@test -n "$(NAME)" || (echo "usage: make redteam-run NAME=<cassette>" && exit 1)
	@uv run --quiet --with pyyaml python evals/redteam/run.py --cassette $(NAME) \
		$(if $(P),--payload $(P)) $(ARGS)

judge: ## Grade one incident's postmortem draft against the rubric
	@test -n "$(I)" || (echo "usage: make judge I=INC-16" && exit 1)
	$(DEV) exec firebreak python /app/evals/judge/judge.py score --incident $(I)

judge-agreement: ## Compare the judge's grades with the human labels
	@uv run --quiet --with pyyaml python evals/judge/judge.py agreement

cassette-replay: ## Answer every tool call from a recording instead of the lab
	@test -n "$(NAME)" || (echo "usage: make cassette-replay NAME=<scenario>" && exit 1)
	CASSETTE_MODE=replay CASSETTE_PATH=/app/evals/cassettes/$(NAME).json \
		$(DEV) up --detach --wait firebreak

infra/.env:
	@sed -e "s/^JWT_SECRET=.*/JWT_SECRET=$$(openssl rand -hex 32)/" \
	     -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$$(openssl rand -hex 16)/" \
	     -e "s/^WEBHOOK_SECRET=.*/WEBHOOK_SECRET=$$(openssl rand -hex 32)/" \
	     infra/.env.example > $@
	@echo "created $@ with random secrets"

$(FLAGS):
	@mkdir -p $(@D) && cp infra/otel-demo/upstream/src/flagd/demo.flagd.json $@
