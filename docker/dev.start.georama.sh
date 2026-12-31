#!/bin/bash

reload_dirs=(--reload-dir /app/src)

# watches mounted flytower sources too (see compose.dev_with_flytower.yml)
if [ -n "${DEV_FLYTOWER_SOURCES:-}" ]; then
  reload_dirs+=(
    --reload-dir "${DEV_FLYTOWER_SOURCES}/src/flytower/interface"
    --reload-dir "${DEV_FLYTOWER_SOURCES}/src/flytower/dispatcher"
  )
fi

exec uv run uvicorn \
  --host 0.0.0.0 \
  --port 4242 \
  "${reload_dirs[@]}" \
  --reload georama.asgi:application
