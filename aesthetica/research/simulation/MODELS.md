# Simulation models - provenance, terms and registry proposals (Team 11)

All shipped simulation features run on models that are already part of the core install (MediaPipe Face
Landmarker, selfie multiclass and hair segmenter, Apache-2.0). Everything else is optional, off by default, and
has to be downloaded explicitly by the user. The project is a personal, non-commercial tool (decision D-010); any
redistribution or monetisation needs a fresh licence audit.

## Proposed `registry/models.yaml` updates (Team 15 owns the file; not edited by Team 11)

```yaml
  - id: lama_big            # update of the existing entry
    file_name: models/optional/lama/lama_fp32.onnx
    file_size: 208044816
    sha256: 1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6
    source_url: https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx   # third-party re-host (HF cardData: apache-2.0)
    upstream: https://github.com/advimman/lama (code Apache-2.0; big-lama weights)
    licence_tier: NC-RESEARCH risk - weights trained on Places2, whose terms are research-oriented
                  (inherit-dataset-terms rule, review_wave1 F-13); allowed only as an OPTIONAL download for this
                  personal, non-commercial tool (D-010)
    rehost_exception_needed: true   # GOVERNANCE section 6 asks for the primary publisher; upstream ships PyTorch
                                    # checkpoints only (big-lama.zip), the ONNX export is from Carve-Photos
    runtime: onnxruntime (CPU; CoreML EP on macOS)
    measured: 38-46 s per 512x512 pass on the shared 4-core x86 dev container at load average ~45
              (not representative); M4 not measured
    use_in_app: facial_hair clean_shaven, experimental_lama=true only (default off)
    quality_result: FAILS - on a full beard it re-synthesises beard texture from the surrounding beard and cannot
                    invent the chin/jaw; on stubble a local filter is better. See BENCHMARK.md.
    recommended: false
  - id: sd15_inpainting     # unchanged licence facts; add:
    use_in_app: designed only (engine/aesthetica/simulate/sd_coreml.py), untested, disabled by default
                (requires macOS arm64 + AESTHETICA_ENABLE_SD=1 + Core ML resources)
    end_user_obligations: CreativeML OpenRAIL-M Attachment A use restrictions must be an enforceable part of the
                end-user terms and the licence text given to recipients (III.4); the UI must show the notice in
                simulate/sd_coreml.py OPENRAIL_NOTICE (no medical advice or medical-results interpretation, no
                non-consensual depiction of real people, ...); LAION-5B provenance risk noted.
```

## Not used
- FLUX.1 dev / Fill / Kontext (biometric-processing ban), HairCLIP (licence), BiSeNet/CelebAMask-HQ face parsers
  (non-commercial research/education only) - see research/datasets_models/REPORT.md.
- No face-recognition / identity-embedding model is used; identity preservation is assessed with pixel, SSIM and
  landmark metrics instead (BENCHMARK.md).
