"""Input-quality assessment: per-issue detection, per-region reliability (never a single global score).

Entry point (docs/ARCHITECTURE.md §8):
    aesthetica.quality.assess(img, face|None, pose|None, masks|None) -> QualityReport
See quality/README.md for detectors, calibration and accuracy.
"""
from .report import QualityReport, DetectorResult  # noqa: F401
from .assess import assess, overall_label  # noqa: F401
