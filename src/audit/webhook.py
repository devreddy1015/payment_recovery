"""Webhook ingest gate.

`X-Razorpay-Signature` is HMAC-SHA256 over the **raw** body. Razorpay's docs say, in
those words, *"Do not parse or cast the webhook request body"* -- so this module takes
`bytes` and never a dict. A re-serialised body differs from the delivered one in key
order and separators and will not verify, and that failure mode looks like a rotated
secret rather than like a bug.

Rotation is a first-class case, not an edge case: Razorpay retries any endpoint that
does not return 2XX within 5 seconds, with exponential backoff, **for 24 hours**,
after which the webhook is DISABLED. A retry that arrives after a rotation was signed
with the OLD secret and is genuine. Accepting it is correct; the audit record says
which secret matched.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True, slots=True)
class Verification:
    ok: bool
    #: Which key in the ring matched. "current", "previous", or "" when none did.
    matched: str
    detail: str

    def as_provenance(self) -> dict[str, str | bool]:
        """Goes onto the audit record. An unverified event that was processed anyway
        must be visible in the log as an unverified event."""
        return {"signature_ok": self.ok, "signature_key": self.matched,
                "signature_detail": self.detail}


def sign(secret: bytes, raw_body: bytes) -> str:
    return hmac.new(secret, raw_body, hashlib.sha256).hexdigest()


def verify(raw_body: bytes, signature: str, ring: Sequence[tuple[str, bytes]]) -> Verification:
    """`ring` is [(label, secret)], current first. Constant-time comparison
    throughout -- a timing side channel on a webhook signature is a real one."""
    if not isinstance(raw_body, (bytes, bytearray)):
        raise TypeError("verify takes the RAW body as bytes; do not parse or cast it")
    for label, secret in ring:
        if hmac.compare_digest(sign(secret, raw_body), signature):
            return Verification(True, label, f"verified against the {label} secret")
    return Verification(False, "", f"no key in a ring of {len(ring)} matched")
