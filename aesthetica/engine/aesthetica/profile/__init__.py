"""Lateral-view (profile) analysis: silhouette-based soft-tissue profile landmarks and measurements.

Entry point::

    from aesthetica.profile import analyze_profile
    res = analyze_profile(img, face=None, pose=None)       # -> ProfileResult

Works without MediaPipe face landmarks (which fail beyond ~70-75 deg yaw). Methods, validation and limitations:
research/profile/README.md.
"""
from .analyze import analyze_profile, DEFAULTS  # noqa: F401
from .result import ProfileResult, ProfileLandmark  # noqa: F401
from .landmarks import LANDMARK_ORDER, LANDMARK_NAMES  # noqa: F401
from .measures import SPECS as MEASURE_SPECS  # noqa: F401

__all__ = ["analyze_profile", "ProfileResult", "ProfileLandmark", "LANDMARK_ORDER", "LANDMARK_NAMES", "MEASURE_SPECS",
           "DEFAULTS"]
