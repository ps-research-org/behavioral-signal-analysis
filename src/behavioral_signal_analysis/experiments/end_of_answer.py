"""Advance after a minimum amount of audible input followed by silence."""

from dataclasses import dataclass
from math import log10


@dataclass
class EndOfAnswer:
    pause_seconds: float = 3.0
    threshold_dbfs: float = -38.0
    minimum_voice_seconds: float = 0.3
    voiced_seconds: float = 0.0
    quiet_seconds: float = 0.0

    def reset(self) -> None:
        self.voiced_seconds = 0.0
        self.quiet_seconds = 0.0

    def observe(self, rms: float, seconds: float) -> bool:
        level = 20 * log10(max(rms, 1e-12))
        if level >= self.threshold_dbfs:
            self.voiced_seconds += seconds
            self.quiet_seconds = 0.0
        elif self.voiced_seconds >= self.minimum_voice_seconds:
            self.quiet_seconds += seconds
        else:
            self.voiced_seconds = 0.0
        return self.quiet_seconds >= self.pause_seconds
