"""Map runner timestamps to externally recorded media using two sync markers."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Synchronization:
    offset_seconds: float
    clock_ratio: float

    @classmethod
    def from_markers(cls, runner_start, runner_end, video_start, video_end):
        anchors = (runner_start, runner_end, video_start, video_end)
        if not all(map(isfinite, anchors)) or runner_end <= runner_start or video_end <= video_start:
            raise ValueError("Both time axes must contain finite, increasing markers.")
        ratio = (video_end - video_start) / (runner_end - runner_start)
        return cls(video_start - runner_start * ratio, ratio)

    def media_time(self, elapsed_seconds: float) -> float:
        return self.offset_seconds + elapsed_seconds * self.clock_ratio
