from dataclasses import dataclass

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, Summary

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


@dataclass(frozen=True)
class Metrics:
    registry: CollectorRegistry
    requests: Counter
    duration: Histogram
    in_flight: Gauge
    bank_call: Summary


def build_metrics(registry: CollectorRegistry) -> Metrics:
    return Metrics(
        registry=registry,
        requests=Counter(
            "http_requests_total",
            "HTTP requests by method, route and status.",
            ["method", "route", "status"],
            registry=registry,
        ),
        duration=Histogram(
            "http_request_duration_seconds",
            "HTTP request duration.",
            ["method", "route"],
            buckets=BUCKETS,
            registry=registry,
        ),
        in_flight=Gauge(
            "http_requests_in_flight",
            "HTTP requests being handled now.",
            registry=registry,
            multiprocess_mode="livesum",
        ),
        bank_call=Summary(
            "bank_call_duration_seconds",
            "Duration of the call to the bank.",
            ["outcome"],
            registry=registry,
        ),
    )
