"""Traces da aplicação, exportados por OTLP/HTTP para o OpenTelemetry Collector.

Política de conteúdo (ADR 0005): o ambiente decide, num ponto só (`config.CAPTURE_CONTENT`), se pergunta,
mensagens enviadas ao modelo e resposta vão para o trace. Em production, nada. Em development, sim, e
sempre redigido aqui antes de sair do processo. O Collector redige de novo, como última barreira.
"""

import json
import re

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span

from . import config

CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")
LABELED_SALARY = re.compile(r"(?i)(sal.{1,6}rio|salary)(\W{0,4})R?\$?\s?[\d.]+,\d{2}")


def setup() -> None:
    resource = Resource.create({"service.name": config.OTEL_SERVICE_NAME,
                                "deployment.environment.name": config.APP_ENV})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=f"{config.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
    trace.set_tracer_provider(provider)


tracer = trace.get_tracer("assistant")


def redact(text: str) -> str:
    """Tira CPF e salário rotulado do texto. Mesmas regras do Collector (otel/collector.yaml)."""
    return LABELED_SALARY.sub(r"\1\2[SALARIO REDIGIDO]", CPF.sub("[CPF REDIGIDO]", text))


def capture(span: Span, key: str, value: object) -> None:
    """Grava conteúdo no span só quando o ambiente permite, sempre redigido."""
    if not config.CAPTURE_CONTENT:
        return
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    span.set_attribute(key, redact(text))
