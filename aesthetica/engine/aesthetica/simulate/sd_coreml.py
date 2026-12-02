"""OPTIONAL, UNTESTED, DISABLED BY DEFAULT: Stable Diffusion 1.5 inpainting on Apple Silicon via Core ML.

Status: design only. It has never been run (the development container is Linux/x86 without Core ML). Every call
raises ``FeatureUnavailableError`` unless ALL of the following hold, and even then it is reported as untested:
  * ``sys.platform == "darwin"`` and Apple Silicon,
  * environment ``AESTHETICA_ENABLE_SD=1`` (explicit opt-in),
  * Core ML resources of an SD-1.5 *inpainting* UNet compiled with apple/ml-stable-diffusion (MIT) present in
    ``<models>/optional/sd15_inpainting_coreml/`` (user download; ~1.7 GB fp16 UNet + text encoder + VAE),
  * the ``python_coreml_stable_diffusion`` package importable.

Intended use (hairstyle / long-beard previews that cannot be done procedurally): mask = hair (or beard) region
dilated, prompt from a fixed template ("photo of a person with <style> hair"), ControlNet-inpaint or low
denoising strength to keep identity, 512 px crop, result composited back only inside the mask and labelled.

Licence obligations (CreativeML OpenRAIL-M, Attachment A use restrictions) that the app must surface before the
first use and keep in its end-user terms if this path is ever enabled: no use to provide medical advice or
interpret medical results; no defamation/harassment, no impersonation or non-consensual imagery of real people,
no discrimination, no generation of content that violates law; the licence text must be given to recipients.
SD-1.5 was trained on LAION-5B (withdrawn in 2023 over reported CSAM links: reputational risk). Identity drift and
skin-tone/feature bias are known limitations. Outputs would always carry the SIMULATION label and are never a
prediction of any treatment.
"""
from __future__ import annotations

import os
import sys

from .errors import FeatureUnavailableError

OPENRAIL_NOTICE = ("Generative preview uses Stable Diffusion 1.5 (CreativeML OpenRAIL-M). It must not be used for "
                   "medical advice or to interpret medical results, or to depict real people without consent. "
                   "Generated content is invented, may change your identity, and is not a prediction.")


def availability() -> dict:
    from ..paths import models_dir
    res = models_dir() / "optional" / "sd15_inpainting_coreml"
    try:
        import importlib.util
        pkg = importlib.util.find_spec("python_coreml_stable_diffusion") is not None
    except Exception:  # noqa: BLE001
        pkg = False
    return {"sd15_coreml": {"enabled": os.environ.get("AESTHETICA_ENABLE_SD") == "1", "platform": sys.platform,
                            "resources_present": res.is_dir(), "package": pkg, "tested": False,
                            "licence_notice": OPENRAIL_NOTICE}}


def generate(*_args, **_kwargs):
    a = availability()["sd15_coreml"]
    if sys.platform != "darwin" or not a["enabled"] or not a["resources_present"] or not a["package"]:
        raise FeatureUnavailableError(
            "Generative (Stable Diffusion) hairstyle preview is not available: optional, untested and disabled by "
            "default (requires macOS on Apple Silicon, the Core ML model download and AESTHETICA_ENABLE_SD=1).",
            code="feature_disabled", details=a)
    raise FeatureUnavailableError(  # pragma: no cover - never reached in this build
        "Generative preview is not available in this engine build: the Core ML pipeline is designed but untested.",
        code="feature_untested", details=a)
