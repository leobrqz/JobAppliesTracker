"""Optional, privacy-preserving observability for the FastAPI app.

Call :func:`instrument` once from ``app.main`` (for example right after the
routers are registered)::

    from app.ai.observability import instrument
    instrument(app)

By default it does nothing at all. It only activates when observability is
explicitly enabled, and even then it emits **only aggregated usage data**:

* request count per route template and status code,
* request latency histogram per route template and status code,
* one sanitized server span per request (method, route template, status,
  duration and, on errors, the exception class name).

It never records request bodies, query strings, headers, cookies, prompts,
secrets, IP addresses or any personal data. Route paths are reduced to their
FastAPI template (``/jobs/{id}``); unmatched paths are labelled
``/{unmatched}`` so identifiers never leave the process.

Enabling
--------
Set any of these environment variables (a ``backend/.env`` entry also works):

* ``JAT_OBSERVABILITY=1``                 force-enable local console metrics,
* ``LOGFIRE_TOKEN=...``                   enable Logfire (requires ``logfire``),
* ``OTEL_EXPORTER_OTLP_ENDPOINT=...``     enable OTLP export (requires
  ``opentelemetry-exporter-otlp-proto-grpc``).

Optional dependencies are imported lazily and never at module import time, so
the application keeps running when they are absent (instrumentation degrades
to a local in-process counter).
"""
from __future__ import annotations

import os
import time
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values

__all__ = ["instrument"]

# Only aggregate, non-sensitive attribute keys are ever attached to telemetry.
_METHOD = "http.method"
_ROUTE = "http.route"
_STATUS = "http.status_code"
_DURATION = "http.server.duration_ms"
_ERROR_TYPE = "error.type"
_SPAN_NAME = "http.server.request"

_ENABLED_VALUES = {"1", "true", "yes", "on", "enable", "enabled"}
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_OBSERVABILITY_ENV = {
    "JAT_OBSERVABILITY",
    "JAT_OBSERVABILITY_SERVICE",
    "LOGFIRE_TOKEN",
    "OTEL_EXPORTER_OTLP_ENDPOINT",
}


@lru_cache(maxsize=1)
def _dotenv() -> dict[str, str | None]:
    """Read the backend's local settings without exporting them or logging them."""
    values = dotenv_values(_ENV_FILE)
    return {name: values.get(name) for name in _OBSERVABILITY_ENV}


def _env(name: str, default: str = "") -> str:
    """Environment overrides backend/.env while preserving blank overrides."""
    if name in os.environ:
        return os.environ[name]
    value = _dotenv().get(name)
    return value if isinstance(value, str) else default


def _enabled() -> bool:
    """Return True only when observability was explicitly enabled."""
    if _env("JAT_OBSERVABILITY").strip().lower() in _ENABLED_VALUES:
        return True
    if _env("LOGFIRE_TOKEN").strip():
        return True
    if _env("OTEL_EXPORTER_OTLP_ENDPOINT").strip():
        return True
    return False


def _route_template(request) -> str:
    """A stable, non-sensitive route label for a request.

    FastAPI stores the resolved route template on the scope. When that is
    unavailable (for example a 404) no part of the requested path is exported:
    arbitrary paths can contain names, tokens or other personal data.
    """
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return str(path) if path else "/{unmatched}"


def _configure_logfire() -> bool:
    """Configure Logfire; the middleware below emits only allow-listed fields."""
    try:
        import logfire  # noqa: F401  (lazy import)
    except ImportError:
        return False
    try:
        token = _env("LOGFIRE_TOKEN").strip()
        if token:
            # Logfire reads this standard variable; don't print or attach it to spans.
            os.environ.setdefault("LOGFIRE_TOKEN", token)
        logfire.configure(
            send_to_logfire="if-token-present",
            service_name=_env("JAT_OBSERVABILITY_SERVICE", "jobappliestracker"),
        )
        return True
    except Exception:  # noqa: BLE001 - observability must never break the app
        return False


def _build_meter():
    """Build OpenTelemetry metric instruments, or return None when unavailable."""
    try:
        from opentelemetry import metrics
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import (
            ConsoleMetricExporter,
            PeriodicExportingMetricReader,
        )
    except ImportError:
        return None, None, None

    readers = []
    endpoint = _env("OTEL_EXPORTER_OTLP_ENDPOINT").strip()
    if endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import (
                OTLPMetricExporter,
            )

            readers.append(
                PeriodicExportingMetricReader(
                    OTLPMetricExporter(
                        endpoint=endpoint,
                        insecure=endpoint.lower().startswith("http://"),
                    )
                )
            )
        except Exception:  # noqa: BLE001 - exporter setup must not affect startup
            pass
    if not readers:
        # Local console output is the only fallback and is explicitly opt-in.
        try:
            readers.append(PeriodicExportingMetricReader(ConsoleMetricExporter()))
        except Exception:  # noqa: BLE001
            return None, None, None

    try:
        provider = MeterProvider(metric_readers=readers)
        metrics.set_meter_provider(provider)
    except Exception:  # noqa: BLE001 - fall back to the global provider
        provider = None

    meter = metrics.get_meter("jobappliestracker")
    counter = meter.create_counter(
        "http.server.requests",
        description="Aggregated HTTP request count by route and status. No PII is recorded.",
    )
    histogram = meter.create_histogram(
        "http.server.duration",
        unit="ms",
        description="Aggregated request latency in milliseconds by route and status.",
    )
    return meter, counter, histogram


def _build_tracer(logfire_ready: bool):
    """Return a tracer for sanitized spans, or ``None`` when no SDK exists."""
    try:
        from opentelemetry import trace
    except ImportError:
        return None

    if logfire_ready:
        # Logfire has already configured the global tracer provider.
        return trace.get_tracer("jobappliestracker")

    endpoint = _env("OTEL_EXPORTER_OTLP_ENDPOINT").strip()
    if not endpoint:
        return None
    try:
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    except ImportError:
        return None

    try:
        provider = TracerProvider()
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(
                endpoint=endpoint,
                insecure=endpoint.lower().startswith("http://"),
            ))
        )
        trace.set_tracer_provider(provider)
        return trace.get_tracer("jobappliestracker")
    except Exception:  # noqa: BLE001 - never break the app for telemetry
        return None


def instrument(app) -> None:
    """Attach sanitized, aggregated observability middleware when enabled.

    Safe to call unconditionally from ``app.main``: a no-op unless explicitly
    enabled. Calling it twice only installs middleware once. Returns ``None``.
    """
    if not _enabled():
        return None
    if getattr(app, "_jat_observability_installed", False):
        return None
    app._jat_observability_installed = True

    logfire_ready = _configure_logfire()
    try:
        _meter, counter, histogram = _build_meter()
    except Exception:  # noqa: BLE001 - observability must never break startup
        _meter, counter, histogram = None, None, None
    tracer = _build_tracer(logfire_ready)

    # Local fallback aggregation so the feature still works with no OTEL SDK.
    local_counts: dict[tuple[str, str, int], int] = {}

    def record(route: str, method: str, status: int, duration_ms: float) -> None:
        attrs = {_METHOD: method, _ROUTE: route, _STATUS: status}
        if counter is not None and histogram is not None:
            try:
                counter.add(1, attrs)
                histogram.record(duration_ms, attrs)
                return
            except Exception:  # noqa: BLE001 - never break request handling
                pass
        key = (route, method, status)
        local_counts[key] = local_counts.get(key, 0) + 1

    @app.middleware("http")
    async def _observe(request, call_next):
        start = time.perf_counter()
        span = None
        if tracer is not None:
            try:
                span = tracer.start_span(
                    _SPAN_NAME,
                    attributes={_METHOD: request.method},
                )
            except Exception:  # noqa: BLE001
                span = None
        try:
            response = await call_next(request)
        except Exception as error:
            route = _route_template(request)
            duration_ms = (time.perf_counter() - start) * 1000
            record(route, request.method, 500, duration_ms)
            if span is not None:
                try:
                    span.set_attribute(_ROUTE, route)
                    span.set_attribute(_STATUS, 500)
                    span.set_attribute(_DURATION, round(duration_ms, 3))
                    # Exception messages can contain PII; export only the class.
                    span.set_attribute(_ERROR_TYPE, type(error).__name__)
                except Exception:  # noqa: BLE001 - a telemetry failure must not mask app errors
                    pass
                finally:
                    try:
                        span.end()
                    except Exception:  # noqa: BLE001
                        pass
            raise
        route = _route_template(request)
        duration_ms = (time.perf_counter() - start) * 1000
        record(route, request.method, response.status_code, duration_ms)
        if span is not None:
            try:
                span.set_attribute(_ROUTE, route)
                span.set_attribute(_STATUS, response.status_code)
                span.set_attribute(_DURATION, round(duration_ms, 3))
            except Exception:  # noqa: BLE001 - telemetry must never affect the response
                pass
            finally:
                try:
                    span.end()
                except Exception:  # noqa: BLE001
                    pass
        return response

    return None
