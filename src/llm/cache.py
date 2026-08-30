"""Content-addressed LLM response cache.

WHY THIS EXISTS AND WHY IT IS BUILT ON DAY ONE:
sampling parameters (temperature / top_p / top_k) are REMOVED and return HTTP 400
on every current Claude model, and there is no seed parameter. A recorded cache is
therefore the ONLY route to the determinism this project asserts -- byte-identical
demo takes, an eval a judge can reproduce with no API key, and a same-seed
crash-resume equality test.

Key = sha256(model_id, prompt_version, rendered_prompt, tool_schema).
Entries live under fixtures/llm_cache/ and are COMMITTED to the repo.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

CACHE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "llm_cache"


class CacheMiss(RuntimeError):
    """Raised in replay mode. Deliberately fatal: a silent live call would make the
    run irreproducible, which is worse than a red build."""


class Mode:
    REPLAY = "replay"   # DEFAULT. Hard-fails on a miss.
    RECORD = "record"   # Calls the API, writes the entry, commits it.
    LIVE = "live"       # Calls the API, does not persist. `make demo-live`.

    @staticmethod
    def current() -> str:
        return os.environ.get("RECOVERY_LLM", Mode.REPLAY).strip().lower()


def cache_key(
    model_id: str,
    prompt_version: str,
    rendered_prompt: str,
    tool_schema: Mapping[str, Any] | None,
) -> str:
    h = hashlib.sha256()
    for part in (
        model_id,
        prompt_version,
        rendered_prompt,
        json.dumps(tool_schema or {}, sort_keys=True, separators=(",", ":")),
    ):
        h.update(part.encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


@dataclass(frozen=True, slots=True)
class CachedResponse:
    key: str
    model_name: str
    prompt_version: str
    content: Any                      # the parsed structured output
    usage: Mapping[str, int]
    stop_reason: str = "end_turn"
    refusal_category: str | None = None

    @property
    def is_refusal(self) -> bool:
        return self.stop_reason == "refusal"


def _path(key: str) -> Path:
    return CACHE_DIR / f"{key[:2]}" / f"{key}.json"


def get(key: str) -> CachedResponse | None:
    p = _path(key)
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    return CachedResponse(
        key=key,
        model_name=d["model_name"],
        prompt_version=d["prompt_version"],
        content=d["content"],
        usage=d["usage"],
        stop_reason=d.get("stop_reason", "end_turn"),
        refusal_category=d.get("refusal_category"),
    )


def put(resp: CachedResponse) -> Path:
    p = _path(resp.key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(
            {
                "model_name": resp.model_name,
                "prompt_version": resp.prompt_version,
                "content": resp.content,
                "usage": dict(resp.usage),
                "stop_reason": resp.stop_reason,
                "refusal_category": resp.refusal_category,
            },
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return p


def stats() -> dict[str, int]:
    return {"entries": sum(1 for _ in CACHE_DIR.rglob("*.json"))}
