import time
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

LinkState = Literal["ONLINE", "DEGRADED", "OFFLINE"]
HEARTBEAT_SECONDS = 1.0
OFFLINE_SECONDS = 2.5
DEGRADED_SECONDS = 1.5


@dataclass
class LinkQuality:
    last_heartbeat: float
    state: LinkState = "ONLINE"
    rtt_ms: float | None = None
    jitter_ms: float = 0
    previous_rtt_ms: float | None = None
    good_samples: int = 0
    bad_samples: int = 0
    sequence_gaps: int = 0
    received_frames: int = 0

    gaps: deque[float] = field(default_factory=lambda: deque(maxlen=10))
    samples: deque[float] = field(default_factory=lambda: deque(maxlen=5))
    probe_misses: deque[int] = field(default_factory=lambda: deque(maxlen=10))

    def heartbeat(self, now: float) -> None:
        self.gaps.append(max(0, now - self.last_heartbeat))
        self.last_heartbeat = now

    def features(self, now: float, depth: int) -> list[float]:
        # Only observations already available at the gateway enter the vector.
        return [
            self.rtt_ms or 0.0,
            (self.samples[-1] - self.samples[0]) if self.samples else 0.0,
            self.jitter_ms,
            sum(self.probe_misses) / max(1, len(self.probe_misses)),
            max(0, now - self.last_heartbeat),
            max(self.gaps, default=0.0),
            sum(self.gaps) / max(1, len(self.gaps)),
            float(depth),
        ]

    def observe_rtt(self, value_ms: float) -> None:
        if self.previous_rtt_ms is not None:
            self.jitter_ms += 0.125 * (
                abs(value_ms - self.previous_rtt_ms) - self.jitter_ms
            )
        self.previous_rtt_ms = value_ms
        self.rtt_ms = (
            value_ms
            if self.rtt_ms is None
            else self.rtt_ms + 0.2 * (value_ms - self.rtt_ms)
        )
        self.samples.append(self.rtt_ms)
        self.probe_misses.append(0)
        bad = self.rtt_ms > 500 or self.jitter_ms > 150
        self.bad_samples = self.bad_samples + 1 if bad else 0
        self.good_samples = 0 if bad else self.good_samples + 1

    def update(self, connected: bool, now: float | None = None) -> LinkState:
        age = (time.monotonic() if now is None else now) - self.last_heartbeat
        if not connected or age >= OFFLINE_SECONDS:
            self.state = "OFFLINE"
        elif age >= DEGRADED_SECONDS or self.bad_samples >= 3:
            self.state = "DEGRADED"
            self.good_samples = 0
        elif self.good_samples >= 3:
            self.state = "ONLINE"
        return self.state

    @property
    def observed_gap_ratio(self) -> float:
        total = self.received_frames + self.sequence_gaps
        return self.sequence_gaps / total if total else 0
