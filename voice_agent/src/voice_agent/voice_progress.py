"""Per-call queue for verified, short speech candidates. Never runs tasks."""

from dataclasses import dataclass
from math import isfinite

_PRIORITY = {
    "result": 3,
    "verified_result": 3,
    "completed": 3,
    "partial": 2,
    "answer_prefix": 4,
    "progress": 2,
    "started": 1,
    "filler": 0,
}


@dataclass(frozen=True)
class ProgressCandidate:
    key: str
    revision: int
    kind: str
    text: str
    context: dict | None = None


class ProgressQueue:
    """Advance by revision; consume at most one candidate per numbered quiet gap.

    All times come from the caller's monotonic clock. Only the caller decides
    whether a gap is actually quiet, and whether a proposed update is factual.
    """

    def __init__(self, ttl: float = 5.0, capacity: int = 16, on_discard=None):
        if not isfinite(ttl) or ttl <= 0 or not 1 <= capacity <= 128:
            raise ValueError("Invalid progress queue limits.")
        self.ttl = ttl
        self.capacity = capacity
        self.on_discard = on_discard
        self.clear()

    def clear(self) -> None:
        for candidate, _, _ in getattr(self, "_pending", {}).values():
            self._discarded(candidate, "speech revision or call state changed")
        self._revision = -1
        self._gap = -1
        self._sequence = 0
        self._pending: dict[str, tuple[ProgressCandidate, float, int]] = {}
        self._seen: dict[tuple[str, int, str], None] = {}
        self._phase: dict[str, int] = {}

    def _discarded(self, candidate, reason):
        if self.on_discard:
            self.on_discard(candidate, reason)

    def _advance(self, revision: int, now: float) -> bool:
        if not isfinite(now) or revision < self._revision:
            return False
        if revision > self._revision:
            self._revision = revision
            for candidate, _, _ in self._pending.values():
                self._discarded(candidate, "newer speech revision")
            self._pending.clear()
            self._seen.clear()
            self._phase.clear()
        for key, (_, expires, _) in list(self._pending.items()):
            if expires <= now:
                self._discarded(self._pending[key][0], "candidate expired")
                del self._pending[key]
        return True

    def offer(
        self, key: str, revision: int, kind: str, text: str, now: float, *, context=None
    ) -> bool:
        priority = _PRIORITY.get(kind)
        normalized = " ".join(text.split())
        if (
            not key
            or len(key) > 200
            or revision < 0
            or priority is None
            or not normalized
            or len(normalized) > 240
            or not self._advance(revision, now)
        ):
            return False
        identity = (key, priority, normalized.casefold())
        if identity in self._seen or priority < self._phase.get(key, -1):
            return False
        self._sequence += 1
        if key not in self._pending and len(self._pending) >= self.capacity:
            oldest_lowest = min(self._pending, key=self._rank)
            if priority < self._rank(oldest_lowest)[0]:
                return False
            evicted = self._pending.pop(oldest_lowest)
            self._discarded(
                evicted[0], "queue capacity favored a newer useful candidate"
            )
        self._seen[identity] = None
        if len(self._seen) > self.capacity * 4:
            del self._seen[next(iter(self._seen))]
        self._phase.pop(key, None)
        self._phase[key] = priority
        if len(self._phase) > self.capacity * 4:
            del self._phase[next(iter(self._phase))]
        self._pending[key] = (
            ProgressCandidate(
                key, revision, kind, normalized, dict(context) if context else None
            ),
            now + self.ttl,
            self._sequence,
        )
        return True

    def discard(self, key: str) -> None:
        """Remove a superseded candidate without forgetting gap or phase history."""
        if item := self._pending.pop(key, None):
            self._discarded(item[0], "source work was superseded or failed")

    def supersede(self, key: str) -> None:
        """A newer chunk starts a new proposal scope, including priority/dedupe."""
        if item := self._pending.pop(key, None):
            self._discarded(item[0], "newer chunk superseded this speech candidate")
        self._phase.pop(key, None)
        for identity in list(self._seen):
            if identity[0] == key:
                del self._seen[identity]

    def _rank(self, key: str) -> tuple[int, int]:
        candidate, _, sequence = self._pending[key]
        return _PRIORITY[candidate.kind], sequence

    def take(
        self, revision: int, gap: int, now: float, *, allow_filler=True
    ) -> ProgressCandidate | None:
        if not self._advance(revision, now) or gap <= self._gap or not self._pending:
            return None
        eligible = [
            key
            for key, (candidate, _, _) in self._pending.items()
            if allow_filler or candidate.kind != "filler"
        ]
        if not eligible:
            return None
        self._gap = gap
        key = max(eligible, key=self._rank)
        candidate, _, _ = self._pending.pop(key)
        return candidate
