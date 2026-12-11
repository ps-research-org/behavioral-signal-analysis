"""Compatibility entry point for pilot scoring."""

from .algorithms.pilot_scoring import (
    evaluation_report as evaluation_report,
    main,
    score_batch as score_batch,
)

if __name__ == "__main__":
    main()
