#!/bin/bash

set -e

# convenience switch to prevent sync of the venv
if [ "${DEV_SYNC:-1}" = "1" ] && [ -f uv.lock ] && command -v uv >/dev/null; then
  uv sync --group dev
fi

# compiles the translation catalogs (*.po -> *.mo) of the mounted sources
for po in src/georama/locale/*/LC_MESSAGES/django.po; do
  msgfmt --check-format -o "${po%.po}.mo" "$po"
done

# installs mounted flytower sources editable over the locked version
if [ -n "${DEV_FLYTOWER_SOURCES:-}" ]; then
  # uv pip ignores UV_PROJECT_ENVIRONMENT and would pick up a host .venv mounted in /app
  uv pip install --python "${UV_PROJECT_ENVIRONMENT}" -e "${DEV_FLYTOWER_SOURCES}[dispatcher]"
fi

# this just starts the container without a service in it
# useful for devcontainer usage where you start the service
# then inside the container itself => DEV_AUTOSTART=0
[ "${DEV_AUTOSTART:-1}" = "0" ] && exec sleep infinity

# calls the actual command
exec "$@"
