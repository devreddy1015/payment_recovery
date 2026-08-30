"""audit.jsonl -- the ONLY state.

Append-only, one record per line, **fsync per record**. `seq` is monotone. `wall_ts`
is written but is excluded from every hash and every equality comparison; `logical_ts`
is not.

Resume is the interesting part. On restart the run is re-executed from day 0 into a
sink opened in RESUME mode, and that sink asserts that every record it is asked to
append matches what is already on disk -- byte-identical modulo `wall_ts` -- before
skipping it. Once the disk runs out, it starts appending. So a resumed run does not
merely "not crash": it PROVES the replay was deterministic, record by record, and the
first divergence is an error rather than a silently different log.

A torn trailing line is expected, not exceptional: the process can die between
`write` and `fsync`. The reader discards exactly one malformed trailing line and says
so. Two would mean something else is wrong and it raises.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from src.audit.sink import BROADCAST
from src.core.enums import Arm, RecordType
from src.core.types import AuditRecord, CustomerId, EventId, RunId, ensure_ist

#: Excluded from every hash and every comparison. This is the whole reason a resumed
#: run can be compared to an uninterrupted one at all.
UNHASHED_FIELDS = frozenset({"wall_ts"})


class TornLogError(ValueError):
    """More than one unparseable line, or a malformed line that is not the last one.
    A torn TRAILING line is a crash. A torn line in the middle is corruption."""


def _default(o: Any) -> Any:
    if isinstance(o, datetime):
        return o.isoformat()
    if hasattr(o, "value"):
        return o.value
    if isinstance(o, frozenset):
        return sorted(o)
    raise TypeError(f"not JSON-serialisable: {type(o).__name__}")


def to_json(rec: AuditRecord, seq: int) -> str:
    return json.dumps({
        "seq": seq,
        "record_id": rec.record_id,
        "record_type": rec.record_type.value,
        "logical_ts": rec.logical_ts.isoformat(),
        "wall_ts": rec.wall_ts.isoformat(),
        "run_id": rec.run_id,
        "arm": rec.arm.value,
        "event_id": rec.event_id,
        "customer_id": rec.customer_id,
        "actor": rec.actor,
        "inputs_hash": rec.inputs_hash,
        "payload": rec.payload,
        "model_name": rec.model_name,
        "prompt_version": rec.prompt_version,
        "usage": rec.usage,
    }, default=_default, sort_keys=True, separators=(",", ":"))


def from_json(line: str) -> AuditRecord:
    d = json.loads(line)
    return AuditRecord(
        record_id=d["record_id"], record_type=RecordType(d["record_type"]),
        logical_ts=ensure_ist(datetime.fromisoformat(d["logical_ts"])),
        wall_ts=ensure_ist(datetime.fromisoformat(d["wall_ts"])),
        run_id=RunId(d["run_id"]), arm=Arm(d["arm"]),
        event_id=EventId(d["event_id"]), customer_id=CustomerId(d["customer_id"]),
        actor=d["actor"], inputs_hash=d["inputs_hash"], payload=d["payload"],
        model_name=d.get("model_name"), prompt_version=d.get("prompt_version"),
        usage=d.get("usage"),
    )


def record_hash(rec: AuditRecord) -> str:
    """Everything that describes what happened, and nothing that describes when the
    process happened to be running."""
    d = json.loads(to_json(rec, 0))
    for f in UNHASHED_FIELDS:
        d.pop(f, None)
    d.pop("seq", None)
    return hashlib.sha256(
        json.dumps(d, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_log(path: Path) -> tuple[list[AuditRecord], int]:
    """Returns (records, discarded_trailing_lines).

    A crash between `write` and `fsync` leaves a partial final line. Exactly one is
    tolerated and reported; anything else raises, because a malformed line that is
    not the last one is corruption rather than a crash.
    """
    if not path.exists():
        return [], 0
    raw = path.read_text(encoding="utf-8", errors="replace").split("\n")
    if raw and raw[-1] == "":
        raw.pop()
    records: list[AuditRecord] = []
    for i, line in enumerate(raw):
        try:
            records.append(from_json(line))
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            if i != len(raw) - 1:
                raise TornLogError(
                    f"{path}: line {i + 1} of {len(raw)} is malformed and is not the "
                    f"last line -- this is corruption, not a crash: {exc}") from exc
            return records, 1
    return records, 0


class ResumeMismatch(AssertionError):
    """A replayed record did not match what the log already holds. This is the error
    the crash-resume tests exist to be able to raise: "it finished" is not the claim,
    "it produced the same thing" is."""


class JsonlSink:
    """Append-only, fsync per record, with an in-memory customer index.

    `resume=True` opens an existing log and replays it: appends that match what is
    already on disk are verified and skipped, and appending resumes at the first
    record the log does not have.
    """

    __slots__ = ("_path", "_fh", "_records", "_by_customer", "_appended", "_fsync",
                 "_replay", "_consumed", "discarded_lines")

    def __init__(self, path: Path, *, resume: bool = False, fsync: bool = True) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._records: list[AuditRecord] = []
        self._by_customer: dict[str, list[AuditRecord]] = defaultdict(list)
        self._appended = 0
        self._replay: list[AuditRecord] = []
        self._consumed = 0
        self.discarded_lines = 0
        #: fsync per record is the default and the claim. The tests that write
        #: thousands of records turn it off explicitly, and say so.
        self._fsync = fsync

        if resume:
            self._replay, self.discarded_lines = read_log(self._path)
            # The replay records are deliberately NOT indexed here. The sink's VISIBLE
            # state must advance in lockstep with the replay cursor, or a re-run reads
            # its own future: `project_history` would hand a day-2 decision the
            # contacts from day 9, the decider would decide differently, and the
            # replay would "diverge" from a log it had itself produced. See BREAKAGE.md.
            # Truncate any torn trailing line so the file is well-formed again.
            with self._path.open("w", encoding="utf-8") as fh:
                for i, rec in enumerate(self._replay, start=1):
                    fh.write(to_json(rec, i) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
        elif self._path.exists():
            self._path.unlink()
        self._fh = self._path.open("a", encoding="utf-8")

    def append(self, record: AuditRecord) -> None:
        if self._consumed < len(self._replay):
            expected = self._replay[self._consumed]
            if record_hash(record) != record_hash(expected):
                raise ResumeMismatch(
                    f"replay diverged at seq {self._consumed + 1}: "
                    f"log has {expected.record_type.value} {expected.record_id} "
                    f"({expected.event_id}), replay produced "
                    f"{record.record_type.value} {record.record_id} ({record.event_id})")
            self._consumed += 1
            self._index(expected)
            return
        self._appended += 1
        self._fh.write(to_json(record, self._consumed + self._appended) + "\n")
        self._fh.flush()
        if self._fsync:
            os.fsync(self._fh.fileno())
        self._records.append(record)
        self._index(record)

    def _index(self, record: AuditRecord) -> None:
        if record not in self._by_customer[record.customer_id]:
            self._by_customer[record.customer_id].append(record)

    def records(self) -> Sequence[AuditRecord]:
        """The replay PREFIX that has actually been re-derived, plus what was written
        after it. Never the whole file: a record the re-run has not reached yet is
        not part of the state the re-run may see."""
        return [*self._replay[:self._consumed], *self._records]

    def for_customer(self, customer_id: str) -> Sequence[AuditRecord]:
        own = self._by_customer.get(customer_id, ())
        bcast = self._by_customer.get(BROADCAST, ())
        if not bcast:
            return own
        return sorted([*own, *bcast], key=lambda r: r.record_id)

    def next_record_id(self) -> str:
        return f"rec_{self._consumed + self._appended + 1:05d}"

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> "JsonlSink":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
