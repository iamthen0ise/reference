"""promql-eval: значение PromQL на синтетических рядах через `promtool test rules` (способ PROMTOOL_PRINT).

promtool печатает результат в stderr (`got:`), а пустой результат при `exp_samples: []` проходит молча,
поэтому ожидание всегда непустое и заведомо неверное: пустой результат тогда печатается как `got: nil`.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from obsbox.promq import DEFAULT_ROUND, EMPTY, format_labels, format_value

PROMTOOL = os.environ.get("PROMTOOL", "promtool")
TIMEOUT_S = 60
DURATION = re.compile(r"(\d+(ms|s|m|h|d|w|y))+")
SENTINEL_LABELS = 'obsbox_sentinel{s="1"}'
SENTINEL_VALUE = -12345
_LABELS = r'\{(?:[^{}"]|"(?:[^"\\]|\\.)*")*\}'
_SAMPLE = re.compile(rf"({_LABELS})\s+(\{{\{{.*?\}}\}}|[^\s,]+)")
_SERIES = re.compile(r'([^\s{]+(?:\{(?:[^{}"]|"(?:[^"\\]|\\.)*")*\})?)\s+(\S.*)')
_LABEL_PAIR = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)="((?:[^"\\]|\\.)*)"')


def duration(text: str) -> str:
    if not DURATION.fullmatch(text):
        raise argparse.ArgumentTypeError(f"не длительность PromQL: {text!r}")
    return text


def build_test_file(series: list[str], expr: str, at: str, interval: str) -> str:
    # JSON — подмножество YAML: строки экранируются json.dumps, пользовательский ввод не ломает структуру файла.
    doc = {
        "rule_files": ["r.yml"],
        "evaluation_interval": interval,
        "tests": [
            {
                "interval": interval,
                "input_series": [
                    {"series": m.group(1), "values": m.group(2).strip()}
                    for m in (_SERIES.fullmatch(item) for item in series)
                    if m
                ],
                "promql_expr_test": [
                    {
                        "expr": expr,
                        "eval_time": at,
                        "exp_samples": [{"labels": SENTINEL_LABELS, "value": SENTINEL_VALUE}],
                    }
                ],
            }
        ],
    }
    return json.dumps(doc, ensure_ascii=False)


def parse_got(stderr: str, ndigits: int) -> list[str] | None:
    """Строки результата из блока `got:`; None — блока нет (ошибка promtool)."""
    for line in stderr.splitlines():
        stripped = line.strip()
        if not stripped.startswith("got:"):
            continue
        body = stripped.removeprefix("got:").strip()
        if body == "nil":
            return [EMPTY]
        lines = []
        for labels_text, value in _SAMPLE.findall(body):
            labels = dict(_LABEL_PAIR.findall(labels_text))
            shown = value if value.startswith("{{") else format_value(value, ndigits)
            lines.append(f"{format_labels(labels)} {shown}")
        return sorted(lines) or [body]
    return None


def evaluate(series: list[str], expr: str, at: str, interval: str, ndigits: int) -> list[str]:
    for item in series:
        if not _SERIES.fullmatch(item):
            raise ValueError(f"ряд должен быть вида 'метрика{{метки}} нотация': {item!r}")
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        (directory / "r.yml").write_text("groups: []\n")
        (directory / "t.yml").write_text(build_test_file(series, expr, at, interval))
        proc = subprocess.run(  # noqa: S603
            [PROMTOOL, "test", "rules", str(directory / "t.yml")],
            capture_output=True, text=True, timeout=TIMEOUT_S, check=False,
        )
    lines = parse_got(proc.stderr, ndigits)
    if lines is None:
        raise RuntimeError((proc.stderr or proc.stdout).strip() or f"promtool: код {proc.returncode}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="promql-eval")
    parser.add_argument("--series", action="append", required=True)
    parser.add_argument("--expr", required=True)
    parser.add_argument("--at", type=duration, required=True)
    parser.add_argument("--interval", type=duration, default="1m")
    parser.add_argument("--round", type=int, default=DEFAULT_ROUND, dest="ndigits")
    args = parser.parse_args(argv)
    try:
        lines = evaluate(args.series, args.expr, args.at, args.interval, args.ndigits)
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"promql-eval: {exc}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


def cli() -> None:
    sys.exit(main())
