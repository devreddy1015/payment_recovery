"""A repo whose headline claim is determinism cannot have a nondeterministic test
suite. The "ci" profile is derandomised; use "dev" to hunt for new counterexamples.
"""

from __future__ import annotations

import os

from hypothesis import HealthCheck, Verbosity, settings

settings.register_profile(
    "ci",
    max_examples=500,
    derandomize=True,          # same generated cases every run, forever
    deadline=None,             # property tests fold audit logs; a wall-clock deadline is noise
    print_blob=True,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
settings.register_profile(
    "dev",
    max_examples=1000,
    derandomize=False,         # deliberately random: this is how new bugs are found
    deadline=None,
    verbosity=Verbosity.normal,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))
