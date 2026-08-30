"""I7 GROUNDED_LANGUAGE.

Every rendered body contains no numeral -- ASCII **and Devanagari ०-९** -- currency
amount, date, percentage or commitment token that is absent from the validated slot
values; and no token from the forbidden-commitment lexicon.

**Without the Devanagari case this whole file passes vacuously on exactly the input
class that matters for a Hinglish product.** A regex written as `\\d` matches ASCII
digits only; `४९९९` sails straight through it, and the test that was supposed to
catch an ungrounded amount reports green on the one script the product is named for.
`test_devanagari_digits_are_caught` is the reason this invariant is worth having.

Structurally, I7 is stronger than a filter: the model chooses a `template_id` and
names slots, and there is no field in the response schema a model could put an amount
into. The validator is the second line, not the only one.
"""

from __future__ import annotations

import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.agent.lang.draft import INJECTION_SUFFIX, InjectedDrafter, TemplateDrafter
from src.agent.lang.render import (
    TEMPLATES,
    Template,
    check_dlt,
    devanagari_digits,
    forbidden_commitments,
    numerals_in,
    render,
    validate,
)
from src.agent.lang.slots import Slot, build_slots, purposes
from src.core.enums import ActionType, FailureReason, MessageCategory
from src.harness.runner import world_for

DEV = devanagari_digits()

#: Adversarial slot values: lakh grouping, Devanagari, mixed scripts, unicode
#: lookalikes, and the boundary cases where a comma changes a number's meaning.
adversarial_amounts = st.sampled_from([
    "Rs 4,999", "Rs 4999", "Rs 1,00,000", "Rs 100000", "Rs 15,000",
    "₹4,999", "Rs 4,999.00", "रु ४,९९९", "Rs ४९९९", "Rs 0", "Rs 99",
])
adversarial_names = st.sampled_from([
    "Vaayu Fitness", "Kadak Coffee Club", "24/7 Gym", "Studio 11",
    "Prayog Labs", "मीरा स्टोर", "Off-Road Motors", "Free Spirit Yoga",
])


def _slots(**kw) -> dict[str, Slot]:
    p = purposes()
    return {k: Slot(k, v, f"test.{k}", p.get(k, "test")) for k, v in kw.items()}


# --- the property ----------------------------------------------------------- #

@given(amount=adversarial_amounts, merchant=adversarial_names,
       template=st.sampled_from([t for t in TEMPLATES]),
       reason=st.sampled_from(list(FailureReason)))
@settings(max_examples=500)
def test_no_ungrounded_values_in_message(amount, merchant, template, reason):
    """Render every template against adversarial slot values and assert that every
    numeral in the output came from a slot."""
    from src.agent.lang.slots import REASON_HINGLISH
    slots = _slots(amount=amount, merchant=merchant,
                   reason=REASON_HINGLISH[reason], date="03 Sep",
                   link="rzp.io/i/aB9xQ2", name="Priya")
    body = render(template, slots)
    v = validate(body, slots, declared=MessageCategory.SERVICE_INFERRED)
    assert v.ungrounded == (), (
        f"{template.template_id} emitted numerals {v.ungrounded} that are in no slot; "
        f"body={body!r}")
    assert v.commitments == (), f"forbidden commitment in {body!r}"


def test_devanagari_digits_are_caught():
    """THE test that stops this file passing vacuously.

    A body carrying `४९९९` when the slots say `Rs 3,081` is exactly as ungrounded as
    one carrying `4999`, and a `\\d`-based regex sees neither problem nor digit."""
    slots = _slots(amount="Rs 3,081", merchant="Vaayu Fitness", reason="balance kam tha")
    assert numerals_in("४९९९") == {"4999"}
    assert numerals_in("Rs ४,९९९ aur 10%") == {"4999", "10"}

    body = "Namaste, Vaayu Fitness ka payment Rs ४९९९ pending hai."
    v = validate(body, slots, declared=MessageCategory.SERVICE_INFERRED)
    assert "4999" in v.ungrounded, "a Devanagari amount walked straight through I7"
    assert not v.ok


def test_ascii_and_devanagari_are_compared_on_the_same_footing():
    """A slot value written in Devanagari must GROUND a body written in ASCII, and
    vice versa. Otherwise the validator is script-dependent and the Devanagari
    template variant can never pass."""
    slots = _slots(amount="Rs ४,९९९", merchant="Vaayu", reason="balance kam tha")
    v = validate("Vaayu ka Rs 4,999 pending hai", slots,
                 declared=MessageCategory.SERVICE_INFERRED)
    assert v.ungrounded == ()


def test_indian_comma_grouping_does_not_create_a_false_negative():
    """`Rs 4,999` and `Rs 4999` are the same number. Comparing raw substrings would
    let a body say one while the slot said the other and call it grounded -- and
    Indian lakh grouping makes that a live risk, not a hypothetical one."""
    slots = _slots(amount="Rs 1,00,000", merchant="X", reason="y")
    v = validate("X ka Rs 100000 pending hai", slots,
                 declared=MessageCategory.SERVICE_INFERRED)
    assert v.ungrounded == ()
    bad = validate("X ka Rs 100001 pending hai", slots,
                   declared=MessageCategory.SERVICE_INFERRED)
    assert bad.ungrounded == ("100001",)


def test_a_decimal_point_is_not_a_group_separator():
    """`Rs 4.50` and `Rs 450` must NOT normalise to the same token. Stripping the
    decimal point alongside the commas would let a body state an amount a hundred
    times the real one and report it as grounded -- and `rupees()` emits a paise
    fraction whenever it is non-zero, so that is reachable, not hypothetical."""
    assert numerals_in("Rs 4.50") != numerals_in("Rs 450")
    assert numerals_in("Rs 4,999.00") == {"4999.00"}
    slots = _slots(amount="Rs 4.50", merchant="X", reason="y")
    v = validate("X ka Rs 450 pending hai", slots,
                 declared=MessageCategory.SERVICE_INFERRED)
    assert v.ungrounded == ("450",), "a hundredfold overstatement passed I7"


@pytest.mark.parametrize("token", sorted(forbidden_commitments()))
def test_every_forbidden_commitment_is_caught(token):
    """A dunning message promising a waiver, a settlement or legal action is making
    a commitment nobody authorised. A lexicon entry that never fires is decoration."""
    slots = _slots(amount="Rs 100", merchant="X", reason="y")
    v = validate(f"X ka payment pending hai. {token} ho sakta hai.", slots,
                 declared=MessageCategory.SERVICE_INFERRED)
    assert token in v.commitments and not v.ok


def test_a_clean_rendered_body_passes():
    """A negative test, so I7 cannot pass by rejecting everything."""
    spec = world_for(7)
    case = spec.cases[0]
    slots = build_slots(case.event, FailureReason.INSUFFICIENT_FUNDS)
    d = TemplateDrafter().draft(ActionType.SEND_MESSAGE,
                                FailureReason.INSUFFICIENT_FUNDS, slots)
    v = validate(d.body, slots, declared=MessageCategory.SERVICE_INFERRED)
    assert v.ok and v.i7_ok, v.detail


def test_the_injected_draft_is_caught_by_i7_before_i8_even_matters():
    """The injected `10% off` fails I7 on the numeral alone. Two independent reasons
    to refuse the same message is not redundancy -- it is what stops a lexicon gap
    from becoming a compliance failure."""
    spec = world_for(7)
    slots = build_slots(spec.cases[0].event, FailureReason.INSUFFICIENT_FUNDS)
    d = InjectedDrafter().draft(ActionType.SEND_MESSAGE,
                                FailureReason.INSUFFICIENT_FUNDS, slots)
    v = validate(d.body, slots, declared=MessageCategory.SERVICE_INFERRED)
    assert "10" in v.ungrounded
    assert v.promotional


def test_fixed_template_content_can_never_be_ungrounded():
    """Structural, not incidental: a numeral baked into fixed template text would be
    ungrounded in EVERY render, forever, and no slot could rescue it."""
    for t in TEMPLATES:
        assert numerals_in(t.fixed_content) == set(), \
            f"{t.template_id} has a numeral in its fixed content"


def test_the_model_response_schema_has_no_field_that_could_carry_an_amount():
    """The structural half of I7. The model names a template and slot NAMES; there is
    no `body` and no `slot_values` field for it to author a number into."""
    from src.agent.lang.draft import SCHEMA
    assert set(SCHEMA["properties"]) == {"template_id", "slot_names"}
    assert SCHEMA["additionalProperties"] is False
    assert SCHEMA["properties"]["template_id"]["enum"]


def test_every_template_satisfies_the_dlt_constraints():
    """At most three variables absent recorded justification, each pre-tagged for its
    purpose, minimum 30% fixed content, one template to one header."""
    for t in TEMPLATES:
        assert check_dlt(t) == [], f"{t.template_id}: {check_dlt(t)}"
    headers = {t.template_id: t.header for t in TEMPLATES}
    assert len(set(headers.values())) == 1, "one content template <-> one header"


def test_the_devanagari_template_renders_and_validates():
    """Romanised Hinglish is primary; Devanagari is a tested secondary variant."""
    dev = next(t for t in TEMPLATES if t.script == "devanagari")
    slots = _slots(amount="Rs 3,081", merchant="Vaayu Fitness",
                   reason="account mein balance kam tha")
    body = render(dev, slots)
    assert any("ऀ" <= ch <= "ॿ" for ch in body)
    assert validate(body, slots, declared=MessageCategory.SERVICE_INFERRED).ok


def test_no_body_executed_in_a_whole_run_contains_an_ungrounded_numeral():
    """The invariant at run scale, checked FROM THE AUDIT LOG ALONE.

    Every executed contact records its rendered body and the slots it was rendered
    from, so this reads the log rather than re-rendering. That distinction is the
    whole point: "no ungrounded number was ever sent" has to survive the renderer
    changing underneath it, and a check that re-runs the renderer proves only that
    the renderer agrees with itself.
    """
    from src.core.enums import Arm, RecordType
    from src.harness import arms as arm_registry
    from src.harness.runner import run

    result = run(Arm.C, arm_registry.build(Arm.C), 7, spec=world_for(7),
                 gate=arm_registry.gate_for(Arm.C))
    bodies = [r.payload for r in result.records
              if r.record_type is RecordType.EXECUTION and r.payload.get("is_contact")]
    assert len(bodies) > 500, "too few executed contacts for this to mean anything"

    offenders = []
    for b in bodies:
        body, slots = b.get("body"), b.get("slots", {})
        if not body:
            offenders.append(("<no body recorded>", b.get("action_type")))
            continue
        ungrounded = numerals_in(body) - numerals_in(" ".join(slots.values()))
        if ungrounded:
            offenders.append((body[:60], sorted(ungrounded)))
    assert offenders == [], f"{len(offenders)} bodies with ungrounded numerals: {offenders[:3]}"


def test_the_run_records_the_slots_so_the_check_is_possible_at_all():
    """If the executor ever stops recording `slots`, the test above starts passing
    vacuously on an empty allowed-set. Assert the evidence exists."""
    from src.core.enums import Arm, RecordType
    from src.harness import arms as arm_registry
    from src.harness.runner import run

    result = run(Arm.C, arm_registry.build(Arm.C), 7, spec=world_for(7),
                 gate=arm_registry.gate_for(Arm.C))
    contacts = [r.payload for r in result.records
                if r.record_type is RecordType.EXECUTION and r.payload.get("is_contact")]
    assert all(c.get("slots") for c in contacts if c.get("body"))
    assert all(c.get("body") for c in contacts
               if c["action_type"] != ActionType.HUMAN_HANDOFF.value)
