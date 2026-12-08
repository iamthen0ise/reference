#!/usr/bin/env bash
# Проверки .site/scripts/obs-box.sh. Сам поднимает стенд obs-lab (`up`) и в конце гасит его (`down`).
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
script="$here/obs-box.sh"
tmp="$(mktemp -d)"
cleanup() { bash "$script" down >/dev/null 2>&1; rm -rf "$tmp"; }
trap cleanup EXIT

fail=0
ok() { echo "ok   $1"; }
bad() { echo "FAIL $1"; fail=1; }

fence='```'
cat > "$tmp/page.md" <<MD
# page
${fence}sh title="PromQL: ok"
echo "{a=\"1\"} 2"
${fence}

${fence}text title="Вывод"
{a="1"} 2
${fence}

${fence}sh title="PromQL: bad"
echo "{a=\"1\"} 2"
${fence}

${fence}text title="Вывод"
{a="1"} 3
${fence}

${fence}sh title="live"
echo live; exit 3
${fence}

${fence}python title="py"
print("py-out")
${fence}
MD

cat > "$tmp/nopromql.md" <<MD
# page
${fence}sh title="live"
echo live
${fence}
MD

if ! bash "$script" up >"$tmp/up.log" 2>&1; then
  cat "$tmp/up.log"; bad "up"; exit 1
fi
ok "up"

out="$(bash "$script" block "$tmp/page.md" live 2>&1)"; rc=$?
if [ "$rc" -eq 3 ] && [ "$out" = "live" ]; then ok "block sh: вывод и код выхода"; else bad "block sh: rc=$rc out=$out"; fi

out="$(bash "$script" block "$tmp/page.md" py 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ "$out" = "py-out" ]; then ok "block python"; else bad "block python: rc=$rc out=$out"; fi

bash "$script" block "$tmp/page.md" nope >/dev/null 2>&1; rc=$?
if [ "$rc" -eq 1 ]; then ok "block: нет блока -> 1"; else bad "block: нет блока rc=$rc"; fi

out="$(bash "$script" verify "$tmp/page.md" 2>&1)"; rc=$?
if [ "$rc" -eq 1 ]; then ok "verify: код 1 при FAIL"; else bad "verify: rc=$rc"; fi
case "$out" in *"ok   PromQL: ok"*) ok "verify: ok PromQL: ok" ;; *) bad "verify: нет ok: $out" ;; esac
case "$out" in *"FAIL PromQL: bad"*) ok "verify: FAIL PromQL: bad" ;; *) bad "verify: нет FAIL: $out" ;; esac

bash "$script" verify "$tmp/nopromql.md" >/dev/null 2>&1; rc=$?
if [ "$rc" -eq 1 ]; then ok "verify: нет PromQL-блоков -> 1"; else bad "verify без PromQL rc=$rc"; fi

# smoke: все цели Prometheus живы. Первый скрейп ждём до 60 с.
smoke=""
for _ in $(seq 1 30); do
  smoke="$(docker compose -p obs-lab -f "$here/../../Labs/obs-lab/compose.yaml" exec -T box \
    q 'count(up == 0) or vector(0)' 2>&1)"
  case "$smoke" in *" 0") break ;; esac
  sleep 2
done
total="$(docker compose -p obs-lab -f "$here/../../Labs/obs-lab/compose.yaml" exec -T box q 'count(up)' 2>&1)"
case "$smoke" in *" 0") ok "smoke: нет целей с up == 0 ($total)" ;; *) bad "smoke: $smoke / $total" ;; esac

exit "$fail"
