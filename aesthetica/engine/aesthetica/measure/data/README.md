# measure/data

- `mediapipe_canonical_face_468.npy` — the 468 vertex positions of MediaPipe's `canonical_face_model.obj`
  (google-ai-edge/mediapipe, `mediapipe/modules/face_geometry/data/canonical_face_model.obj`, Apache License 2.0),
  units cm, axes x = subject's left (+), y = up, z = toward the viewer. Exactly mirror-symmetric (used to derive
  `topology.SYMMETRY_PERM`). Used ONLY as a synthetic test configuration and as a geometric template; it is a
  generic mesh template, NOT a population mean shape, and is never used as the averageness reference.
