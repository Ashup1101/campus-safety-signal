.PHONY: smoke-hosted app-env app-env-local web-static deploy-server deploy-secrets deploy-check hosted-off hosted-on server-bundle install lint format typecheck test audit check backup schedule unschedule db-migrate db-check auth-check \
	infra-check infra-plan infra-apply lambda-package cloud-off cloud-on transform demo-seed demo-drill demo-all-clear demo-replay demo-crowd \
	demo-assets demo demo-rehearsal demo-stop demo-record demo-walk demo-walk-home apps-check

# One KEY=value from .env, read without sourcing it (values are never executed).
env = $(shell sed -n 's/^$(1)=//p' .env 2>/dev/null | tail -n 1 | tr -d "\"'")

# The lake: a file:// lake under data/ until .env sets LAKE_URI=s3://<bucket>/lake.
LAKE_URI := $(or $(call env,LAKE_URI),file://$(CURDIR)/data/lake)
AWS_ENV := $(if $(call env,AWS_PROFILE),AWS_PROFILE='$(call env,AWS_PROFILE)') \
	$(if $(call env,AWS_REGION),AWS_REGION='$(call env,AWS_REGION)')

# Pinned Terraform, checksum-verified, kept under .tools/ (gitignored); same binary as CI.
TF_VERSION := 1.16.5
TF_SHA256_darwin_arm64 := ecdef65e24193d627f27c39baeda31295f08c938d8a3d4764f442fb916d4b7dc
TF_SHA256_linux_amd64 := 2bc2fcfff033265c9e02ca0351f01794eb122f62a9b2a49a3294b9e49eaab5e4
TF_PLATFORM := $(shell uname -s | tr A-Z a-z)_$(shell uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/')
TF := .tools/terraform-$(TF_VERSION)/terraform

install:
	uv sync --locked
	uv run pre-commit install --install-hooks

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy

test:
	uv run pytest

# Audit the locked set (dev tools included); uv venvs ship without pip, so skip it.
audit:
	uv export --locked --no-emit-project --group train --format requirements-txt \
		| uv run pip-audit --require-hashes --disable-pip -r /dev/stdin

check: lint typecheck test audit infra-check

# Replay all of bronze into silver: parse, dbt build (tests + contract), publish.
# EXTRACTOR=llm_fallback adds cached T3-lite answers for snapshots the rules could not read.
EXTRACTOR ?= rules
transform:
	LAKE_URI='$(LAKE_URI)' $(AWS_ENV) uv run lake transform --extractor $(EXTRACTOR)

# Local-only notes (CLAUDE.md, .notes/) to s3://<bucket>/_private/notes/; S3 versioning keeps
# every earlier copy. The lake itself is already versioned in S3.
backup:
	LAKE_URI='$(LAKE_URI)' $(AWS_ENV) uv run lake backup-notes

# Daily LaunchAgent for `iu-crime-log run` (macOS).
schedule:
	uv run python scripts/launchd_job.py install

unschedule:
	uv run python scripts/launchd_job.py uninstall

$(TF):
	@hash='$(TF_SHA256_$(TF_PLATFORM))'; \
	test -n "$$hash" || { echo "no pinned terraform for $(TF_PLATFORM)" >&2; exit 1; }; \
	dir='$(dir $(TF))'; zip="$$dir/terraform.zip"; mkdir -p "$$dir"; \
	curl -sSfL -o "$$zip" \
		https://releases.hashicorp.com/terraform/$(TF_VERSION)/terraform_$(TF_VERSION)_$(TF_PLATFORM).zip; \
	echo "$$hash  $$zip" | shasum -a 256 -c - >/dev/null || { rm -f "$$zip"; exit 1; }; \
	unzip -q -o "$$zip" terraform -d "$$dir" && rm "$$zip"

# No credentials needed: formatting and schema validation only (also run in CI).
infra-check: $(TF)
	$(TF) -chdir=infra fmt -check -recursive
	$(TF) -chdir=infra init -backend=false -input=false -lockfile=readonly >/dev/null
	$(TF) -chdir=infra validate

# The Lambda code: src/campus_safety plus certifi (the runtime ships boto3 but not certifi).
# Copies only; a file removed from src/ stays in the package until infra/.build/ is cleared.
PACKAGE := infra/.build/package
lambda-package:
	mkdir -p $(PACKAGE)
	rsync -a --exclude __pycache__ src/campus_safety $(PACKAGE)/
	rsync -a --exclude __pycache__ \
		"$$(uv run python -c 'import certifi, os; print(os.path.dirname(certifi.__file__))')" $(PACKAGE)/

# Plan with the AWS profile and region from .env and the gh CLI's token; review, then apply.
# A plan from a checkout behind main would undo merged infrastructure: refuse it.
infra-plan: $(TF) lambda-package
	@test -n '$(call env,AWS_PROFILE)' -a -n '$(call env,AWS_REGION)' \
		|| { echo "set AWS_PROFILE and AWS_REGION in .env" >&2; exit 1; }
	@git fetch -q origin main \
		|| { echo "cannot reach GitHub: not planning from a possibly stale checkout" >&2; exit 1; }
	@git merge-base --is-ancestor origin/main HEAD \
		|| { echo "this checkout is behind origin/main: git pull first" >&2; exit 1; }
	AWS_PROFILE='$(call env,AWS_PROFILE)' AWS_REGION='$(call env,AWS_REGION)' \
		GITHUB_TOKEN="$$(gh auth token)" sh -c \
		'$(TF) -chdir=infra init -input=false -lockfile=readonly && $(TF) -chdir=infra plan -input=false -out=tfplan'

# Free-credit switch: cloud-off removes everything that runs or bills while idle (the daily
# Lambda + schedule, and the alert and bronze-event plumbing if ever enabled); the lake bucket
# and its data stay. cloud-on brings the daily capture back. The choice lives in a gitignored
# infra/cloud.auto.tfvars, so a later plain infra-plan keeps it.
cloud-off:
	printf 'enable_daily_ingest  = false\nenable_alerts        = false\nenable_bronze_events = false\n' \
		> infra/cloud.auto.tfvars
	$(MAKE) infra-plan && $(MAKE) infra-apply

cloud-on:
	printf 'enable_daily_ingest = true\n' > infra/cloud.auto.tfvars
	$(MAKE) infra-plan && $(MAKE) infra-apply

# Applies exactly the reviewed plan file.
infra-apply: $(TF)
	AWS_PROFILE='$(call env,AWS_PROFILE)' AWS_REGION='$(call env,AWS_REGION)' \
		GITHUB_TOKEN="$$(gh auth token)" $(TF) -chdir=infra apply -input=false tfplan

# Local IUPD demo server (apps/server, 127.0.0.1 only). Drills and replays reach test accounts only.
DEMO := PYTHONPATH=apps/server nice -n 10 uv run python -m demo_server
demo-seed:
	$(DEMO) seed

# Supabase / Postgres family data: DEMO_DATABASE_URL in .env (read by the command, never echoed).
# Unset = SQLite in data/demo/. make db-migrate brings the schema up to date; make db-check
# reports connection, schema version and row-level security (names and counts only).
db-migrate:
	$(DEMO).migrate migrate

db-check:
	$(DEMO).migrate check

# Sign-in and email setup (AUTH_MODE, EMAIL_MODE, SUPABASE_*, SMTP_*, EMAIL_* in .env): which
# settings are present (names only, never values) and whether Supabase's signing keys are reachable.
auth-check:
	$(DEMO).supabase_auth

demo-drill:
	$(DEMO) drill

demo-all-clear:
	$(DEMO) all-clear

# make demo-crowd AREA=imu: 5 made-up test students say a busy_areas place is crowded (local
# demo only); make demo-crowd CLEAR=1 takes them back.
demo-crowd:
	$(DEMO) crowd --area '$(or $(AREA),kirkwood)' $(if $(CLEAR),--clear)

# make demo-replay REPLAY=kirkwood_2026_11_01 (ids: data/manual/demo_incidents.yaml)
demo-replay:
	@test -n '$(REPLAY)' || { echo "usage: make demo-replay REPLAY=<id>" >&2; exit 1; }
	$(DEMO) replay '$(REPLAY)'

# Pinned pmtiles CLI (go-pmtiles, checksum-verified, macOS arm64) for the offline map extract.
PMTILES_VERSION := 1.31.2
PMTILES_SHA256 := 40528f7f616fcbf91207cd48c8fc023d213f6d86c0cbf1f748732803d1880f3d
PMTILES := .tools/pmtiles-$(PMTILES_VERSION)/pmtiles

$(PMTILES):
	@test "$(TF_PLATFORM)" = darwin_arm64 || { echo "demo assets: macOS arm64 only" >&2; exit 1; }
	@dir='$(dir $(PMTILES))'; zip="$$dir/pmtiles.zip"; mkdir -p "$$dir"; \
	curl -sSfL -o "$$zip" \
		https://github.com/protomaps/go-pmtiles/releases/download/v$(PMTILES_VERSION)/go-pmtiles-$(PMTILES_VERSION)_Darwin_arm64.zip; \
	echo "$(PMTILES_SHA256)  $$zip" | shasum -a 256 -c - >/dev/null || { rm -f "$$zip"; exit 1; }; \
	unzip -q -o "$$zip" pmtiles -d "$$dir" && rm "$$zip"

# Offline map for the demo web app: Bloomington extract + fonts + sprites into data/demo/tiles/.
demo-assets: $(PMTILES)
	nice -n 10 uv run python scripts/fetch_demo_assets.py $(PMTILES)

# The whole local demo: server (127.0.0.1:8100), web (localhost:3100), iPhone app in one Simulator.
# Installs node packages only if missing. `make demo-stop` ends every demo process.
demo:
	uv run python scripts/demo.py start

# The IUPD demo end to end in one process with fakes: drill, pop-up seen, I'm safe, Are you OK?,
# all-clear. Prints pass/fail per beat; exit 1 on any failure (also runs in CI as a test).
# The apps' public settings for the hosted pieces (v23): HOSTED_SERVER and HOSTED_ORIGINS (https).
app-env:
	uv run python scripts/app_env.py --server "$(HOSTED_SERVER)" --website "$(HOSTED_ORIGINS)"

app-env-local:  ## the apps point at the Mac again
	uv run python scripts/app_env.py --local

# The website as plain files for a free static host (v23): apps/web/out/. HOSTED_SERVER is the alert
# server's https address; the Supabase public values come from .env (public values only).
WEB_ENV = STATIC_EXPORT=1 NEXT_TELEMETRY_DISABLED=1 NEXT_PUBLIC_MAPLIBRE_WORKER=/maplibre-gl-worker.mjs
web-static:
	@test -n "$(HOSTED_SERVER)" || (echo "set HOSTED_SERVER=https://<your server>" && exit 1)
	cd apps/web && $(WEB_ENV) NEXT_PUBLIC_DEMO_SERVER=$(HOSTED_SERVER) nice -n 10 npx next build
	cp apps/web/node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs apps/web/out/maplibre-gl-worker.mjs
	@echo "upload apps/web/out/ to the static host (README: Run it hosted)"

deploy-server:  ## this commit + the newest bundle to DEPLOY_HOST over SSH, then restart (v23)
	uv run python scripts/deploy.py server

deploy-secrets:  ## allowlisted .env names -> the VM's root-only env file; prints names only
	uv run python scripts/deploy.py secrets

hosted-off:  ## stop the hosted alert service (credit guard); data and the VM stay
	uv run python scripts/deploy.py off

hosted-on:  ## start it again
	uv run python scripts/deploy.py on

smoke-hosted:  ## one pass over the hosted pilot as three test accounts (HOSTED_SERVER, SMOKE_*_TOKEN)
	uv run python scripts/smoke_hosted.py

deploy-check:  ## the hosted server's public health page (DEPLOY_DOMAIN)
	uv run python scripts/deploy.py check

server-bundle:  ## the data a hosted server reads, in one archive under data/deploy/ (v23)
	nice -n 10 uv run python scripts/server_bundle.py

demo-rehearsal:
	nice -n 10 uv run python scripts/rehearsal.py

demo-stop:
	uv run python scripts/demo.py stop

# A clean recording: stops any demo, sets the demo database aside (.bak), starts one stack, prints the steps.
demo-record:
	uv run python scripts/demo.py record

# Move the Simulator along Kirkwood into the 400 block, then home (Share until I'm home).
demo-walk:
	uv run python scripts/demo.py walk

demo-walk-home:
	uv run python scripts/demo.py walk-home

# TypeScript checks for both apps (also in CI). Installs node packages only if missing.
apps-check:
	cd apps/web && { test -d node_modules || npm ci --no-fund --no-audit; } && npm run typecheck && npm run lint && npm test
	cd apps/mobile && { test -d node_modules || npm ci --no-fund --no-audit; } && npm run typecheck && npm test
