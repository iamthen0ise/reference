import json

import httpx
import pytest

from obsbox import promq


def _vector(*series: tuple[dict, str]) -> dict:
    return {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [{"metric": m, "value": [1.0, v]} for m, v in series],
        },
    }


def test_q_formats_sorted_labels_and_rounds() -> None:
    payload = _vector(
        ({"job": "b", "code": "200"}, "0.3333333333"),
        ({"job": "a", "code": "500"}, "2"),
    )
    assert promq.render(payload, 3) == [
        '{code="200", job="b"} 0.333',
        '{code="500", job="a"} 2',
    ]


def test_q_empty_prints_placeholder() -> None:
    assert promq.render(_vector(), 3) == ["(пусто)"]


def test_q_scalar_result() -> None:
    payload = {"status": "success", "data": {"resultType": "scalar", "result": [1.0, "0.5"]}}
    assert promq.render(payload, 3) == ["{} 0.5"]


def test_q_fetch_sends_query_and_reports_api_error(capsys) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["query"])
        return httpx.Response(400, json={"status": "error", "error": "parse error"})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://prom")
    assert promq.run(["up{job=\"x\"}"], client) == 1
    assert seen == ['up{job="x"}']
    assert "parse error" in capsys.readouterr().err


def test_q_run_prints(capsys) -> None:
    body = json.dumps(_vector(({"job": "a"}, "1")))
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text=body)),
        base_url="http://prom",
    )
    assert promq.run(["up", "--round", "1"], client) == 0
    assert capsys.readouterr().out == '{job="a"} 1\n'


@pytest.mark.parametrize("raw", ["NaN", "+Inf", "-Inf"])
def test_q_non_finite_values_keep_prometheus_spelling(raw: str) -> None:
    assert promq.format_value(raw, 3) == raw


def test_q_matrix_result_is_unsupported(capsys) -> None:
    body = json.dumps({"status": "success", "data": {"resultType": "matrix", "result": []}})
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text=body)),
        base_url="http://prom",
    )
    assert promq.run(["up[5m]"], client) == 1
    assert "unsupported resultType: matrix" in capsys.readouterr().err
