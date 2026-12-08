#!/bin/sh
set -eu

# Файлы multiprocess-режима от прошлого запуска дали бы «воскресшие» счётчики.
if [ -n "${PROMETHEUS_MULTIPROC_DIR:-}" ]; then
    mkdir -p "$PROMETHEUS_MULTIPROC_DIR"
    find "$PROMETHEUS_MULTIPROC_DIR" -mindepth 1 -delete
fi

exec "$@"
