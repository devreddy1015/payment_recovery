"""Canonical hashing. `wall_ts` is excluded from every hash and every comparison;
`logical_ts` is not.

The idempotency key deliberately does NOT contain `scheduled_at`. Keying on the date
means a legitimate quiet-hours or NPCI-window reschedule mints a SECOND key for the
same logical action, which double-contacts the customer after a crash. `scheduled_at`
is stored as DATA on the record instead. It also carries `arm`, so running five arms
in one process cannot collapse them into a single key store.
"""

from __future__ import annotations

import hashlib

from src.core.enums import ActionType, Arm
from src.core.types import ActionProposal, EventId, RunId


def _sha(*parts: object) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


def idempotency_key(
    run_id: RunId, arm: Arm, event_id: EventId, action_type: ActionType, attempt_index: int,
) -> str:
    """sha256(run_id, arm, event_id, action_type, attempt_index). Nothing else.

    `channel` is NOT in the key, so a decider that wants to send an email and an SMS
    about the same event on the same day MUST give them different `attempt_index`
    values. That is the correct model -- they are two distinct contacts -- but it is
    a real trap, and Arm B fell into it: the SMS deduped against the email and the
    customer silently never received it. See BREAKAGE.md.
    """
    return _sha(run_id, arm.value, event_id, action_type.value, attempt_index)


def proposal_hash(p: ActionProposal) -> str:
    """Every field that changes what happens to the customer, and no field that does not.

    I1 compares the hash of the verdict's EFFECTIVE proposal against the hash on the
    executed action. That equality is what catches the bug where a MODIFY is issued
    and the executor sends the original anyway.
    """
    return _sha(
        p.event_id, p.customer_id, p.action_type.value, p.scheduled_at.isoformat(),
        p.amount_paise, p.channel.value, p.severity_rung.name, p.purpose.value,
        p.attempt_index, p.method.value, p.body or "",
        "|".join(f"{k}={p.slots[k]}" for k in sorted(p.slots)),
    )
