"""Multi-photo / multi-frame evidence fusion at the MEASUREMENT level (see fusion/README.md).

Entry points (docs/ARCHITECTURE.md §8):
    fuse(per_input_results) -> list[MeasurementResult]
    fuse_with_report(per_input_results, options=None) -> (list[MeasurementResult], consistency_report: dict)

``per_input_results``: list of dicts as built by ``pipeline.analyze``: {input_id, measurements: [MeasurementResult],
face, pose, normalized, quality, kind, summary, [video_id, timestamp_s]}. A pseudo-input of kind "reconstruction"
(multi-view 3D) may be appended; it is only used for profile/3D measurements.
Overall ratings are never averaged: the aesthetics stage runs once on the fused measurements.
"""
from .core import robust_fuse, fuse_with_outliers, leave_one_out, effective_n, correlated_mean  # noqa: F401
from .fuse import fuse_with_report, correlation_matrix, input_info, explain  # noqa: F401


def fuse(per_input_results, options=None):
    """Fused measurement list (the consistency report is available via ``fuse_with_report``)."""
    return fuse_with_report(per_input_results, options)[0]
