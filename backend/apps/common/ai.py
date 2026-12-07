import contextlib

import jsonschema
from anthropic import AnthropicBedrock
from django.conf import settings
from langfuse import Langfuse, propagate_attributes

# Nome fisso del tool forzato usato per ottenere JSON strutturato: Bedrock
# non supporta il parametro nativo `output_config.format` (json_schema)
# dell'API Anthropic diretta — 400 "output_config.format: Extra inputs are
# not permitted", verificato in produzione — quindi lo strutturiamo con la
# tecnica classica del tool-use forzato, supportata in modo identico.
_OUTPUT_TOOL_NAME = "output"

# A differenza dell'output strutturato nativo, il tool-use forzato non
# garantisce la conformità allo schema (osservato in produzione: il modello
# ha incapsulato l'oggetto in una chiave spuria come "jsonPayload", o
# aggiunto campi fantasma). Si valida quindi esplicitamente la risposta e si
# ritenta un numero limitato di volte prima di arrendersi.
_MAX_ATTEMPTS = 3


# Prezzi Bedrock on-demand in $ per milione di token (listino AWS del
# 2026-12-03): input, output, lettura cache, scrittura cache 5 min. I profili
# geografici ("eu.", "us.") costano il 10% in più del "global.". Servono solo
# a mandare il costo a Langfuse (Sprint 89), che non conosce gli id Bedrock;
# un modello assente dalla tabella arriva con i soli token.
_BEDROCK_PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-haiku-4-5": (1.00, 5.00, 0.10, 1.25),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-sonnet-5": (2.00, 10.00, 0.20, 2.50),
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-opus-5": (5.00, 25.00, 0.50, 6.25),
}

_langfuse = None


def _langfuse_client():
    # Creato alla prima chiamata, mai all'import: i processi di gunicorn e
    # Celery sono figli di un fork e i thread di invio dell'SDK non lo superano.
    global _langfuse
    if _langfuse is None:
        _langfuse = Langfuse()
    return _langfuse


def _cost_details(model, tokens):
    key = next((k for k in sorted(_BEDROCK_PRICES, key=len, reverse=True) if k in model), None)
    if key is None:
        return None
    factor = 1.0 if model.startswith("global.") else 1.1
    price_in, price_out, price_read, price_write = (p * factor / 1_000_000 for p in _BEDROCK_PRICES[key])
    cost = {
        "input": tokens["input"] * price_in,
        "output": tokens["output"] * price_out,
        "cache_read_input_tokens": tokens["cache_read"] * price_read,
        "cache_creation_input_tokens": tokens["cache_write"] * price_write,
    }
    cost["total"] = sum(cost.values())
    return cost


def _observation(**kwargs):
    if not settings.LANGFUSE_ENABLED:
        return contextlib.nullcontext()
    return _langfuse_client().start_as_current_observation(**kwargs)


# Usati anche dall'agente delle candidature (Sprint 91), che ha un suo ciclo
# a strumenti e non passa da `call_claude_structured`.
def bedrock_client():
    return AnthropicBedrock(aws_region=settings.AWS_BEDROCK_REGION)


def observation(**kwargs):
    return _observation(**kwargs)


def cost_details(model, tokens):
    return _cost_details(model, tokens)


def trace_attributes(name, user_id):
    if not settings.LANGFUSE_ENABLED:
        return contextlib.nullcontext()
    return propagate_attributes(user_id=str(user_id) if user_id else None, trace_name=name)


class StructuredOutputError(Exception):
    """Il modello non ha rispettato lo schema richiesto nemmeno dopo i retry."""


def call_claude_structured(
    model, system, user_content, schema, max_tokens, effort=None, usage=None, name="claude", user_id=None
):
    """Chiama Claude via Bedrock e restituisce l'output validato contro
    `schema` (dict), forzando la chiamata al tool `_OUTPUT_TOOL_NAME` invece
    di usare l'output strutturato nativo (vedi sopra).

    `system` può essere una stringa o una lista di blocchi (per la cache del
    prompt, Sprint 87). Se `usage` è una lista, vi si aggiunge un dict con i
    token di ogni chiamata (anche dei tentativi falliti) per il RunLog.
    `name` (funzione dell'app) e `user_id` finiscono su Langfuse: una
    trace per chiamata, con una generation per ogni tentativo (Sprint 89)."""
    with _observation(name=name, as_type="span", input=user_content, metadata={"model": model}) as span:
        if span is None:
            return _call_with_retries(model, system, user_content, schema, max_tokens, effort, usage, name)
        with propagate_attributes(user_id=str(user_id) if user_id else None, trace_name=name):
            try:
                result = _call_with_retries(model, system, user_content, schema, max_tokens, effort, usage, name)
            except Exception as exc:
                span.update(level="ERROR", status_message=str(exc)[:1000])
                raise
            span.update(output=result)
            return result


def _call_with_retries(model, system, user_content, schema, max_tokens, effort, usage, name):
    client = AnthropicBedrock(aws_region=settings.AWS_BEDROCK_REGION)
    extra = {"output_config": {"effort": effort}} if effort else {}
    last_error = None

    for attempt in range(1, _MAX_ATTEMPTS + 1):
        with _observation(
            name=f"{name} · tentativo {attempt}",
            as_type="generation",
            model=model,
            input={"system": system, "messages": [{"role": "user", "content": user_content}]},
            model_parameters={"max_tokens": max_tokens, "effort": effort or "default"},
            metadata={"attempt": attempt},
        ) as generation:
            try:
                response = _create_message(client, model, system, user_content, schema, max_tokens, extra)
            except Exception as exc:
                if generation is not None:
                    generation.update(level="ERROR", status_message=str(exc)[:1000])
                raise
            u = response.usage
            tokens = {
                "input": u.input_tokens or 0,
                "output": u.output_tokens or 0,
                "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
                "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0,
            }
            if usage is not None:
                usage.append(tokens)
            block = next(b for b in response.content if b.type == "tool_use")
            try:
                jsonschema.validate(block.input, schema)
                error = None
            except jsonschema.ValidationError as exc:
                error = exc
            if generation is not None:
                generation.update(
                    output=block.input,
                    usage_details={
                        "input": tokens["input"],
                        "output": tokens["output"],
                        "cache_read_input_tokens": tokens["cache_read"],
                        "cache_creation_input_tokens": tokens["cache_write"],
                    },
                    cost_details=_cost_details(model, tokens),
                    level="WARNING" if error else "DEFAULT",
                    status_message=f"Output non conforme allo schema: {error.message}"[:1000] if error else None,
                )
            if error is None:
                return block.input
            last_error = error

    raise StructuredOutputError(
        f"Output non conforme allo schema dopo {_MAX_ATTEMPTS} tentativi: {last_error}"
    )


def _create_message(client, model, system, user_content, schema, max_tokens, extra):
    return client.messages.create(
        model=model,
        max_tokens=max_tokens,
        thinking={"type": "disabled"},
        system=system,
        messages=[{"role": "user", "content": user_content}],
        **extra,
        tools=[
            {
                "name": _OUTPUT_TOOL_NAME,
                "description": (
                    "Restituisci il risultato chiamando questo tool una sola "
                    "volta, con i campi richiesti impostati direttamente come "
                    "argomenti di primo livello dell'input del tool — senza "
                    "nessuna chiave contenitore aggiuntiva (es. niente "
                    "'jsonPayload' o simili) e senza campi non richiesti."
                ),
                "input_schema": schema,
            }
        ],
        tool_choice={"type": "tool", "name": _OUTPUT_TOOL_NAME},
    )
