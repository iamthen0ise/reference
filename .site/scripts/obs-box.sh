#!/usr/bin/env bash
# Прогон демонстраций страниц «Observability» в боксе стенда obs-lab: up | down | block PAGE TITLE | verify PAGE | shell.
# Стенд — Labs/obs-lab (compose-проект obs-lab). Блок исполняется внутри сервиса box (q, promql-eval, stand в PATH).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
compose_file="$root/Labs/obs-lab/compose.yaml"
limit="${OBS_BOX_TIMEOUT:-180}"

# shellcheck source=lib/extract-block.sh
. "$here/lib/extract-block.sh"

usage() {
  echo "usage: obs-box.sh up | down | block PAGE TITLE | verify PAGE | shell" >&2
  exit 2
}

compose() { docker compose -p obs-lab -f "$compose_file" "$@"; }

box_running() {
  [ -n "$(compose ps --status running -q box 2>/dev/null || true)" ]
}

require_box() {
  box_running || { echo "not running: obs-lab box; run make obslab-up" >&2; return 1; }
}

cmd_up() { compose up -d --build --wait; }

cmd_down() { compose down -v; }

# Выполняет блок, stdout и stderr блока — наружу, код выхода блока — в код функции.
run_block() {
  local page="$1" title="$2" code lang body="" f rc=0 start
  code="$(extract_block "$page" "$title")" || return 1
  require_box || return 1
  lang="${code%%$'\n'*}"
  case "$code" in *$'\n'*) body="${code#*$'\n'}" ;; esac
  # Тело — во временный файл в боксе: stdin блока свободен (/dev/null), команда,
  # читающая stdin, не съест остаток скрипта.
  f="/tmp/obs-box-block.$$.$RANDOM"
  printf '%s\n' "$body" | compose exec -T box sh -c 'cat > "$1"' _ "$f"
  start=$SECONDS
  case "$lang" in
    sh) compose exec -T box timeout -k 5 "$limit" bash "$f" </dev/null || rc=$? ;;
    python) compose exec -T box timeout -k 5 "$limit" python3 -u "$f" </dev/null || rc=$? ;;
    *) echo "unknown language: $lang" >&2; rc=1 ;;
  esac
  compose exec -T box rm -f "$f" </dev/null >/dev/null 2>&1 || true
  # 124 — блок снят по TERM; 137 — проигнорировал TERM и добит KILL через 5 с (timeout -k).
  # Те же коды даёт и сам блок (137 — любой SIGKILL), поэтому ещё сверяем время с лимитом.
  if { [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; } && [ $((SECONDS - start)) -ge "$limit" ]; then
    echo "block timed out: $title" >&2
  fi
  return "$rc"
}

cmd_block() {
  [ $# -eq 2 ] && [ -n "$1" ] && [ -n "$2" ] || usage
  local rc=0
  run_block "$1" "$2" || rc=$?
  exit "$rc"
}

# Для каждого блока sh/python с заголовком «PromQL: ...» раскладывает в каталог $2
# список заголовков (titles) и ожидаемый вывод (exp.N) — ближайший следующий блок text title="Вывод".
split_promql() {
  local page="$1" dir="$2"
  : > "$dir/titles"
  PB_DIR="$dir" awk '
    { line = $0; sub(/[ \t\r]+$/, "", line); body = $0; sub(/\r$/, "", body) }
    out { if (line == "```") { close(file); out = 0 } else print body >> file; next }
    skip { if (line == "```") skip = 0; next }
    line ~ /^```(sh|python) title="PromQL: .*"$/ {
      t = line; sub(/^```(sh|python) title="/, "", t); sub(/"$/, "", t)
      n++; print t >> (ENVIRON["PB_DIR"] "/titles"); pending = n; skip = 1; next
    }
    line ~ /^```(sh|python) / { pending = 0; skip = 1; next }
    line == "```text title=\"Вывод\"" {
      if (pending) { file = ENVIRON["PB_DIR"] "/exp." pending; printf "" > file; pending = 0; out = 1 } else skip = 1
      next
    }
    line ~ /^```/ { pending = 0; skip = 1 }
  ' "$page"
}

cmd_verify() {
  [ $# -eq 1 ] && [ -n "$1" ] || usage
  local page="$1" dir n=0 title rc=0
  [ -f "$page" ] || { echo "page not found: $page" >&2; exit 1; }
  require_box || exit 1
  dir="$(mktemp -d)"
  trap 'rm -rf -- "$dir"' EXIT
  split_promql "$page" "$dir"
  while IFS= read -r title; do
    n=$((n + 1))
    if [ ! -f "$dir/exp.$n" ]; then
      echo "FAIL $title"; echo "  нет блока «Вывод» после блока"; rc=1; continue
    fi
    if ! run_block "$page" "$title" >"$dir/act.$n" 2>"$dir/err.$n"; then
      echo "FAIL $title"; echo "  блок завершился с ошибкой:"; sed 's/^/  /' "$dir/err.$n"; rc=1; continue
    fi
    if diff -u "$dir/exp.$n" "$dir/act.$n" >"$dir/diff.$n"; then
      echo "ok   $title"
    else
      echo "FAIL $title"; cat "$dir/diff.$n"; rc=1
    fi
  done <"$dir/titles"
  if [ "$n" -eq 0 ]; then echo "no PromQL: blocks in $page" >&2; exit 1; fi
  exit "$rc"
}

cmd_shell() {
  require_box || exit 1
  exec docker compose -p obs-lab -f "$compose_file" exec box bash
}

[ $# -ge 1 ] || usage
sub="$1"; shift
case "$sub" in
  up) cmd_up ;;
  down) cmd_down ;;
  block) cmd_block "$@" ;;
  verify) cmd_verify "$@" ;;
  shell) cmd_shell ;;
  *) usage ;;
esac
