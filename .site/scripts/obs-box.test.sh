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

cat > "$tmp/stale.md" <<MD
# page
${fence}sh title="PromQL: stale"
echo "{a=\"1\"} 2"
${fence}

${fence}text title="Другое"
не вывод
${fence}

${fence}text title="Вывод"
{a="1"} 2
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

out="$(bash "$script" verify "$tmp/stale.md" 2>&1)"; rc=$?
if [ "$rc" -eq 1 ]; then ok "verify: чужой «Вывод» не привязывается -> 1"; else bad "verify stale: rc=$rc"; fi
case "$out" in *"нет блока «Вывод»"*) ok "verify: нет блока «Вывод» после промежуточного блока" ;; *) bad "verify stale: $out" ;; esac

# smoke: ровно шесть ожидаемых job с up == 1. Первый скрейп ждём до 60 с.
expected="cadvisor loadgen payments payments-multi payments-multi-broken prometheus"
got=""
for _ in $(seq 1 30); do
  got="$(docker compose -p obs-lab -f "$here/../../Labs/obs-lab/compose.yaml" exec -T box \
    q 'count by (job) (up == 1)' 2>&1 | sed -n 's/.*job="\([^"]*\)".*/\1/p' | sort | tr '\n' ' ')"
  got="${got% }"
  [ "$got" = "$expected" ] && break
  sleep 2
done
if [ "$got" = "$expected" ]; then ok "smoke: up == 1 у всех целей ($got)"; else bad "smoke: ожидали [$expected], up == 1 у [$got]"; fi

# verify по страницам блока 1 из vault (нужен поднятый стенд). Страницы без блоков `PromQL:` пропускаем:
# verify по дизайну отвечает на них кодом 1, а у «Типы метрик Prometheus» синтетических блоков нет.
root="$here/../.."
for page in "$root"/Бэкенд/Observability/*.md; do
  grep -Eq '^```(sh|python) title="PromQL: .*"[[:space:]]*$' "$page" || continue
  name="$(basename "$page" .md)"
  if bash "$script" verify "$page" >"$tmp/verify.log" 2>&1; then ok "verify страницы: $name"; else cat "$tmp/verify.log"; bad "verify страницы: $name"; fi
done

exit "$fail"
