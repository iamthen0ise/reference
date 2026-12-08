#!/usr/bin/env bash
# extract_block PAGE TITLE: общий извлекатель блоков sh/python для linux-box.sh и obs-box.sh.

# Печатает в stdout язык блока (sh или python), затем тело. Код 1, если блока нет или он не один.
# Блок — ограждение с sh или python и title="<title>". Заголовок идёт через ENVIRON
# (awk -v разворачивает обратные слэши). Для сравнения с ограждениями концевые пробелы и \r
# отбрасываются, так что страница с CRLF находится; строки тела печатаются без \r.
extract_block() {
  local page="$1" title="$2" n
  [ -f "$page" ] || { echo "page not found: $page" >&2; return 1; }
  n="$(LB_T="title=\"$title\"" awk '
    { line = $0; sub(/[ \t\r]+$/, "", line) }
    line == "```sh " ENVIRON["LB_T"] || line == "```python " ENVIRON["LB_T"] { c++ }
    END { print c + 0 }' "$page")"
  if [ "$n" -eq 0 ]; then echo "block not found: $title" >&2; return 1; fi
  if [ "$n" -gt 1 ]; then echo "block not unique: $title" >&2; return 1; fi
  LB_T="title=\"$title\"" awk '
    { line = $0; sub(/[ \t\r]+$/, "", line); body = $0; sub(/\r$/, "", body) }
    !on && line == "```sh " ENVIRON["LB_T"] { on = 1; print "sh"; next }
    !on && line == "```python " ENVIRON["LB_T"] { on = 1; print "python"; next }
    on && line == "```" { exit }
    on { print body }
  ' "$page"
}
