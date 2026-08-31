"""The only place in the repo that talks to Anthropic.

Every call goes through the content-addressed cache. Every call records
model_name, prompt_version and response.usage onto its audit record.

API-surface rules, enforced by construction:
  * model pinned to config/pricing.yaml:model_id (claude-opus-5)
  * adaptive thinking; effort via output_config
  * structured output via output_config.format -- never by parsing prose
  * NO assistant prefill (returns 400 on current models)
  * NO temperature / top_p / top_k (removed; return 400 on current models)
  * stop_reason == "refusal" is checked BEFORE touching response.content
"""

from __future__ import annotations

import time
from typing import Any, Mapping

from src.core.config import load_yaml
from src.llm import cache
from src.llm.cache import CachedResponse, CacheMiss, Mode

_PRICING = load_yaml("pricing.yaml")
MODEL_ID: str = _PRICING["model_id"]
PROMPT_VERSION: str = _PRICING["prompt_version"]


class LLMRefusal(RuntimeError):
    """stop_reason == 'refusal'. HTTP 200 with empty content -- never an exception
    from the SDK, so it must be checked explicitly or it reads as an empty answer."""


def usd_to_paise(usd: float) -> int:
    return int(round(usd * float(_PRICING["usd_inr_rate"]["value"]) * 100))


def cost_paise(usage: Mapping[str, int]) -> int:
    """Asserted, not estimated. Reads recorded response.usage."""
    inp = int(usage.get("input_tokens", 0)) + int(usage.get("cache_read_input_tokens", 0))
    out = int(usage.get("output_tokens", 0))
    usd = (inp / 1e6) * float(_PRICING["input_usd_per_mtok"]) \
        + (out / 1e6) * float(_PRICING["output_usd_per_mtok"])
    return usd_to_paise(usd)


def complete_structured(
    *,
    rendered_prompt: str,
    schema: Mapping[str, Any],
    system: str = "",
    prompt_version: str = PROMPT_VERSION,
    max_retries: int = 3,
) -> CachedResponse:
    """Return a schema-validated structured response, from cache or from the API."""
    key = cache.cache_key(MODEL_ID, prompt_version, rendered_prompt, schema)
    hit = cache.get(key)
    mode = Mode.current()

    if hit is not None:
        return hit
    if mode == Mode.REPLAY:
        raise CacheMiss(
            f"cache miss {key[:12]}... in RECOVERY_LLM=replay.\n"
            f"Run `make refresh-cache` (RECOVERY_LLM=record) and COMMIT the new entry. "
            f"Replay mode never calls the API: a silent live call would make this run "
            f"irreproducible."
        )

    resp = _call_api(rendered_prompt, schema, system, max_retries, prompt_version)
    if mode == Mode.RECORD:
        cache.put(resp)
    return resp


def _call_api(
    rendered_prompt: str,
    schema: Mapping[str, Any],
    system: str,
    max_retries: int,
    prompt_version: str = PROMPT_VERSION,
) -> CachedResponse:
    """`prompt_version` is threaded in rather than read from the module default.

    It used to be read from the default here while `complete_structured` computed its
    LOOKUP key from the caller's argument, so recording under any non-default version
    stored the entry under a key replay would never ask for -- and replay is fatal on
    a miss, so the next run died and the cache looked corrupt rather than mis-keyed.
    """
    import anthropic  # imported lazily so replay mode needs no credentials

    client = anthropic.Anthropic()
    last: Exception | None = None
    for attempt in range(max_retries):
        try:
            msg = client.messages.create(
                model=MODEL_ID,
                max_tokens=4096,
                system=system or anthropic.NOT_GIVEN,
                thinking={"type": "adaptive"},
                output_config={"effort": "high", "format": {"type": "json_schema", "schema": dict(schema)}},
                messages=[{"role": "user", "content": rendered_prompt}],
            )
            # Refusal check BEFORE touching .content -- HTTP 200, content empty.
            if getattr(msg, "stop_reason", None) == "refusal":
                cat = getattr(getattr(msg, "stop_details", None), "category", None)
                raise LLMRefusal(f"model refused (category={cat})")

            payload = _extract_json(msg)
            return CachedResponse(
                key=cache.cache_key(MODEL_ID, prompt_version, rendered_prompt, schema),
                model_name=MODEL_ID,
                prompt_version=prompt_version,
                content=payload,
                usage={
                    "input_tokens": msg.usage.input_tokens,
                    "output_tokens": msg.usage.output_tokens,
                    "cache_read_input_tokens": getattr(msg.usage, "cache_read_input_tokens", 0) or 0,
                },
                stop_reason=str(msg.stop_reason),
            )
        except LLMRefusal:
            raise
        except Exception as exc:  # 429, timeout, transient 5xx
            last = exc
            time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"LLM call failed after {max_retries} attempts: {last}")


def _extract_json(msg: Any) -> Any:
    import json
    for block in msg.content:
        if getattr(block, "type", None) == "text":
            return json.loads(block.text)
    raise ValueError("no text block in response")
