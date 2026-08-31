"""The `src/llm/` contract -- CLAUDE.md hard rules 12 and 13.

Until this file existed, nothing in the repo asserted a single one of those rules,
and two mechanisms actively suggested otherwise:

  * `config/pricing.yaml` line 1 cited `tests/unit/test_cost_accounting.py`, which
    did not exist. It was the only reference to that filename anywhere.
  * `make refresh-cache` runs `pytest tests/unit -k llm`, which selected ZERO tests,
    so the one target whose job is populating the cache could never populate it.

That is the same shape as the two build artifacts this repo has already been bitten
by: a mechanism that looks like it works, is never exercised, and is therefore
evidence of nothing. The rules below are cheap to check and none of them needs an
API key -- the SDK is stubbed, so `_call_api` is exercised without a network call.

What this file still does NOT cover, stated plainly: no test here makes a real API
call, so `fixtures/llm_cache/` stays empty and the recorded-cache path has never run
against Anthropic. `make refresh-cache` now selects tests, but none of them records.
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
import types
from pathlib import Path

import pytest

from src.core.config import load_yaml
from src.llm import cache, client
from src.llm.cache import CachedResponse, CacheMiss, Mode, cache_key

CLIENT_SRC = Path(client.__file__)
SCHEMA = {"type": "object", "properties": {"intent": {"type": "string"}}}


@pytest.fixture(autouse=True)
def _isolated_cache(tmp_path, monkeypatch):
    """`fixtures/llm_cache/` is NOT gitignored -- its entries are meant to be
    committed. A test that wrote there would leave junk in the deliverable."""
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "llm_cache")


def _resp(key: str = "k", **kw) -> CachedResponse:
    base = dict(model_name=client.MODEL_ID, prompt_version=client.PROMPT_VERSION,
                content={"intent": "PROMISE"},
                usage={"input_tokens": 10, "output_tokens": 5})
    return CachedResponse(key=key, **{**base, **kw})


# --------------------------------------------------------------------------- #
# The key: sha256(model_id, prompt_version, rendered_prompt, tool_schema)
# --------------------------------------------------------------------------- #

def test_the_key_is_sha256_of_exactly_the_four_documented_inputs():
    """Spelled out rather than compared to itself. A test that calls `cache_key`
    twice would pass for any hash function, including a broken one."""
    h = hashlib.sha256()
    for part in ("claude-opus-5", "v1", "prompt",
                 json.dumps(SCHEMA, sort_keys=True, separators=(",", ":"))):
        h.update(part.encode("utf-8"))
        h.update(b"\x1f")
    assert cache_key("claude-opus-5", "v1", "prompt", SCHEMA) == h.hexdigest()


@pytest.mark.parametrize("field,changed", [
    ("model", ("other-model", "v1", "prompt", SCHEMA)),
    ("prompt_version", ("claude-opus-5", "v2", "prompt", SCHEMA)),
    ("rendered_prompt", ("claude-opus-5", "v1", "prompt!", SCHEMA)),
    ("tool_schema", ("claude-opus-5", "v1", "prompt", {"type": "string"})),
])
def test_changing_any_one_input_changes_the_key(field, changed):
    """All four are in the key because all four change the answer. A model swap or a
    prompt edit that reused a cached response would be a silently wrong run."""
    base = cache_key("claude-opus-5", "v1", "prompt", SCHEMA)
    assert cache_key(*changed) != base, f"{field} does not affect the key"


def test_the_field_separator_stops_adjacent_inputs_from_colliding():
    """Without the 0x1f separator, ("ab","c") and ("a","bc") hash identically, so a
    model id ending in the prompt version's first character would collide."""
    assert cache_key("ab", "c", "p", None) != cache_key("a", "bc", "p", None)


def test_schema_key_order_does_not_change_the_key():
    """`json.dumps(sort_keys=True)`. Without it the key would depend on dict
    insertion order and the committed cache would miss on a reordered schema."""
    a = cache_key("m", "v1", "p", {"a": 1, "b": 2})
    b = cache_key("m", "v1", "p", {"b": 2, "a": 1})
    assert a == b


def test_no_schema_and_an_empty_schema_are_the_same_key():
    assert cache_key("m", "v1", "p", None) == cache_key("m", "v1", "p", {})


def test_an_entry_round_trips_through_disk_unchanged():
    key = cache_key(client.MODEL_ID, client.PROMPT_VERSION, "p", SCHEMA)
    written = cache.put(_resp(key=key, stop_reason="end_turn"))
    assert written.exists()
    got = cache.get(key)
    assert got == _resp(key=key, stop_reason="end_turn")


def test_a_key_that_was_never_written_reads_as_a_miss_not_an_error():
    assert cache.get("0" * 64) is None


# --------------------------------------------------------------------------- #
# Replay is the default and is fatal on a miss
# --------------------------------------------------------------------------- #

def test_replay_is_the_default_mode(monkeypatch):
    monkeypatch.delenv("RECOVERY_LLM", raising=False)
    assert Mode.current() == Mode.REPLAY


def test_replay_hard_fails_on_a_miss_and_never_calls_the_api(monkeypatch):
    """The rule is not 'replay prefers the cache'. It is that a miss is FATAL: a
    silent live call would make the run irreproducible, which is the one thing the
    cache exists to prevent."""
    monkeypatch.setenv("RECOVERY_LLM", "replay")
    monkeypatch.setattr(client, "_call_api",
                        lambda *a, **k: pytest.fail("replay called the API"))
    with pytest.raises(CacheMiss) as exc:
        client.complete_structured(rendered_prompt="never recorded", schema=SCHEMA)
    assert "make refresh-cache" in str(exc.value), "the error must name the fix"


def test_replay_returns_the_cached_entry_without_calling_the_api(monkeypatch):
    monkeypatch.setenv("RECOVERY_LLM", "replay")
    monkeypatch.setattr(client, "_call_api",
                        lambda *a, **k: pytest.fail("a hit still called the API"))
    key = cache_key(client.MODEL_ID, client.PROMPT_VERSION, "hello", SCHEMA)
    cache.put(_resp(key=key))
    got = client.complete_structured(rendered_prompt="hello", schema=SCHEMA)
    assert got.content == {"intent": "PROMISE"}


@pytest.mark.parametrize("mode,persists", [(Mode.RECORD, True), (Mode.LIVE, False)])
def test_record_persists_the_entry_and_live_does_not(monkeypatch, mode, persists):
    """`make demo-live` must not mutate the committed cache mid-demo."""
    monkeypatch.setenv("RECOVERY_LLM", mode)
    key = cache_key(client.MODEL_ID, client.PROMPT_VERSION, "fresh", SCHEMA)
    monkeypatch.setattr(client, "_call_api", lambda *a, **k: _resp(key=key))
    client.complete_structured(rendered_prompt="fresh", schema=SCHEMA)
    assert (cache.get(key) is not None) is persists


def test_a_recorded_entry_is_stored_under_the_key_replay_will_look_for(monkeypatch):
    """The regression, and it has to drive the REAL `_call_api`.

    `complete_structured` computed its lookup key from the `prompt_version` argument
    while `_call_api` built the STORED key from the module default, so recording under
    any non-default version wrote an entry replay would never ask for -- and replay is
    fatal on a miss, so the next run died and the cache looked corrupt rather than
    mis-keyed.

    The first version of this test stubbed `_call_api` and passed against the broken
    code, because the bug lives inside the function it replaced. It stubs the SDK
    instead, so the real key computation runs; verified to fail when the defect is
    reintroduced.
    """
    msg = types.SimpleNamespace(stop_reason="end_turn", content=[_Block()],
                                usage=_Usage())
    _stub_sdk(monkeypatch, msg)

    monkeypatch.setenv("RECOVERY_LLM", Mode.RECORD)
    client.complete_structured(rendered_prompt="p", schema=SCHEMA, prompt_version="v9")

    # Replay is fatal on a miss, so this raises CacheMiss if the record was mis-keyed.
    monkeypatch.setenv("RECOVERY_LLM", Mode.REPLAY)
    got = client.complete_structured(rendered_prompt="p", schema=SCHEMA,
                                     prompt_version="v9")
    assert got.prompt_version == "v9", "the record must carry the version it used"


# --------------------------------------------------------------------------- #
# The SDK call itself, with anthropic stubbed
# --------------------------------------------------------------------------- #

class _Usage:
    input_tokens = 100
    output_tokens = 20
    cache_read_input_tokens = 5


class _Block:
    type = "text"
    text = '{"intent": "PROMISE"}'


class _ExplodingContent(list):
    def __iter__(self):
        raise AssertionError("response.content was read on a refusal")


def _stub_sdk(monkeypatch, msg, *, calls: list | None = None):
    class Messages:
        def create(self, **kw):
            if calls is not None:
                calls.append(kw)
            if isinstance(msg, Exception):
                raise msg
            return msg

    class Anthropic:
        def __init__(self, *a, **k):
            self.messages = Messages()

    mod = types.ModuleType("anthropic")
    mod.Anthropic = Anthropic
    mod.NOT_GIVEN = object()
    monkeypatch.setitem(sys.modules, "anthropic", mod)


def test_a_refusal_is_raised_before_the_content_is_touched(monkeypatch):
    """A refusal is HTTP 200 with empty content, never an SDK exception, so reading
    `.content` first would surface it as an empty answer rather than a refusal. The
    stub's content raises if it is read at all, which asserts the ORDER and not just
    the outcome."""
    msg = types.SimpleNamespace(stop_reason="refusal", content=_ExplodingContent(),
                                usage=_Usage(),
                                stop_details=types.SimpleNamespace(category="policy"))
    _stub_sdk(monkeypatch, msg)
    with pytest.raises(client.LLMRefusal) as exc:
        client._call_api("p", SCHEMA, "", 3, client.PROMPT_VERSION)
    assert "policy" in str(exc.value)


def test_a_refusal_is_not_retried(monkeypatch):
    """Retrying a refusal spends money to be refused again."""
    calls: list = []
    msg = types.SimpleNamespace(stop_reason="refusal", content=_ExplodingContent(),
                                usage=_Usage(), stop_details=None)
    _stub_sdk(monkeypatch, msg, calls=calls)
    monkeypatch.setattr(client.time, "sleep", lambda s: pytest.fail("slept on refusal"))
    with pytest.raises(client.LLMRefusal):
        client._call_api("p", SCHEMA, "", 3, client.PROMPT_VERSION)
    assert len(calls) == 1


def test_a_transient_failure_retries_to_the_cap_and_then_gives_up(monkeypatch):
    calls: list = []
    _stub_sdk(monkeypatch, RuntimeError("503"), calls=calls)
    monkeypatch.setattr(client.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="failed after 3 attempts"):
        client._call_api("p", SCHEMA, "", 3, client.PROMPT_VERSION)
    assert len(calls) == 3


def test_a_successful_call_records_the_model_version_and_usage(monkeypatch):
    """CLAUDE.md rule 13: model_name, prompt_version and response.usage go onto every
    LLM-derived audit record. If they are not on the response they cannot be."""
    msg = types.SimpleNamespace(stop_reason="end_turn", content=[_Block()],
                                usage=_Usage())
    _stub_sdk(monkeypatch, msg)
    got = client._call_api("p", SCHEMA, "", 3, client.PROMPT_VERSION)
    assert got.model_name == client.MODEL_ID
    assert got.prompt_version == client.PROMPT_VERSION
    assert got.usage == {"input_tokens": 100, "output_tokens": 20,
                         "cache_read_input_tokens": 5}
    assert got.content == {"intent": "PROMISE"}


def test_the_call_sends_no_sampling_parameter_and_no_assistant_prefill():
    """AST over the real call site, not a grep and not a mock assertion.

    temperature / top_p / top_k are REMOVED on current Claude models and return 400,
    and assistant prefill returns 400 too. A mock would only prove what today's stub
    was asked; the AST proves what the source can ever send.
    """
    tree = ast.parse(CLIENT_SRC.read_text(encoding="utf-8"), filename=str(CLIENT_SRC))
    creates = [n for n in ast.walk(tree)
               if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == "create"]
    assert len(creates) == 1, f"expected exactly one messages.create, got {len(creates)}"
    kwargs = {k.arg for k in creates[0].keywords}
    assert kwargs.isdisjoint({"temperature", "top_p", "top_k"}), kwargs
    assert {"model", "thinking", "output_config"} <= kwargs, kwargs

    messages = next(k.value for k in creates[0].keywords if k.arg == "messages")
    roles = [v.value for d in ast.walk(messages) if isinstance(d, ast.Dict)
             for k, v in zip(d.keys, d.values)
             if isinstance(k, ast.Constant) and k.value == "role"]
    assert roles == ["user"], f"assistant prefill returns 400: roles={roles}"


def test_structured_output_is_requested_by_schema_and_never_parsed_from_prose():
    """Rule 12: via `output_config.format`, never the deprecated top-level
    `output_format`, and never a regex over prose."""
    src = CLIENT_SRC.read_text(encoding="utf-8")
    assert "output_config" in src
    assert "output_format=" not in src, "the deprecated top-level parameter"
    assert "json_schema" in src


# --------------------------------------------------------------------------- #
# Cost. This is the file config/pricing.yaml has always claimed to have.
# --------------------------------------------------------------------------- #

def test_cost_is_computed_from_recorded_usage_and_is_integer_paise():
    pricing = load_yaml("pricing.yaml")
    rate = float(pricing["usd_inr_rate"]["value"])
    got = client.cost_paise({"input_tokens": 1_000_000, "output_tokens": 0})
    assert got == int(round(float(pricing["input_usd_per_mtok"]) * rate * 100))
    assert isinstance(got, int), "Money is paise as int, never a float"


def test_a_cache_read_is_billed_as_an_input_token():
    """`cache_read_input_tokens` is discounted by Anthropic but it is not free, and
    dropping it would under-report cost per recovered rupee in our favour."""
    without = client.cost_paise({"input_tokens": 1_000_000, "output_tokens": 0})
    with_read = client.cost_paise({"input_tokens": 1_000_000, "output_tokens": 0,
                                   "cache_read_input_tokens": 1_000_000})
    assert with_read > without


def test_no_usage_costs_nothing():
    assert client.cost_paise({}) == 0


def test_output_tokens_cost_more_than_input_tokens():
    a = client.cost_paise({"input_tokens": 1_000_000})
    b = client.cost_paise({"output_tokens": 1_000_000})
    assert b > a


def test_the_model_is_pinned_and_the_fx_rate_carries_the_date_it_was_pinned_on():
    """A floating FX rate would make yesterday's recorded run irreproducible, which
    is the same failure the response cache exists to prevent."""
    pricing = load_yaml("pricing.yaml")
    assert client.MODEL_ID == "claude-opus-5" == pricing["model_id"]
    assert pricing["usd_inr_rate"]["pinned_on"]
    assert pricing["usd_inr_rate"]["source"]
    assert str(pricing["source"]).startswith("https://")
