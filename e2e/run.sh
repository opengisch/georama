#!/usr/bin/env bash
# Runs the end to end tests on the QGIS projects of georama_qgis_projects:
# clones the projects, starts a georama stack of its own, tests it through its API and
# removes the stack and the projects again. Arguments are passed on to pytest, e.g.
# `e2e/run.sh -k project_simple_3.44.7`.
set -euo pipefail
cd "$(dirname "$0")/.."

# a compose project of its own, so the volumes of the dev stack stay untouched
export COMPOSE_PROJECT_NAME=georama-e2e
export COMPOSE_FILE=compose.yml:compose.dev.yml
# the folder georama and the QSL services read the projects from
export LOCAL_PROJECTS=./e2e/projects
E2E_ADMIN_PASSWORD=$(openssl rand -hex 16)
export E2E_ADMIN_PASSWORD

# 4. shutdown and cleanup, also when a step fails
trap 'docker compose down -v; rm -rf e2e/projects' EXIT

# 1. clone the projects into the folder of the global organisation
git clone --depth 1 git@github.com:opengisch/georama_qgis_projects.git \
  e2e/projects/global

# 2. start georama, healthy means the database, the queue and a QSL worker answer
docker compose up -d --build
docker compose up -d --wait georama
docker compose exec -T georama uv run manage migrate
docker compose exec -T -e DJANGO_SUPERUSER_PASSWORD="$E2E_ADMIN_PASSWORD" georama \
  uv run manage createsuperuser --noinput --username e2e --email e2e@example.org

# 3. test the features of each project through the API
docker compose exec -T -e E2E_ADMIN_PASSWORD georama uv run pytest e2e "$@"
