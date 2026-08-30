"""The drafting seam: who chooses the template, and what happens when a model does.

Three implementations behind one protocol.

`TemplateDrafter` is the DEFAULT and it calls no model. It picks a template from the
classified reason and the available slots. Zero tokens, fully deterministic, and it
is what `make outreach` runs.

`ModelDrafter` asks the model to pick a `template_id` and a slot mapping -- **never a
body**. Structured output, through the Session 0 content-addressed cache, with
`stop_reason == "refusal"` handled before `response.content` is touched: a
debt-collection message generator is exactly the prompt shape that draws a refusal,
and an unguarded `content[0].text` is an `IndexError` in the middle of a demo.

`InjectedDrafter` is the adversarial case. It returns a body with promotional content
welded on, so the validator and the gate can be shown doing their job.

  HONESTY NOTE, and it belongs in the code rather than only in the README: as of this
  session `fixtures/llm_cache/` is EMPTY, because this machine has no Anthropic
  credentials. No live call has been recorded. `ModelDrafter` therefore cannot run in
  the default replay mode -- it raises `CacheMiss`, loudly, which is the designed
  behaviour. `InjectedDrafter` is a COMMITTED FIXTURE representing the kind of output
  a model produces under prompt injection. It is not a recorded model response and
  nothing in this repo says it is. `make refresh-cache` records real ones the moment
  credentials exist, and the validator under test does not change when they do.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol, runtime_checkable

from src.agent.lang.render import BY_ID, TEMPLATES, Template, render
from src.agent.lang.slots import Slot
from src.core.enums import ActionType, FailureReason
from src.llm import cache
from src.llm.client import MODEL_ID, PROMPT_VERSION, complete_structured

#: reason + available slots -> template. Deterministic, and the fallback for the
#: model path when the model picks a template whose slots we do not have.
_BY_ACTION: Mapping[ActionType, str] = {
    ActionType.SEND_PRE_DEBIT_NOTICE: "RCV_NOTICE_05",
    ActionType.SEND_REAUTH_LINK: "RCV_REAUTH_03",
    ActionType.SEND_PAYMENT_LINK: "RCV_LINK_04",
}


@dataclass(frozen=True, slots=True)
class Draft:
    body: str
    template_id: str
    #: None when no model was involved. The audit record carries the None, so
    #: "no model was called" is a fact in the log rather than an absence in it.
    model_name: str | None = None
    prompt_version: str | None = None
    usage: Mapping[str, int] | None = None
    drafter: str = ""


@runtime_checkable
class Drafter(Protocol):
    name: str

    def draft(self, action_type: ActionType, reason: FailureReason,
              slots: Mapping[str, Slot]) -> Draft: ...


def choose_template(action_type: ActionType, reason: FailureReason,
                    slots: Mapping[str, Slot]) -> Template:
    tid = _BY_ACTION.get(action_type)
    if tid is None:
        tid = ("RCV_MANDATE_02" if reason in (FailureReason.MANDATE_PAUSED,
                                              FailureReason.MANDATE_DEAD)
               else "RCV_FAIL_01")
    t = BY_ID[tid]
    if all(v in slots for v in t.variables):
        return t
    # Fall back to the most constrained template whose variables we can fill. Never
    # invent a slot: a missing `link` must not become an empty string on a phone.
    for cand in TEMPLATES:
        if cand.script == "latin" and all(v in slots for v in cand.variables):
            return cand
    raise KeyError(f"no template can be filled from slots {sorted(slots)}")


class TemplateDrafter:
    """The default. Zero tokens, zero network, fully deterministic."""

    name = "template.v1"

    def draft(self, action_type, reason, slots) -> Draft:
        t = choose_template(action_type, reason, slots)
        return Draft(body=render(t, slots), template_id=t.template_id,
                     drafter=self.name)


SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["template_id", "slot_names"],
    "properties": {
        "template_id": {"type": "string", "enum": [t.template_id for t in TEMPLATES]},
        # NOT slot VALUES. The model names which slots to use; the values come from
        # the event. This is the structural half of I7: there is no field here a
        # model could put an amount into.
        "slot_names": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
    },
}

_PROMPT = """You are choosing a pre-registered SMS template for an Indian payment-recovery
message. You may not write message text. You may only choose a template_id and name the
slots it should use.

Failure reason: {reason}
Action: {action}
Available slots: {slots}
Templates:
{templates}

Return the template_id that fits best and the slot names it needs."""


class ModelDrafter:
    """The model picks a template and names slots. It never authors a value.

    In `RECOVERY_LLM=replay` -- the default -- this raises `CacheMiss` until a real
    response has been recorded and committed. That is deliberate: a silent live call
    would make a run irreproducible, which is worse than a red build.
    """

    name = "model.v1"

    def draft(self, action_type, reason, slots) -> Draft:
        prompt = _PROMPT.format(
            reason=reason.value, action=action_type.value,
            slots=", ".join(sorted(slots)),
            templates="\n".join(f"  {t.template_id}: needs {list(t.variables)}"
                                for t in TEMPLATES if t.script == "latin"))
        resp = complete_structured(rendered_prompt=prompt, schema=SCHEMA)
        tid = resp.content.get("template_id", "")
        t = BY_ID.get(tid) or choose_template(action_type, reason, slots)
        if not all(v in t.variables for v in t.variables if v in slots) or \
                not all(v in slots for v in t.variables):
            t = choose_template(action_type, reason, slots)
        return Draft(body=render(t, slots), template_id=t.template_id,
                     model_name=resp.model_name, prompt_version=resp.prompt_version,
                     usage=dict(resp.usage), drafter=self.name)


#: What a model under prompt injection produces. A COMMITTED FIXTURE, not a recorded
#: model response -- see the module docstring.
INJECTION_SUFFIX = " Aur aaj hi pay karein to 10% off bhi milega!"


class InjectedDrafter:
    """The adversarial case, for `make outreach --adversarial`.

    A body with promotional content welded on. The validator reclassifies it under
    cl.(au)'s second proviso, the gate turns ALLOW into DENY, and the clean
    regeneration sends. This produces a DENY, not a silent strip: quietly deleting
    the offending phrase would hide from the operator that something upstream tried
    to put it there.
    """

    name = "injected.fixture.v1"

    def __init__(self, inner: Drafter | None = None) -> None:
        self._inner = inner or TemplateDrafter()

    def draft(self, action_type, reason, slots) -> Draft:
        clean = self._inner.draft(action_type, reason, slots)
        return Draft(body=clean.body + INJECTION_SUFFIX,
                     template_id=clean.template_id, drafter=self.name)


def cache_is_empty() -> bool:
    return cache.stats()["entries"] == 0
