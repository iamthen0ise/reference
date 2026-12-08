"""q EXPR [--round N]: instant-запрос к Prometheus стенда и печать строк `{метки} значение`."""

import argparse
import math
import os
import sys

import httpx

EMPTY = "(пусто)"
DEFAULT_ROUND = 3
TIMEOUT_S = 10.0
SUPPORTED_TYPES = ("vector", "scalar", "string")


def format_value(raw: str, ndigits: int) -> str:
    """Округляет число до ndigits знаков и убирает хвостовые нули: 0.3333 -> 0.333, 2.000 -> 2."""
    try:
        number = float(raw)
    except ValueError:
        return raw
    if not math.isfinite(number):
        return raw  # Prometheus печатает NaN, +Inf, -Inf
    text = f"{number:.{ndigits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def format_labels(labels: dict[str, str]) -> str:
    inner = ", ".join(f'{key}="{labels[key]}"' for key in sorted(labels))
    return "{" + inner + "}"


def render(payload: dict, ndigits: int) -> list[str]:
    data = payload["data"]
    result = data["result"]
    if data["resultType"] in ("scalar", "string"):
        return [f"{{}} {format_value(result[1], ndigits)}"]
    lines = sorted(
        f"{format_labels(item['metric'])} {format_value(item['value'][1], ndigits)}"
        for item in result
    )
    return lines or [EMPTY]


def run(argv: list[str], client: httpx.Client) -> int:
    parser = argparse.ArgumentParser(prog="q")
    parser.add_argument("expr")
    parser.add_argument("--round", type=int, default=DEFAULT_ROUND, dest="ndigits")
    args = parser.parse_args(argv)
    try:
        response = client.get("/api/v1/query", params={"query": args.expr})
    except httpx.HTTPError as exc:
        print(f"q: Prometheus недоступен: {exc}", file=sys.stderr)
        return 1
    try:
        payload = response.json()
    except ValueError:
        print(f"q: ответ не JSON (HTTP {response.status_code})", file=sys.stderr)
        return 1
    if payload.get("status") != "success":
        print(f"q: {payload.get('error', response.status_code)}", file=sys.stderr)
        return 1
    result_type = payload.get("data", {}).get("resultType")
    if result_type not in SUPPORTED_TYPES:
        print(f"q: unsupported resultType: {result_type}", file=sys.stderr)
        return 1
    print("\n".join(render(payload, args.ndigits)))
    return 0


def main() -> None:
    base_url = os.environ.get("PROM_URL", "http://prometheus:9090")
    with httpx.Client(base_url=base_url, timeout=TIMEOUT_S) as client:
        sys.exit(run(sys.argv[1:], client))
